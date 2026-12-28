"""Historical walk-forward simulation. Uses only information available on each signal date."""
import csv, json, uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
from .config import settings
from .market.provider import YahooEodProvider
from .strategy.indicators import calculate_indicators
from .strategy.engine import STRATEGIES, score_indicated_row
from .scan_manager import update_progress


def _resolve_exit(bar, stop, target):
    """Resolve daily-bar exits conservatively, including gaps through stop orders."""
    opening = float(bar["open"])
    if opening <= stop:
        return opening, "stop_loss"
    if opening >= target:
        return target, "target"
    if float(bar["low"]) <= stop:
        return stop, "stop_loss"
    if float(bar["high"]) >= target:
        return target, "target"
    return None


def _simulate_trade(x, i, candidate, holding_days):
    """Simulate a signal on row i, entering at the next open. Returns None if the entry zone is missed."""
    entry = float(x.iloc[i + 1]["open"])
    if not candidate["entry_low"] <= entry <= candidate["entry_high"]:
        return None
    if candidate["strategy"] == "momentum":
        target, stop, hold, exit_rule = entry * 1.03, entry * .98, holding_days, "target"
    else:
        stop = entry - candidate["stop_distance"]
        target = entry + candidate["target_distance"] if candidate["target_distance"] else float("inf")
        hold, exit_rule = candidate["max_holding_days"], candidate["exit_rule"]
    last_j = min(i + hold, len(x) - 1)
    for j in range(i + 1, last_j + 1):
        bar = x.iloc[j]
        result = _resolve_exit(bar, stop, target)
        if result is not None:
            return entry, result[0], j, result[1], (entry - stop) / entry
        # A closing-price signal can only be acted on at the following open.
        if exit_rule == "close_above_sma5" and j < len(x) - 1 and float(bar["close"]) > float(bar["sma_5"]):
            return entry, float(x.iloc[j + 1]["open"]), j + 1, "signal_exit", (entry - stop) / entry
    return entry, float(x.iloc[last_j]["close"]), last_j, "time_exit", (entry - stop) / entry


def _top_daily_trades(frame, limit):
    if frame.empty:
        return frame.copy()
    return (
        frame.sort_values(
            ["signal_date", "score"] + (["rank_value"] if "rank_value" in frame.columns else []),
            ascending=[True, False] + ([False] if "rank_value" in frame.columns else []),
        )
        .groupby("signal_date", sort=False)
        .head(limit)
        .reset_index(drop=True)
    )


def _simulate_portfolio(picks, capital_inr, max_positions, round_trip_cost_bps):
    equity = float(capital_inr)
    cost_fraction = float(round_trip_cost_bps) / 10000
    active, executed, rejected = [], [], 0
    ordered = sorted(picks, key=lambda trade: (trade["entry_date"], -float(trade["score"]), -float(trade.get("rank_value", 0)), trade["symbol"]))

    for candidate in ordered:
        entry_date = candidate["entry_date"]
        still_open = []
        for position in active:
            if position["exit_date"] < entry_date:
                equity += position["net_pnl_inr"]
            else:
                still_open.append(position)
        active = still_open

        used_capital = sum(position["allocation_inr"] for position in active)
        available_capital = max(0.0, equity - used_capital)
        if equity <= 0 or len(active) >= max_positions:
            rejected += 1
            continue

        entry, exit_price = float(candidate["entry"]), float(candidate["exit"])
        risk_per_share = entry * (float(candidate.get("stop_pct", 0.02)) + cost_fraction)
        risk_quantity = int(equity * 0.005 / risk_per_share)
        allocation_quantity = int(equity * 0.25 / entry)
        cash_quantity = int(available_capital / entry)
        quantity = min(risk_quantity, allocation_quantity, cash_quantity)
        if quantity <= 0:
            rejected += 1
            continue

        allocation = entry * quantity
        gross_pnl = (exit_price - entry) * quantity
        costs = allocation * cost_fraction
        net_pnl = gross_pnl - costs
        gross_return_pct = (exit_price / entry - 1) * 100
        net_return_pct = net_pnl / allocation * 100
        executed_trade = {
            **candidate,
            "quantity": quantity,
            "allocation_inr": round(allocation, 2),
            "gross_pnl_pct": round(gross_return_pct, 3),
            "pnl_pct": round(net_return_pct, 3),
            "gross_pnl_inr": round(gross_pnl, 2),
            "transaction_cost_inr": round(costs, 2),
            "pnl_inr": round(net_pnl, 2),
        }
        executed.append(executed_trade)
        active.append({
            "exit_date": candidate["exit_date"],
            "allocation_inr": allocation,
            "net_pnl_inr": net_pnl,
        })

    final_equity = equity + sum(position["net_pnl_inr"] for position in active)
    return executed, rejected, final_equity


