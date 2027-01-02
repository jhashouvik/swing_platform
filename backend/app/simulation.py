"""Paper-trade a chosen amount through the picks: buy, sell at target or stop, reinvest, pay charges.

Rules, in the order they happen each session:
1. Money freed on earlier sessions buys the previous close's best picks at the open,
   only if the open is inside the entry range shown for the pick. Whole shares only.
2. Holdings are sold at the target or the stop (5-minute bars decide when both were touched),
   or at the close when the holding period ends.
3. Money from a sale is available again from the next session, with the profit or loss in it.
"""
import csv
from datetime import date, datetime, time as clock, timezone
from math import floor
from pathlib import Path
from threading import Lock
from typing import Optional

import pandas as pd
from pydantic import BaseModel, Field, field_validator, model_validator

from . import pnl
from .backtest import _exit_levels, _market_context, _resolve_day
from .config import settings
from .market.calendar import (IST, DATA_SETTLED, MARKET_CLOSE, ORDER_CUTOFF, is_trading_day, next_trading_day,
                              previous_trading_day)
from .market.intraday import IntradayResolver
from .market.provider import YahooEodProvider, completed_bars
from .scan_manager import check_cancel
from .strategy.engine import score_indicated_row
from .tracker import signal_cutoff

# Equity delivery charges. Rates change; check them against your broker's contract note.
STT, EXCHANGE, SEBI, STAMP_BUY, GST, DP_PER_SELL = 0.001, 0.0000307, 0.000001, 0.00015, 0.18, 15.34
SHORT_TERM_TAX = 0.208  # 20% on short-term gains plus 4% cess


class SimulationRequest(BaseModel):
    amount: float = Field(ge=5000, le=10_000_000)
    stocks: int = Field(ge=1, le=10)
    days: int = Field(ge=1, le=60, description="Trading sessions")
    split: str = ""  # e.g. "60:40"; blank means equal parts
    start_date: Optional[str] = None  # first buy day; blank replays the latest `days` sessions
    brokerage: float = Field(default=20, ge=0, le=500)  # per order, so 40 for a buy and a sell
    slippage_pct: float = Field(default=0.05, ge=0, le=1)

    @field_validator("start_date")
    @classmethod
    def valid_date(cls, value):
        if not value:
            return None
        datetime.strptime(value, "%Y-%m-%d")
        return value

    @model_validator(mode="after")
    def valid_split(self):
        self.weights()
        return self

    def weights(self):
        if not self.split.strip():
            return [1 / self.stocks] * self.stocks
        try:
            parts = [float(p) for p in self.split.replace(",", ":").split(":")]
        except ValueError:
            raise ValueError("Write the split as numbers, for example 60:40")
        if len(parts) != self.stocks or any(not p > 0 for p in parts):
            raise ValueError(f"The split needs {self.stocks} numbers above zero, one for each stock")
        return [p / sum(parts) for p in parts]


def order_charges(value, side, brokerage):
    """All charges for one buy or sell order."""
    exchange, sebi = value * EXCHANGE, value * SEBI
    total = brokerage + value * STT + exchange + sebi + GST * (brokerage + exchange + sebi)
    total += value * STAMP_BUY if side == "buy" else DP_PER_SELL
    return round(total, 2)


def shares_for(budget, price, brokerage):
    quantity = max(0, floor(budget / price))
    while quantity and quantity * price + order_charges(quantity * price, "buy", brokerage) > budget:
        quantity -= 1
    return quantity


