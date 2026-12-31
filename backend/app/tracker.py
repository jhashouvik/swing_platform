"""Follow every published pick: was it bought, and did it hit the target or the stop?

The levels are the ones shown on the recommendation card. Prices are Yahoo daily bars;
today's bar is still forming during market hours and may be delayed.
"""
from datetime import datetime, time, timedelta, timezone
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

import pandas as pd

from .backtest import _resolve_day
from .config import settings
from .market.intraday import IntradayResolver

IST = ZoneInfo("Asia/Kolkata")
SESSION_OPEN, SESSION_CLOSE, DATA_SETTLED = time(9, 15), time(15, 30), time(16, 0)
CLOSED = ("target", "stop_loss", "time_exit", "signal_exit")
NOT_TRADED = ("entry_missed",)


def signal_cutoff(doc):
    """Last date whose candle the scan could have used. Older records did not store signal_date."""
    if doc.get("signal_date"):
        return doc["signal_date"]
    created = doc.get("created_at")
    if created is None:
        return doc["as_of_date"]
    if created.tzinfo is None:  # MongoDB returns naive UTC
        created = created.replace(tzinfo=timezone.utc)
    local = created.astimezone(IST)
    day = local.date() if local.time() >= DATA_SETTLED else local.date() - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()


def market_is_open(now):
    return now.weekday() < 5 and SESSION_OPEN <= now.time() <= SESSION_CLOSE


def evaluate_pick(pick, signal_date, bars, now, default_hold=4, intraday=None):
    """Replay the daily bars after the signal date against the published levels."""
    hold = int(pick.get("max_holding_days") or default_hold)
    result = {k: pick.get(k) for k in ("symbol", "close", "entry_low", "entry_high", "target", "stop_loss")}
    result.update(signal_date=signal_date, hold_days=hold, status="waiting")
    if bars is None or bars.empty:
        result["status"] = "no_data"
        return result
    bars = bars.sort_values("date").reset_index(drop=True)
    sma_5 = bars["close"].rolling(5).mean()
    days = bars["date"].dt.strftime("%Y-%m-%d")
    result.update(last_price=round(float(bars["close"].iloc[-1]), 2), price_date=days.iloc[-1])
    # Yahoo sometimes lacks the newest daily candle. Never show a price older than the one the pick was made from.
    if days.iloc[-1] < signal_date and pick.get("close"):
        result.update(last_price=pick["close"], price_date=signal_date)

    # A split or bonus restates history, so the published levels no longer apply.
    at_signal = bars.loc[days <= signal_date, "close"]
    if len(at_signal) and pick.get("close") and abs(float(at_signal.iloc[-1]) / pick["close"] - 1) > 0.15:
        result["status"] = "price_adjusted"
        return result

    after = [i for i in range(len(bars)) if days.iloc[i] > signal_date]
    if not after:
        return result
    first = after[0]
    entry = float(bars["open"].iloc[first])
    if not pick["entry_low"] <= entry <= pick["entry_high"]:
        result.update(status="entry_missed", entry_date=days.iloc[first])
        return result
    result.update(entry=round(entry, 2), entry_date=days.iloc[first])

    stop = float(pick["stop_loss"])
    target = float(pick["target"]) if pick.get("target") else float("inf")
    bounce = pick.get("exit_rule") == "close_above_sma5"
    today = now.strftime("%Y-%m-%d")

    def finish(status, price, index):
        result.update(status=status, exit=round(float(price), 2), exit_date=days.iloc[index],
                      days_held=index - first + 1, final=days.iloc[index] < today or now.time() >= DATA_SETTLED)
        result["pnl_pct"] = round((float(price) / entry - 1) * 100 - settings.backtest_round_trip_cost_bps / 100, 2)
        return result

    sell_next_open = False
    for held, index in enumerate(after, start=1):
        bar = bars.iloc[index]
        if sell_next_open:
            return finish("signal_exit", bar["open"], index)
        hit = _resolve_day(bar, stop, target, pick["symbol"], intraday)
        if hit:
            return finish(hit[1], hit[0], index)
        session_over = days.iloc[index] < today or now.time() >= SESSION_CLOSE
        if session_over and held >= hold:
            return finish("time_exit", bar["close"], index)
        sell_next_open = bool(bounce and session_over and bar["close"] > sma_5.iloc[index])

    held = len(after)
    last = float(bars["close"].iloc[-1])
    result.update(status="exit_due" if sell_next_open else "open", days_held=held,
                  pnl_pct=round((last / entry - 1) * 100 - settings.backtest_round_trip_cost_bps / 100, 2),
                  to_stop_pct=round((last / stop - 1) * 100, 2),
                  to_target_pct=round((target / last - 1) * 100, 2) if pick.get("target") else None)
    return result


