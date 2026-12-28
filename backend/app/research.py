"""Compare all strategies on the same data: python -m app.research [--period 5y] [--refresh]

Choose a strategy on the train and validation rows. Look at the test row last, once.
"""
import argparse
from pathlib import Path

import pandas as pd

from .backtest import load_market_data, run_backtest
from .strategy.engine import STRATEGIES


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--period", default="5y")
    parser.add_argument("--refresh", action="store_true", help="download again instead of using the cache")
    args = parser.parse_args()
    cache = Path(f"data/market_cache_{args.period}.pkl")
    quiet = lambda *_: None
    if cache.exists() and not args.refresh:
        data = pd.read_pickle(cache)
    else:
        print("Downloading price history (several minutes)...")
        data = load_market_data(quiet, args.period)
        pd.to_pickle(data, cache)

    rows = []
    for strategy in STRATEGIES:
        print(f"Backtesting {strategy}...")
        report = run_backtest(quiet, args.period, strategy, data, save=False)
        for split in ("train", "validation", "test"):
            m = report["walk_forward"].get(split, {})
            rows.append({"strategy": strategy, "split": split, **{k: m.get(k) for k in (
                "trades", "win_rate_pct", "average_return_pct", "profit_factor", "total_return_pct")}})
    table = pd.DataFrame(rows)
    table.to_csv("data/strategy_comparison.csv", index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