def simulate(request, sessions, picks_by_signal_date, bars, start_index, intraday=None, open_day=None):
    """Pure replay. `sessions` are all trading dates as YYYY-MM-DD; `bars[symbol]` is indexed the same way."""
    weights = request.weights()
    slip = request.slippage_pct / 100
    brokerage = request.brokerage
    cash = float(request.amount)
    held = {}  # slot number -> position
    events, curve, closed = [], [], []
    total_charges, last_value = 0.0, float(request.amount)
    window = sessions[start_index:start_index + request.days]

    def price_of(position, day):
        frame = bars.get(position["symbol"])
        if frame is not None and day in frame.index:
            position["last"] = float(frame.loc[day, "close"])
        return position["last"]

    for offset, day in enumerate(window):
        index = start_index + offset
        signal_day = sessions[index - 1]
        equity = cash + sum(p["quantity"] * p["last"] for p in held.values())

        free = [slot for slot in range(request.stocks) if slot not in held]
        for pick in picks_by_signal_date.get(signal_day, []):
            if not free:
                break
            symbol = pick["symbol"]
            if any(p["symbol"] == symbol for p in held.values()):
                continue
            frame = bars.get(symbol)
            if frame is None or day not in frame.index:
                continue
            opening = float(frame.loc[day, "open"])
            if not pick["entry_low"] <= opening <= pick["entry_high"]:
                events.append({"date": day, "action": "skip", "symbol": symbol,
                               "note": f"Opened at {opening:.2f}, outside {pick['entry_low']:.2f} to {pick['entry_high']:.2f}"})
                continue
            price = opening * (1 + slip)
            slot = free[0]
            quantity = shares_for(min(cash, equity * weights[slot]), price, brokerage)
            if not quantity:
                events.append({"date": day, "action": "skip", "symbol": symbol,
                               "note": f"One share at {price:.2f} does not fit this part of the money"})
                continue
            value = quantity * price
            charges = order_charges(value, "buy", brokerage)
            cash -= value + charges
            total_charges += charges
            if pick.get("stop") is None:  # rebuilt pick: levels follow the fill, as in the backtest
                stop, target = _exit_levels(opening, pick)
            else:  # published pick: the levels shown on its card
                stop, target = pick["stop"], pick.get("target")
            held[free.pop(0)] = {
                "symbol": symbol, "quantity": quantity, "buy_price": price, "buy_date": day,
                "buy_value": value, "buy_charges": charges, "stop": float(stop),
                "target": float(target) if target else None, "hold_days": int(pick["hold_days"]),
                "exit_rule": pick.get("exit_rule"), "source": pick.get("source", "simulated"),
                "days_held": 0, "last": opening, "sell_next_open": False,
            }
            events.append({"date": day, "action": "buy", "symbol": symbol, "quantity": quantity,
                           "price": round(price, 2), "charges": charges, "cash": round(cash, 2)})

        for slot, position in list(held.items()):
            frame = bars.get(position["symbol"])
            if frame is None or day not in frame.index:
                continue
            bar = frame.loc[day].to_dict()
            bar["date"] = day
            position["days_held"] += 1
            target = position["target"] if position["target"] else float("inf")
            if position["sell_next_open"]:
                result = (float(bar["open"]), "signal_exit")
            else:
                result = _resolve_day(bar, position["stop"], target, position["symbol"], intraday)
            # `open_day` is still trading, so it has no closing price to sell at yet.
            if result is None and position["days_held"] >= position["hold_days"] and day != open_day:
                result = (float(bar["close"]), "time_exit")
            if result is None:
                position["sell_next_open"] = bool(position["exit_rule"] == "close_above_sma5"
                                                  and float(bar["close"]) > float(bar.get("sma_5", float("inf"))))
                price_of(position, day)
                continue
            raw, reason = result
            price = raw if reason == "target" else raw * (1 - slip)  # a target is a limit order
            value = position["quantity"] * price
            charges = order_charges(value, "sell", brokerage)
            cash += value - charges
            total_charges += charges
            pnl = value - charges - position["buy_value"] - position["buy_charges"]
            closed.append({**position, "sell_price": price, "sell_date": day, "reason": reason, "pnl": pnl})
            events.append({"date": day, "action": "sell", "symbol": position["symbol"], "quantity": position["quantity"],
                           "price": round(price, 2), "charges": charges, "reason": reason,
                           "buy_price": round(position["buy_price"], 2), "buy_date": position["buy_date"],
                           "pnl": round(pnl, 2), "cash": round(cash, 2)})
            del held[slot]

        last_value = cash + sum(p["quantity"] * price_of(p, day) for p in held.values())
        curve.append({"date": day, "value": round(last_value, 2)})

    holdings, exit_charges = [], 0.0
    for position in held.values():
        value = position["quantity"] * position["last"]
        charges = order_charges(value, "sell", brokerage)
        exit_charges += charges
        holdings.append({**{k: position[k] for k in ("symbol", "quantity", "buy_date", "days_held", "hold_days", "source")},
                         "buy_price": round(position["buy_price"], 2), "last_price": round(position["last"], 2),
                         "target": round(position["target"], 2) if position["target"] else None,
                         "stop": round(position["stop"], 2),
                         "pnl_if_sold": round(value - charges - position["buy_value"] - position["buy_charges"], 2)})

    final_value = last_value - exit_charges
    profit = final_value - request.amount
    tax = max(0.0, profit) * SHORT_TERM_TAX
    peak, drawdown = float(request.amount), 0.0
    for point in curve:
        peak = max(peak, point["value"])
        drawdown = max(drawdown, (peak - point["value"]) / peak * 100)
    wins = sum(t["pnl"] > 0 for t in closed)
    return {
        "summary": {
            "invested": round(request.amount, 2), "final_value": round(final_value, 2),
            "profit": round(profit, 2), "return_pct": round(profit / request.amount * 100, 2),
            "charges": round(total_charges + exit_charges, 2), "tax": round(tax, 2),
            "after_tax_value": round(final_value - tax, 2), "cash": round(cash, 2),
            "sold": len(closed), "wins": wins,
            "win_rate_pct": round(wins / len(closed) * 100) if closed else None,
            "target_hits": sum(t["reason"] == "target" for t in closed),
            "stop_hits": sum(t["reason"] == "stop_loss" for t in closed),
            "max_drawdown_pct": round(drawdown, 2),
        },
        "holdings": holdings, "events": events, "curve": curve,
        "sessions_done": len(window), "sessions_planned": request.days,
    }