def _portfolio_metrics(trades, candidate_count, selected_count, rejected_count, capital_inr, final_equity, cost_bps):
    frame = pd.DataFrame(trades)
    result = {
        "trades": len(frame),
        "candidate_trades": candidate_count,
        "selected_signals": selected_count,
        "capital_rejected_signals": rejected_count,
        "round_trip_cost_bps": round(float(cost_bps), 2),
        "initial_capital_inr": round(float(capital_inr), 2),
        "final_equity_inr": round(float(final_equity), 2),
        "total_return_pct": round((final_equity / capital_inr - 1) * 100, 3) if capital_inr else None,
    }
    if frame.empty:
        result.update({
            "win_rate_pct": None, "average_return_pct": None,
            "gross_average_return_pct": None, "profit_factor": None,
            "total_pnl_inr": 0.0, "gross_total_pnl_inr": 0.0,
            "estimated_costs_inr": 0.0,
        })
        return result

    net_wins = frame.loc[frame.pnl_inr > 0, "pnl_inr"].sum()
    net_losses = abs(frame.loc[frame.pnl_inr < 0, "pnl_inr"].sum())
    gross_wins = frame.loc[frame.gross_pnl_inr > 0, "gross_pnl_inr"].sum()
    gross_losses = abs(frame.loc[frame.gross_pnl_inr < 0, "gross_pnl_inr"].sum())
    result.update({
        "win_rate_pct": round(float((frame.pnl_pct > 0).mean() * 100), 2),
        "average_return_pct": round(float(frame.pnl_pct.mean()), 3),
        "gross_average_return_pct": round(float(frame.gross_pnl_pct.mean()), 3),
        "median_return_pct": round(float(frame.pnl_pct.median()), 3),
        "total_pnl_inr": round(float(frame.pnl_inr.sum()), 2),
        "gross_total_pnl_inr": round(float(frame.gross_pnl_inr.sum()), 2),
        "estimated_costs_inr": round(float(frame.transaction_cost_inr.sum()), 2),
        "profit_factor": round(float(net_wins / net_losses), 3) if net_losses else None,
        "gross_profit_factor": round(float(gross_wins / gross_losses), 3) if gross_losses else None,
        "target_hits": int((frame.exit_reason == "target").sum()),
        "stop_hits": int((frame.exit_reason == "stop_loss").sum()),
        "time_exits": int((frame.exit_reason == "time_exit").sum()),
        "signal_exits": int((frame.exit_reason == "signal_exit").sum()),
        "best_trade_pct": round(float(frame.pnl_pct.max()), 3),
        "worst_trade_pct": round(float(frame.pnl_pct.min()), 3),
    })
    return result


def _filled(frame):
    return frame[frame["filled"]] if "filled" in frame.columns else frame


def _daily_history(picks, executed):
    """Every published pick by signal date, including those never filled or skipped for capital."""
    if picks.empty:
        return []
    taken = {(t["signal_date"], t["symbol"]): t for t in executed}
    days = defaultdict(list)
    for pick in picks.to_dict(orient="records"):
        trade = taken.get((pick["signal_date"], pick["symbol"]))
        status = "executed" if trade else "skipped_capital" if pick["filled"] else "entry_missed"
        row = {**pick, **(trade or {}), "status": status}
        days[pick["signal_date"]].append({k: v for k, v in row.items() if not pd.isna(v)})
    return [{"signal_date": date, "recommendations": rows} for date, rows in sorted(days.items())]


def _store_in_mongo(report, days):
    try:
        from .db import save_backtest  # imported late: connects to MongoDB on import
        run = {k: report[k] for k in ("created_at", "strategy", "period", "summary", "walk_forward")}
        save_backtest({**run, "run_id": str(uuid.uuid4())}, days)
        return f"Saved {len(days)} days to MongoDB"
    except Exception as exc:
        print(f"Could not save backtest to MongoDB: {exc}")
        return f"Not saved to MongoDB: {str(exc)[:200]}"


def _walk_forward_report(frame, limit, capital_inr, max_positions, cost_bps):
    dates = sorted(frame.signal_date.unique()) if not frame.empty else []
    if len(dates) < 20:
        return {"available": False, "message": "At least 20 signal dates are required for chronological splits."}

    validation_start = dates[int(len(dates) * 0.6)]
    test_start = dates[int(len(dates) * 0.8)]
    boundaries = {
        "train": (None, validation_start),
        "validation": (validation_start, test_start),
        "test": (test_start, None),
    }
    report = {
        "available": True,
        "method": "Chronological 60/20/20 splits; trades crossing a split boundary are purged; each split starts with fresh capital.",
        "validation_start": validation_start,
        "test_start": test_start,
        "round_trip_cost_bps": round(float(cost_bps), 2),
    }
    for name, (start, end) in boundaries.items():
        subset = frame
        if start is not None:
            subset = subset[subset.signal_date >= start]
        if end is not None:
            subset = subset[(subset.signal_date < end) & (subset.exit_date < end)]
        selected = _filled(_top_daily_trades(subset, limit))
        executed, rejected, final_equity = _simulate_portfolio(
            selected.to_dict(orient="records"), capital_inr, max_positions, cost_bps
        )
        report[name] = _portfolio_metrics(
            executed, len(_filled(subset)), len(selected), rejected, capital_inr, final_equity, cost_bps
        )
    return report


