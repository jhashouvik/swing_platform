"""Historical walk-forward simulation. Uses only information available on each signal date."""
import csv, json
from collections import defaultdict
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

    trades, completed = [], 0
    for symbol, x in indexed.items():
        x = x.reset_index()
        next_available = 60
        for i in range(60, len(x) - 1):
            if i < next_available: continue
            row, date = x.iloc[i], pd.Timestamp(x.iloc[i]["date"])
            sentiment = sentiment_by_date.get(date, {"score": 50, "regime": "neutral"})
            candidate = score_indicated_row(symbol, row, benchmark_returns.get(date), settings.capital_inr, sentiment)
            if not candidate: continue
            entry_bar, entry = x.iloc[i + 1], float(x.iloc[i + 1]["open"])
            if not candidate["entry_low"] <= entry <= candidate["entry_high"]: continue
            target, stop = entry * 1.03, entry * .98
            exit_price, exit_date, reason = None, None, "time_exit"
            last_j = min(i + 4, len(x) - 1)
            for j in range(i + 1, last_j + 1):
                bar = x.iloc[j]
                if float(bar["low"]) <= stop: exit_price, reason = stop, "stop_loss"
                elif float(bar["high"]) >= target: exit_price, reason = target, "target"
                else: continue
                exit_date = pd.Timestamp(bar["date"]); break
            if exit_price is None: exit_price, exit_date = float(x.iloc[last_j]["close"]), pd.Timestamp(x.iloc[last_j]["date"])
            qty = min(int(settings.capital_inr * .25 / entry), int(settings.capital_inr * .005 / (entry * .02)))
            trades.append({"symbol": symbol, "signal_date": date.strftime("%Y-%m-%d"), "entry_date": pd.Timestamp(entry_bar["date"]).strftime("%Y-%m-%d"), "exit_date": exit_date.strftime("%Y-%m-%d"), "entry": round(entry,2), "exit": round(exit_price,2), "pnl_pct": round((exit_price/entry-1)*100,3), "pnl_inr": round((exit_price-entry)*qty,2), "quantity": qty, "exit_reason": reason, "score": candidate["score"], "market_sentiment_score": sentiment["score"], "market_regime": sentiment["regime"]})
            next_available = last_j + 1
        completed += 1
        if completed % 25 == 0 or completed == len(indexed): progress(completed, len(indexed), f"Backtested {completed}/{len(indexed)} symbols; {len(trades)} trades")

    frame = pd.DataFrame(trades)
    if frame.empty: summary = {"trades": 0, "message": "No qualifying historical setups in the selected period."}
    else:
        wins = int((frame.pnl_pct > 0).sum()); gp = float(frame.loc[frame.pnl_inr > 0, "pnl_inr"].sum()); gl = abs(float(frame.loc[frame.pnl_inr < 0, "pnl_inr"].sum()))
        summary = {"trades": len(trades), "win_rate_pct": round(wins/len(trades)*100,2), "average_return_pct": round(float(frame.pnl_pct.mean()),3), "median_return_pct": round(float(frame.pnl_pct.median()),3), "total_pnl_inr": round(float(frame.pnl_inr.sum()),2), "profit_factor": round(gp/gl,3) if gl else None, "target_hits": int((frame.exit_reason=="target").sum()), "stop_hits": int((frame.exit_reason=="stop_loss").sum()), "time_exits": int((frame.exit_reason=="time_exit").sum()), "best_trade_pct": round(float(frame.pnl_pct.max()),3), "worst_trade_pct": round(float(frame.pnl_pct.min()),3)}
    by_date = []
    if not frame.empty:
        for date, group in frame.groupby("signal_date"):
            picks = group.sort_values("score", ascending=False).head(5)
            by_date.append({"signal_date": date, "recommendations": picks.to_dict(orient="records"), "recommendation_count": len(picks), "average_return_pct": round(float(picks.pnl_pct.mean()),3), "total_pnl_inr": round(float(picks.pnl_inr.sum()),2), "win_rate_pct": round(float((picks.pnl_pct > 0).mean()*100),2)})
        by_date.sort(key=lambda item: item["signal_date"], reverse=True)
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "universe": "NIFTY 500", "period": period, "universe_count": len(symbols), "market_data_count": len(market), "assumptions": {"signal": "Signal and market sentiment calculated at each historical close using only that date's data; no look-ahead", "entry": "Next session open, only if within ±0.75% entry zone", "target": "3% from actual entry", "stop_loss": "2% from actual entry", "max_holding": "4 trading sessions", "same_bar_target_and_stop": "Stop assumed first", "costs": "Brokerage, taxes, slippage and liquidity impact excluded", "position_sizing": "0.5% capital risk budget and 25% capital allocation cap"}, "summary": summary, "datewise_top5": by_date, "trades": trades}
    Path("data").mkdir(exist_ok=True)
    Path("data/latest_backtest.json").write_text(json.dumps(report, indent=2, default=str))
    return report