def _published_in_time(document, signal_day):
    """Was the set saved before the open it would have been bought at?"""
    created = document.get("created_at")
    if created is None:
        return False
    if created.tzinfo is None:  # MongoDB returns naive UTC
        created = created.replace(tzinfo=timezone.utc)
    buy_day = next_trading_day(date.fromisoformat(signal_day))
    return created < datetime.combine(buy_day, ORDER_CUTOFF, IST)


def _published_picks(documents, in_time_only=False):
    """The picks actually shown, keyed by signal date, newest document first."""
    result = {}
    for document in documents:
        day = signal_cutoff(document)
        if day in result or (in_time_only and not _published_in_time(document, day)):
            continue
        result[day] = [{
            "symbol": p["symbol"], "close": p.get("close"), "entry_low": p["entry_low"], "entry_high": p["entry_high"],
            "target": p.get("target"), "stop": p["stop_loss"], "exit_rule": p.get("exit_rule"),
            "hold_days": p.get("max_holding_days") or settings.holding_days, "source": "published",
        } for p in document.get("recommendations", [])]
    return result


def _rebuilt_picks(days, market, benchmark, bank, vix, limit):
    """For days with no saved set, score the closes again with the scan's rules."""
    indexed, uptrend, returns, sentiment = _market_context(market, benchmark, bank, vix)
    picks = {}
    for day in days:
        check_cancel()
        date = pd.Timestamp(day)
        found = []
        for symbol, frame in indexed.items():
            if date not in frame.index or frame.index.get_loc(date) < 60:
                continue
            candidate = score_indicated_row(symbol, frame.loc[date], returns.get(date), settings.capital_inr,
                                            sentiment.get(date, {"score": 50, "regime": "neutral"}),
                                            settings.strategy, uptrend.get(date, False))
            if candidate:
                found.append(candidate)
        found.sort(key=lambda c: (-c["score"], -c["rank_value"], c["symbol"]))
        picks[day] = [{
            "symbol": c["symbol"], "entry_low": c["entry_low"], "entry_high": c["entry_high"],
            "strategy": c["strategy"], "stop_distance": c.get("stop_distance"),
            "target_distance": c.get("target_distance"), "exit_rule": c.get("exit_rule"),
            "hold_days": c.get("max_holding_days") or settings.holding_days, "source": "simulated",
        } for c in found[:limit]]
    return picks


def _next_orders(picks, holdings, stocks):
    """What to try at the next open. Picks beyond the free slots are backups, in rank order."""
    owned = {h["symbol"] for h in holdings}
    free = stocks - len(holdings)
    if free <= 0:
        return []
    return [{**{k: p.get(k) for k in ("symbol", "entry_low", "entry_high")}, "backup": i >= free}
            for i, p in enumerate(p for p in picks if p["symbol"] not in owned)]


def _by_day(frame):
    frame = frame.sort_values("date").copy()
    frame["sma_5"] = frame["close"].rolling(5).mean()
    frame.index = frame["date"].dt.strftime("%Y-%m-%d")
    return frame[["open", "high", "low", "close", "sma_5"]]


def _waiting_report(request, published, now):
    """A forward simulation whose first buy day has no closing prices yet: nothing can have traded."""
    buy_date = date.fromisoformat(request.start_date)
    signal_date = previous_trading_day(buy_date).isoformat()
    report = simulate(request, [], {}, {}, 0)
    ready = signal_date in published
    report.update(
        status="orders_ready" if ready else "waiting_for_picks",
        buy_date=request.start_date, signal_date=signal_date,
        next_orders=_next_orders(published.get(signal_date, []), [], request.stocks),
        period_start=None, period_end=None, data_as_of=None, complete=False, nifty_return_pct=None,
        published_days=int(ready), rebuilt_days=0, no_pick_days=[],
    )
    return report