def load_market_data(progress, period):
    with Path("data/nifty500_symbols.csv").open(newline="") as handle:
        symbols = [row["symbol"].strip().upper() for row in csv.DictReader(handle) if row.get("symbol")]
    if len(symbols) < 450: raise RuntimeError(f"Backtest requires a full NIFTY 500 universe; found {len(symbols)} symbols.")
    provider = YahooEodProvider()
    progress(0, len(symbols), "Downloading historical daily bars in batches")
    market = provider.fetch_many(symbols, period=period, chunk_size=50)
    if len(market) < 400: raise RuntimeError(f"Historical data coverage too low: {len(market)}/{len(symbols)} symbols.")
    benchmark = provider.fetch_daily("^NSEI", period=period)
    bank = provider.fetch_daily("^NSEBANK", period=period)
    vix = provider.fetch_daily("^INDIAVIX", period=period)
    if benchmark.empty:
        raise RuntimeError("NIFTY 50 benchmark data is unavailable.")
    return {"symbols": symbols, "market": market, "benchmark": benchmark, "bank": bank, "vix": vix}


def run_backtest(progress_callback=None, period="5y", strategy=None, data=None, save=True):
    progress = progress_callback or update_progress
    strategy = strategy or settings.strategy
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy '{strategy}'; choose one of {STRATEGIES}")
    data = data or load_market_data(progress, period)
    symbols, market, benchmark, bank, vix = (data[k] for k in ("symbols", "market", "benchmark", "bank", "vix"))
    nifty_close = benchmark.set_index("date")["close"]
    uptrend_by_date = (nifty_close > nifty_close.rolling(200).mean()).to_dict()
    benchmark_returns = benchmark.set_index("date")["close"].pct_change(20).to_dict() if not benchmark.empty else {}
    bank_returns = bank.set_index("date")["close"].pct_change(20).to_dict() if not bank.empty else {}
    vix_by_date = vix.set_index("date")["close"].to_dict() if not vix.empty else {}
    indexed = {s: calculate_indicators(df).set_index("date") for s, df in market.items() if df is not None and len(df) >= 100}
    all_dates = sorted(set().union(*(set(x.index) for x in indexed.values()))) if indexed else []
    sentiment_by_date = {}
    for date in all_dates:
        available = [float(x.loc[date, "return_20"]) for x in indexed.values() if date in x.index and pd.notna(x.loc[date, "return_20"])]
        breadth = sum(v > 0 for v in available) / len(available) if available else .5
        nr, br, vx = benchmark_returns.get(date), bank_returns.get(date), vix_by_date.get(date)
        def trend_points(v):
            return 50 if v is None or pd.isna(v) else 100 if v >= .03 else 70 if v > 0 else 40 if v > -.03 else 10
        vp = 80 if vx is None or pd.isna(vx) else 100 if vx < 13 else 80 if vx < 18 else 55 if vx < 23 else 25 if vx < 30 else 5
        score = round(breadth * 100 * .35 + trend_points(nr) * .30 + trend_points(br) * .15 + vp * .20, 1)
        sentiment_by_date[date] = {"score": score, "regime": "strong_bullish" if score >= 75 else "bullish" if score >= 60 else "neutral" if score >= 45 else "bearish" if score >= 30 else "strong_bearish"}

    holding_days = max(1, int(settings.holding_days))
    signals, completed = [], 0
    for symbol, x in indexed.items():
        x = x.reset_index()
        next_available = 60
        for i in range(60, len(x) - holding_days):
            if i < next_available: continue
            row, date = x.iloc[i], pd.Timestamp(x.iloc[i]["date"])
            sentiment = sentiment_by_date.get(date, {"score": 50, "regime": "neutral"})
            candidate = score_indicated_row(symbol, row, benchmark_returns.get(date), settings.capital_inr, sentiment,
                                            strategy, uptrend_by_date.get(date, False))
            if not candidate: continue
            entry_date = pd.Timestamp(x.iloc[i + 1]["date"]).strftime("%Y-%m-%d")
            record = {
                "symbol": symbol, "signal_date": date.strftime("%Y-%m-%d"), "entry_date": entry_date,
                "score": candidate["score"], "rank_value": candidate["rank_value"],
                "market_sentiment_score": sentiment["score"], "market_regime": sentiment["regime"],
            }
            result = _simulate_trade(x, i, candidate, holding_days)
            if result is None:
                # Keep unfilled signals: they still occupy one of the day's published picks.
                signals.append({**record, "filled": False, "exit_date": entry_date})
                continue
            entry, exit_price, exit_index, reason, stop_pct = result
            gross_return_pct = (exit_price / entry - 1) * 100
            signals.append({
                **record, "filled": True,
                "exit_date": pd.Timestamp(x.iloc[exit_index]["date"]).strftime("%Y-%m-%d"),
                "entry": round(entry, 2), "exit": round(exit_price, 2), "stop_pct": round(stop_pct, 5),
                "pnl_pct": round(gross_return_pct, 3), "gross_pnl_pct": round(gross_return_pct, 3),
                "exit_reason": reason,
            })
            next_available = exit_index
        completed += 1
        if completed % 25 == 0 or completed == len(indexed): progress(completed, len(indexed), f"Backtested {completed}/{len(indexed)} symbols; {len(signals)} signals")

    frame = pd.DataFrame(signals)
    trades = [s for s in signals if s["filled"]]
    daily_limit = max(1, int(settings.max_recommendations))
    cost_bps = float(settings.backtest_round_trip_cost_bps)
    published = _top_daily_trades(frame, daily_limit)
    daily_picks = _filled(published)
    portfolio_trades, rejected, final_equity = _simulate_portfolio(
        daily_picks.to_dict(orient="records"),
        settings.capital_inr,
        daily_limit,
        cost_bps,
    )
    summary = _portfolio_metrics(
        portfolio_trades, len(trades), len(daily_picks), rejected,
        settings.capital_inr, final_equity, cost_bps,
    )
    if not frame.empty and not portfolio_trades:
        summary["message"] = "No selected signals could be entered within the portfolio limits."

    by_date = []
    portfolio_frame = pd.DataFrame(portfolio_trades)
    if not portfolio_frame.empty:
        for date, picks in portfolio_frame.groupby("signal_date"):
            by_date.append({
                "signal_date": date,
                "recommendations": picks.to_dict(orient="records"),
                "recommendation_count": len(picks),
                "average_return_pct": round(float(picks.pnl_pct.mean()), 3),
                "gross_average_return_pct": round(float(picks.gross_pnl_pct.mean()), 3),
                "total_pnl_inr": round(float(picks.pnl_inr.sum()), 2),
                "win_rate_pct": round(float((picks.pnl_pct > 0).mean() * 100), 2),
            })
        by_date.sort(key=lambda item: item["signal_date"], reverse=True)

    walk_forward = _walk_forward_report(
        frame, daily_limit, settings.capital_inr, daily_limit, cost_bps
    )
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "universe": "NIFTY 500",
        "strategy": strategy,
        "period": period,
        "universe_count": len(symbols),
        "market_data_count": len(market),
        "recommendations_per_date": daily_limit,
        "round_trip_cost_bps": cost_bps,
        "assumptions": {
            "signal": "Signal and market sentiment calculated at each historical close using only that date's data",
            "universe_selection": "Current constituents are applied to historical dates; survivorship bias is present",
            "entry": "Top picks are ranked at the signal close, then filled at the next open only if inside the entry zone",
            "exits": {"momentum": f"3% target, 2% stop, {holding_days} sessions",
                      "pullback": "2.5 ATR stop, exit next open after a close above the 5-day average, 7 sessions",
                      "breakout": "4 ATR target, 2 ATR stop, 15 sessions"}[strategy],
            "same_bar_target_and_stop": "Stop assumed first when both are touched intraday",
            "costs": f"Estimated round-trip cost of {cost_bps:g} bps of entry notional; replace with broker-specific fees and slippage",
            "portfolio": f"At most {daily_limit} open positions; each uses 0.5% equity risk and is capped at 25% of equity",
            "summary": f"Highest-scored up to {daily_limit} eligible signals per date; metrics include portfolio limits and estimated costs",
            "walk_forward": "Chronological 60/20/20 evaluation; split-crossing trades are purged; capital resets per split",
        },
        "summary": summary,
        "walk_forward": walk_forward,
        "datewise_top5": by_date,
        "trades": trades,
        "portfolio_trades": portfolio_trades,
    }
    if not save:
        return report
    report["mongo_status"] = _store_in_mongo(report, _daily_history(published, portfolio_trades))
    Path("data").mkdir(exist_ok=True)
    Path("data/latest_backtest.json").write_text(json.dumps(report, indent=2, default=str))
    return report
