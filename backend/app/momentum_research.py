"""Test a slower momentum idea: python -m app.momentum_research [--period 5y] [--refresh]

The rules were fixed before seeing any result. Do not tune them to make the table look better.
  * At each month's last close, rank stocks by their 6 and 12 month returns, ignoring the latest month.
  * Hold the 20 strongest in equal parts. Keep a holding while it stays in the top 40.
  * If NIFTY 50 closes the month below its 200-day average, hold cash instead.
  * Trade at the next session's open, paying 0.25% on every rupee bought or sold.
Nothing here changes live picks, the tracker or the simulation.
"""
import argparse
from pathlib import Path

import pandas as pd

from .backtest import load_market_data

HOLD, KEEP_WITHIN = 20, 40
SIX_MONTHS, TWELVE_MONTHS, SKIP = 126, 252, 21  # trading days
COST_PER_SIDE = 0.0025
MIN_DAILY_VALUE = 5e7  # 5 crore traded a day on average


def _wide(market, column):
    return pd.DataFrame({s: f.set_index("date")[column] for s, f in market.items() if f is not None and len(f)}).sort_index()


def run(market, benchmark, hold=HOLD, keep_within=KEEP_WITHIN, cash_rule=True, cost=COST_PER_SIDE):
    """Daily value of 1 unit of money. hold=None means every eligible stock (the comparison basket)."""
    close, opening, volume = (_wide(market, c) for c in ("close", "open", "volume"))
    last = close.ffill()
    liquid = (close * volume).rolling(20).mean() >= MIN_DAILY_VALUE
    recent = last.shift(SKIP)
    strength = (recent / last.shift(SIX_MONTHS) - 1 + recent / last.shift(TWELVE_MONTHS) - 1) / 2
    index = benchmark.set_index("date")["close"]
    uptrend = (index >= index.rolling(200).mean()).reindex(close.index).ffill().fillna(False)

    cash, units, pending, curve, traded = 1.0, {}, None, {}, 0.0
    dates = close.index
    for n in range(TWELVE_MONTHS, len(dates)):
        day = dates[n]
        if pending is not None:
            picks, slots = pending
            price = {s: opening.at[day, s] for s in set(units) | set(picks)}
            price = {s: p if pd.notna(p) else last.iat[n - 1, last.columns.get_loc(s)] for s, p in price.items()}
            equity = cash + sum(q * price[s] for s, q in units.items())
            wanted = {s: equity / slots for s in picks if pd.notna(opening.at[day, s]) or s in units}
            for s in sorted(set(units) | set(wanted), key=lambda s: wanted.get(s, 0) - units.get(s, 0) * price[s]):
                change = wanted.get(s, 0) - units.get(s, 0) * price[s]  # sales first, to free the money
                if change > 0:
                    change = min(change, cash / (1 + cost))
                cash -= change + abs(change) * cost
                traded += abs(change)
                units[s] = units.get(s, 0) + change / price[s]
                if s not in wanted:
                    units.pop(s)
            pending = None
        curve[day] = cash + sum(q * last.at[day, s] for s, q in units.items())

        month_end = n + 1 < len(dates) and dates[n + 1].month != day.month
        if month_end or n == TWELVE_MONTHS:  # decide on this close, trade at the next open
            if cash_rule and not uptrend.at[day]:
                pending = ([], 1)
                continue
            ranked = strength.loc[day][liquid.loc[day] & close.loc[day].notna()].dropna().sort_values(ascending=False)
            if hold is None:
                picks = list(ranked.index)
                pending = (picks, max(len(picks), 1))
                continue
            kept = [s for s in ranked.index[:keep_within] if s in units][:hold]
            picks = kept + [s for s in ranked.index if s not in kept][:hold - len(kept)]
            pending = (picks, hold)
    return pd.Series(curve), traded


def _describe(name, curve):
    years = max((curve.index[-1] - curve.index[0]).days / 365.25, 1 / 365.25)
    row = {"what": name, "total_pct": (curve.iloc[-1] - 1) * 100,
           "per_year_pct": (curve.iloc[-1] ** (1 / years) - 1) * 100,
           "biggest_fall_pct": (1 - curve / curve.cummax()).max() * 100}
    year_end = curve.groupby(curve.index.year).last()
    for year, value in year_end.items():
        row[str(year)] = (value / year_end.get(year - 1, 1.0) - 1) * 100
    return {k: round(float(v), 1) if k != "what" else v for k, v in row.items()}


def compare(market, benchmark):
    strategy, traded = run(market, benchmark)
    basket, _ = run(market, benchmark, hold=None, cash_rule=False, cost=0.0)
    index = benchmark.set_index("date")["close"].reindex(strategy.index).ffill()
    table = pd.DataFrame([
        _describe("slow momentum", strategy),
        _describe("NIFTY 50", index / index.iloc[0]),
        _describe("average NIFTY 500 stock", basket),
    ])
    return table, traded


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
    table, traded = compare(data["market"], data["benchmark"])
    table.to_csv("data/momentum_comparison.csv", index=False)
    print(table.to_string(index=False))
    print(f"Money traded by slow momentum: {traded:.1f} times the starting amount (costs included above).")


if __name__ == "__main__":
    main()