def _finish(report, request, save, owner):
    report.update(
        owner=owner, mode="forward" if request.start_date else "replay", created_at=datetime.now(timezone.utc).isoformat(),
        request=request.model_dump(), weights=[round(w * 100, 1) for w in request.weights()],
        strategy=settings.strategy,
    )
    check_cancel()
    try:
        save(report)
    except Exception as exc:
        print(f"Could not save the simulation to MongoDB: {exc}")
    report.pop("_id", None)
    return report


def run_simulation(request, progress_callback, owner=None, still_wanted=lambda: True):
    from .db import recommendation_history, save_simulation  # imported late: connects to MongoDB on import

    def save(report):
        if still_wanted():
            save_simulation(report)
            pnl.record(owner, report)

    progress = progress_callback
    forward = bool(request.start_date)
    now = datetime.now(IST)
    # A forward run only trusts sets that were on screen before the open they are bought at.
    published = _published_picks(recommendation_history(limit=300), in_time_only=forward)
    if forward and now < datetime.combine(date.fromisoformat(request.start_date), DATA_SETTLED, IST):
        return _finish(_waiting_report(request, published, now), request, save, owner)
    provider = YahooEodProvider()
    fetch = lambda symbols, size=50: provider.fetch_many(symbols, period="2y", chunk_size=size, auto_adjust=False)

    progress(0, 3, "Loading NIFTY 50 trading days")
    indices = {s: completed_bars(f) for s, f in fetch(["^NSEI", "^NSEBANK", "^INDIAVIX"]).items()}
    benchmark = indices.get("^NSEI")
    if benchmark is None or len(benchmark) < 80:
        raise RuntimeError("NIFTY 50 benchmark data is unavailable.")
    sessions = benchmark["date"].dt.strftime("%Y-%m-%d").tolist()
    if request.start_date:
        start = next((i for i, d in enumerate(sessions) if d >= request.start_date), len(sessions))
        if start < 61:
            raise RuntimeError("Pick a start date within about the last year.")
    else:
        start = len(sessions) - request.days
    signal_days = sessions[start - 1:start - 1 + request.days]

    no_picks = [d for d in signal_days if d not in published]
    missing = [] if forward else no_picks  # a forward run never invents picks after the fact
    with Path("data/nifty500_symbols.csv").open(newline="") as handle:
        universe = [r["symbol"].strip().upper() for r in csv.DictReader(handle) if r.get("symbol")]
    wanted = universe if missing else sorted({p["symbol"] for d in signal_days for p in published.get(d, [])})
    progress(1, 3, f"Downloading daily prices for {len(wanted)} stocks")
    market = {}
    for offset in range(0, len(wanted), 50):  # in batches, so Cancel takes effect quickly
        check_cancel()
        market.update({s: completed_bars(f) for s, f in fetch(wanted[offset:offset + 50]).items()})
        progress(1, 3, f"Downloading daily prices: {min(offset + 50, len(wanted))} of {len(wanted)} stocks")
    check_cancel()
    if missing and len(market) < 400:
        raise RuntimeError(f"Historical data coverage too low: {len(market)}/{len(universe)} symbols.")

    progress(2, 3, "Buying and selling day by day")
    empty = pd.DataFrame()
    picks = _rebuilt_picks(missing, market, benchmark, indices.get("^NSEBANK", empty), indices.get("^INDIAVIX", empty),
                           max(settings.max_recommendations, request.stocks)) if missing else {}
    bars = {s: _by_day(f) for s, f in market.items() if not f.empty}
    for day in signal_days:
        if day in published:
            usable = []
            for pick in published[day]:  # a split or bonus since then makes the card's levels wrong
                frame = bars.get(pick["symbol"])
                if frame is not None and day in frame.index and pick.get("close") \
                        and abs(float(frame.loc[day, "close"]) / pick["close"] - 1) > 0.15:
                    continue
                usable.append(pick)
            picks[day] = usable

    check_cancel()
    report = simulate(request, sessions, picks, bars, start, IntradayResolver(auto_adjust=False))
    window = sessions[start:start + request.days]
    nifty = None
    if window:
        rows = benchmark.iloc[start:start + len(window)]
        nifty = round((float(rows["close"].iloc[-1]) / float(rows["open"].iloc[0]) - 1) * 100, 2)
    complete = len(window) == request.days

    status, buy_date, signal_date, orders = "complete", None, None, []
    if forward and not complete:
        # Before the first session is in, the orders come from the close before the first buy day.
        signal_date = sessions[-1] if window else previous_trading_day(date.fromisoformat(request.start_date)).isoformat()
        buy_date = next_trading_day(date.fromisoformat(signal_date)).isoformat()
        ready = signal_date in published
        status = "orders_ready" if ready else "waiting_for_picks"
        orders = _next_orders(published.get(signal_date, []), report["holdings"], request.stocks)
    report.update(
        status=status, buy_date=buy_date, signal_date=signal_date, next_orders=orders,
        period_start=window[0] if window else None, period_end=window[-1] if window else None,
        data_as_of=sessions[-1], complete=complete, nifty_return_pct=nifty,
        published_days=sum(d in published for d in signal_days), rebuilt_days=len(missing),
        no_pick_days=[sessions[i] for i in range(start, start + len(window)) if sessions[i - 1] not in published] if forward else [],
    )
    return _finish(report, request, save, owner)