def pick_context(pick):
    """What was known when the pick was made, kept with its result for later learning."""
    news = (pick.get("intelligence") or {}).get("news") or {}
    context = {k: pick.get(k) for k in ("strategy", "score", "market_regime", "features", "learned_score")}
    return {**context, "news_score": news.get("score"), "news_label": news.get("label")}


def summarise(items):
    closed = [i for i in items if i["status"] in CLOSED]
    wins = [i for i in closed if i["pnl_pct"] > 0]
    return {
        "open": sum(i["status"] in ("open", "exit_due") for i in items),
        "waiting": sum(i["status"] == "waiting" for i in items),
        "target_hit": sum(i["status"] == "target" for i in items),
        "stop_hit": sum(i["status"] == "stop_loss" for i in items),
        "not_bought": sum(i["status"] in NOT_TRADED for i in items),
        "closed": len(closed),
        "win_rate_pct": round(len(wins) / len(closed) * 100) if closed else None,
        "average_return_pct": round(sum(i["pnl_pct"] for i in closed) / len(closed), 2) if closed else None,
    }


_lock = Lock()
_cache = {"at": 0.0, "value": None}


def build_tracker(max_age_seconds=60):
    """Status of picks from the last 30 signal dates. Cached so polling does not hammer Yahoo."""
    with _lock:
        if _cache["value"] and monotonic() - _cache["at"] < max_age_seconds:
            return _cache["value"]
        from .db import recommendation_history, saved_outcomes, save_outcomes
        from .market.provider import YahooEodProvider

        now = datetime.now(IST)
        runs = {}
        for doc in recommendation_history(limit=60):  # newest first; keep one set per signal date
            runs.setdefault(signal_cutoff(doc), doc)
        picks = [(date, pick) for date in sorted(runs, reverse=True)[:30] for pick in runs[date].get("recommendations", [])]

        done = saved_outcomes()
        pending = sorted({p["symbol"] for d, p in picks if (d, p["symbol"]) not in done})
        prices = YahooEodProvider().fetch_many(pending, period="6mo", auto_adjust=False,
                                                max_age_seconds=60) if pending else {}
        items, intraday = [], IntradayResolver(auto_adjust=False)
        for date, pick in picks:
            item = done.get((date, pick["symbol"])) or {**evaluate_pick(
                pick, date, prices.get(pick["symbol"]), now, settings.holding_days, intraday), "context": pick_context(pick)}
            items.append(item)
        # Closed trades on completed candles never change, so store them permanently.
        save_outcomes([i for i in items if (i["signal_date"], i["symbol"]) not in done
                       and (i.get("final") or (i["status"] in NOT_TRADED and (
                           i["entry_date"] < now.strftime("%Y-%m-%d") or now.time() >= DATA_SETTLED)))])
        value = {"updated_at": now.isoformat(), "market_open": market_is_open(now),
                 "summary": summarise(items), "items": items}
        _cache.update(at=monotonic(), value=value)
        return value


def use_published_picks(report, items, count=10):
    """For days with a published set, list what the user was actually shown, not a re-simulation."""
    published = {}
    for item in items:
        row = {**item, "stop": item.get("stop_loss"),
               "status": {"waiting": "awaiting_entry"}.get(item["status"], item["status"])}
        if row.get("entry") is not None and row.get("exit") is None:
            row["exit"] = row.get("last_price")
        published.setdefault(item["signal_date"], []).append(row)
    days = {d["signal_date"]: {**d, "source": "simulated"} for d in report.get("recent_days", [])}
    first = min(days, default="")
    for date, picks in published.items():
        if date >= first:
            days[date] = {"signal_date": date, "picks": picks, "source": "published"}
    return {**report, "recent_days": [days[d] for d in sorted(days, reverse=True)[:count]]}
