"""Historical walk-forward backtest for the deterministic swing rules.

Signals are calculated using data available at the prior close. Entry is next
session open and must remain inside the configured entry zone. If target and
stop are both touched on one daily candle, stop is assumed first (conservative).
"""
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .config import settings
from .market.provider import YahooEodProvider
from .strategy.indicators import calculate_indicators
from .strategy.engine import score_indicated_row
from .scan_manager import update_progress


def run_backtest(progress_callback=None, period="2y"):
    progress = progress_callback or update_progress
    path = Path("data/nifty500_symbols.csv")
    with path.open(newline="") as handle:
        symbols = [row["symbol"].strip().upper() for row in csv.DictReader(handle) if row.get("symbol")]
    if len(symbols) < 450:
        raise RuntimeError(f"Backtest requires a full NIFTY 500 universe; found {len(symbols)} symbols.")

    provider = YahooEodProvider()
    progress(0, len(symbols), "Downloading historical daily bars in batches")
    market = provider.fetch_many(symbols, period=period, chunk_size=50)
    if len(market) < 400:
        raise RuntimeError(f"Historical data coverage too low: {len(market)}/{len(symbols)} symbols.")

    benchmark = provider.fetch_daily("^NSEI", period=period)
    benchmark_returns = {}
    if not benchmark.empty:
        b = benchmark.set_index("date")["close"].pct_change(20)
        benchmark_returns = b.to_dict()

    trades = []
    completed = 0
    for symbol in symbols:
        raw = market.get(symbol)
        if raw is None or len(raw) < 100:
            completed += 1
            continue
        x = calculate_indicators(raw).reset_index(drop=True)
        next_available = 60
        for i in range(60, len(x) - 1):
            if i < next_available:
                continue
            row = x.iloc[i]
            date = pd.Timestamp(row["date"])
            bench_ret = benchmark_returns.get(date)
            candidate = score_indicated_row(symbol, row, bench_ret, settings.capital_inr)
            if not candidate:
                continue
            entry_bar = x.iloc[i + 1]
            entry = float(entry_bar["open"])
            if not candidate["entry_low"] <= entry <= candidate["entry_high"]:
                continue
            target, stop = entry * 1.03, entry * 0.98
            exit_price, exit_date, exit_reason = None, None, "time_exit"
            last_j = min(i + 4, len(x) - 1)
            for j in range(i + 1, last_j + 1):
                bar = x.iloc[j]
                # Conservative daily-bar assumption when both barriers are crossed.
                if float(bar["low"]) <= stop:
                    exit_price, exit_reason = stop, "stop_loss"
                elif float(bar["high"]) >= target:
                    exit_price, exit_reason = target, "target"
                else:
                    continue
                exit_date = pd.Timestamp(bar["date"])
                break
            if exit_price is None:
                exit_price = float(x.iloc[last_j]["close"])
                exit_date = pd.Timestamp(x.iloc[last_j]["date"])
            pnl_pct = (exit_price / entry - 1) * 100
            qty = min(int(settings.capital_inr * 0.25 / entry), int(settings.capital_inr * 0.005 / (entry * 0.02)))
            trades.append({
                "symbol": symbol, "signal_date": date.strftime("%Y-%m-%d"),
                "entry_date": pd.Timestamp(entry_bar["date"]).strftime("%Y-%m-%d"),
                "exit_date": exit_date.strftime("%Y-%m-%d"),
                "entry": round(entry, 2), "exit": round(exit_price, 2),
                "pnl_pct": round(pnl_pct, 3), "pnl_inr": round((exit_price-entry)*qty, 2),
                "quantity": qty, "exit_reason": exit_reason, "score": candidate["score"],
            })
            next_available = last_j + 1
        completed += 1
        if completed % 25 == 0 or completed == len(symbols):
            progress(completed, len(symbols), f"Backtested {completed}/{len(symbols)} symbols; {len(trades)} trades")

    if not trades:
        summary = {"trades": 0, "message": "No qualifying historical setups in the selected period."}
    else:
        frame = pd.DataFrame(trades)
        wins = int((frame["pnl_pct"] > 0).sum())
        gross_profit = float(frame.loc[frame.pnl_inr > 0, "pnl_inr"].sum())
        gross_loss = abs(float(frame.loc[frame.pnl_inr < 0, "pnl_inr"].sum()))
        summary = {
            "trades": len(trades), "win_rate_pct": round(wins / len(trades) * 100, 2),
            "average_return_pct": round(float(frame.pnl_pct.mean()), 3),
            "median_return_pct": round(float(frame.pnl_pct.median()), 3),
            "total_pnl_inr": round(float(frame.pnl_inr.sum()), 2),
            "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss else None,
            "target_hits": int((frame.exit_reason == "target").sum()),
            "stop_hits": int((frame.exit_reason == "stop_loss").sum()),
            "time_exits": int((frame.exit_reason == "time_exit").sum()),
            "best_trade_pct": round(float(frame.pnl_pct.max()), 3),
            "worst_trade_pct": round(float(frame.pnl_pct.min()), 3),
        }

    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "universe": "NIFTY 500", "period": period, "universe_count": len(symbols),
        "market_data_count": len(market), "assumptions": {
            "signal": "Calculated at close; no look-ahead",
            "entry": "Next session open, only if within ±0.75% entry zone",
            "target": "3% from actual entry", "stop_loss": "2% from actual entry",
            "max_holding": "4 trading sessions", "same_bar_target_and_stop": "Stop assumed first",
            "costs": "Brokerage, STT, GST, stamp duty, slippage and liquidity impact not included",
            "position_sizing": "0.5% capital risk budget and 25% capital allocation cap",
        }, "summary": summary, "trades": trades,
    }
    Path("data").mkdir(exist_ok=True)
    with Path("data/latest_backtest.json").open("w") as handle:
        json.dump(report, handle, indent=2)
    return report