LIVE_FROM, LIVE_UNTIL = clock(9, 15), DATA_SETTLED
_live_lock = Lock()
_live_cache = {}  # owner -> (saved run's time stamp, computed at, answer)


def _live_report(saved, documents, now, provider, intraday=None):
    """The saved forward run re-worked including today's unfinished candle. Nothing is stored."""
    request = SimulationRequest(**saved["request"])
    today = now.date().isoformat()
    published = _published_picks(documents, in_time_only=True)
    fetch = lambda symbols: provider.fetch_many(symbols, period="2y", auto_adjust=False, max_age_seconds=60)
    benchmark = fetch(["^NSEI"]).get("^NSEI")
    if benchmark is None or benchmark.empty:
        return {"live": False, "reason": "NIFTY 50 prices are not available just now."}
    sessions = benchmark["date"].dt.strftime("%Y-%m-%d").tolist()
    if sessions[-1] != today:
        return {"live": False, "reason": "Waiting for today's prices from Yahoo."}
    start = next((i for i, d in enumerate(sessions) if d >= request.start_date), len(sessions))
    window = sessions[start:start + request.days]
    if start < 1 or today not in window:
        return {"live": False}
    signal_days = sessions[start - 1:start - 1 + len(window)]
    symbols = sorted({p["symbol"] for d in signal_days for p in published.get(d, [])})
    market = fetch(symbols) if symbols else {}
    bars = {s: _by_day(f) for s, f in market.items() if not f.empty}
    # Without today's price a first choice would be passed over for a backup, so wait instead.
    late = [p["symbol"] for p in published.get(signal_days[-1], [])
            if p["symbol"] not in bars or today not in bars[p["symbol"]].index]
    if late:
        return {"live": False, "reason": f"Waiting for today's price of {', '.join(late)}."}
    picks = {}
    for day in signal_days:
        picks[day] = [p for p in published.get(day, []) if not (
            p["symbol"] in bars and day in bars[p["symbol"]].index and p.get("close")
            and abs(float(bars[p["symbol"]].loc[day, "close"]) / p["close"] - 1) > 0.15)]
    report = simulate(request, sessions, picks, bars, start, intraday,
                      open_day=today if now.time() < MARKET_CLOSE else None)
    rows = benchmark.iloc[start:start + len(window)]
    report.update(
        live=True, updated_at=now.isoformat(), mode="forward", status="live", complete=False,
        request=request.model_dump(), weights=[round(w * 100, 1) for w in request.weights()], next_orders=[],
        period_start=window[0], period_end=window[-1], data_as_of=today,
        nifty_return_pct=round((float(rows["close"].iloc[-1]) / float(rows["open"].iloc[0]) - 1) * 100, 2),
        published_days=sum(d in published for d in signal_days), rebuilt_days=0,
        no_pick_days=[window[i] for i, d in enumerate(signal_days) if d not in published],
    )
    return {"live": True, "report": report}


def live_simulation(saved, owner, now=None):
    from .db import recommendation_history
    now = now or datetime.now(IST)
    if not is_trading_day(now.date()) or not LIVE_FROM <= now.time() <= LIVE_UNTIL:
        return {"live": False}
    start = (saved.get("request") or {}).get("start_date")
    if not start or start > now.date().isoformat():
        return {"live": False}
    with _live_lock:
        cached = _live_cache.get(owner)
        if cached and cached[0] == saved.get("created_at") and (now - cached[1]).total_seconds() < 55:
            return cached[2]
        try:
            answer = _live_report(saved, recommendation_history(limit=300), now, YahooEodProvider(),
                                  IntradayResolver(auto_adjust=False))
        except Exception as exc:
            print(f"Live simulation failed: {exc}")
            answer = {"live": False, "reason": "Live prices could not be read just now."}
        _live_cache[owner] = (saved.get("created_at"), now, answer)
        return answer
