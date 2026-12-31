"""Would smarter selling beat the fixed holding period? python -m app.exit_research [--period 5y] [--refresh]

Momentum strategy only, same entries for every row, different selling rules. A rule acts only on what was
known at the time: a decision made on a day's close takes effect from the next session.
Nothing here changes live picks, the tracker or the simulation.
"""
import argparse
from pathlib import Path

import pandas as pd

from .backtest import _exit_levels, _market_context, _resolve_day, load_market_data, run_backtest

TREND, BREAKEVEN, WEAK, EXTEND = "trend", "breakeven", "weak_market", "hold_winners"
VARIANTS = {
    "fixed (today's rules)": (),
    "protect gain": (BREAKEVEN,),
    "trend break": (TREND,),
    "weak market": (WEAK,),
    "hold winners": (EXTEND,),
    "all together": (BREAKEVEN, TREND, WEAK, EXTEND),
}


def make_trade_rule(rules, sentiment_by_date):
    """A replacement for the backtest's trade simulation that applies the given selling rules."""
    def trade(x, i, candidate, holding_days, intraday=None):
        entry = float(x.iloc[i + 1]["open"])
        if not candidate["entry_low"] <= entry <= candidate["entry_high"]:
            return None
        stop, target = _exit_levels(entry, candidate)
        stop_pct = (entry - stop) / entry
        longest = holding_days * 2 if EXTEND in rules else holding_days
        last = min(i + longest, len(x) - 1)
        for j in range(i + 1, last + 1):
            bar = x.iloc[j]
            hit = _resolve_day(bar, stop, target, candidate.get("symbol"), intraday)
            if hit:
                return entry, hit[0], j, hit[1], stop_pct
            close = float(bar["close"])
            weak = sentiment_by_date.get(pd.Timestamp(bar["date"]), {}).get("score", 50) < 45
            rising = close > float(bar["ema_9"])
            if j - i >= holding_days:
                if not (EXTEND in rules and j - i < longest and close > entry and rising and not weak):
                    return entry, close, j, "time_exit", stop_pct
                if j == len(x) - 1:
                    break
                stop = max(stop, entry)  # never let an extended winner turn into a full loss
            if TREND in rules and not rising and j < len(x) - 1:
                return entry, float(x.iloc[j + 1]["open"]), j + 1, "signal_exit", stop_pct
            if BREAKEVEN in rules and float(bar["high"]) >= entry * 1.015:
                stop = max(stop, entry)
            if WEAK in rules and weak:
                stop = max(stop, entry * 0.99)
        return entry, float(x.iloc[last]["close"]), last, "open", stop_pct
    return trade


def compare(data, period="5y", progress=lambda *_: None):
    sentiment = _market_context(data["market"], data["benchmark"], data["bank"], data["vix"])[3]
    rows = []
    for name, rules in VARIANTS.items():
        print(f"Testing: {name}...", flush=True)
        report = run_backtest(progress, period, "momentum", data, save=False,
                              trade_rule=make_trade_rule(rules, sentiment))
        for split in ("train", "validation", "test"):
            m = report["walk_forward"].get(split, {})
            rows.append({"rules": name, "split": split, **{k: m.get(k) for k in (
                "trades", "win_rate_pct", "average_return_pct", "profit_factor", "total_return_pct")}})
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--period", default="5y")
    parser.add_argument("--refresh", action="store_true", help="download again instead of using the cache")
    args = parser.parse_args()
    cache = Path(f"data/market_cache_{args.period}.pkl")
    if cache.exists() and not args.refresh:
        data = pd.read_pickle(cache)
    else:
        print("Downloading price history (several minutes)...", flush=True)
        data = load_market_data(lambda *_: None, args.period)
        pd.to_pickle(data, cache)
    table = compare(data, args.period)
    table.to_csv("data/exit_comparison.csv", index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
