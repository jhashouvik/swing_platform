"""Do sector strength, a 20-day crossover, more liquidity or price action help? python -m app.factor_research [--period 5y] [--refresh]

The definitions were fixed before seeing any result:
  * Strong sector: its stocks' average 20-day return beats NIFTY 50's on that day.
  * About to cross: close up to 1% below the 20-day average, higher than 5 days ago, volume 1.2 times normal.
  * 5 crore: the live momentum rules, only for stocks trading at least 5 crore a day on average.
  * Price breakout: close above the previous 20-day high, in the top quarter of the day's range,
    volume 1.5 times normal, at least 5 crore traded a day.
Every row uses the same target (3%), stop (2%) and holding period. Live picks are not changed.
"""
import argparse
from io import BytesIO
from pathlib import Path

import pandas as pd
import requests

from .backtest import _market_context, load_market_data, run_backtest
from .market.universe_sync import CONSTITUENT_URLS, HEADERS
from .strategy.engine import pd_is_missing, score_indicated_row

INDUSTRY_FILE = Path("data/nifty500_industry.csv")
NEAR_PCT = 0.01
LIQUID_VALUE = 50_000_000  # 5 crore a day


def load_industries():
    """{symbol: industry} from the exchange's NIFTY 500 list, saved after the first download."""
    if not INDUSTRY_FILE.exists():
        for url in CONSTITUENT_URLS:
            try:
                response = requests.get(url, headers=HEADERS, timeout=30)
                response.raise_for_status()
                frame = pd.read_csv(BytesIO(response.content))
                frame.columns = [str(c).strip().lower() for c in frame.columns]
                frame = frame[["symbol", "industry"]].dropna()
                if len(frame) < 450:
                    raise ValueError(f"only {len(frame)} rows")
                INDUSTRY_FILE.parent.mkdir(exist_ok=True)
                frame.to_csv(INDUSTRY_FILE, index=False)
                break
            except Exception as exc:
                print(f"Sector list failed from {url}: {exc}")
        else:
            raise SystemExit("Could not download the sector list. Open one of the links above in a browser and "
                             f"save the file as backend/{INDUSTRY_FILE} with columns symbol,industry.")
    frame = pd.read_csv(INDUSTRY_FILE)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    return {str(s).strip().upper(): str(i).strip() for s, i in zip(frame["symbol"], frame["industry"])}


def strong_sectors(indexed, benchmark_returns, industries):
    """{date: industries whose average 20-day return beats the index}. Uses that day's closes only."""
    returns = pd.DataFrame({s: x["return_20"] for s, x in indexed.items() if s in industries})
    by_sector = returns.T.groupby(industries).mean().T
    return {date: {name for name, value in row.items() if value > benchmark_returns.get(date, float("inf"))}
            for date, row in by_sector.iterrows()}


def crossover_candidate(symbol, r, sentiment):
    """A stock just under its 20-day average and rising towards it."""
    needed = ("close", "sma_20", "return_5", "return_20", "volume_ratio", "avg_value_20")
    if any(pd_is_missing(r[k]) for k in needed):
        return None
    close, average = float(r["close"]), float(r["sma_20"])
    score = float((sentiment or {}).get("score", 50))
    if close < 50 or r["avg_value_20"] < LIQUID_VALUE or score < 30:
        return None
    if not (average * (1 - NEAR_PCT) <= close < average and r["return_5"] > 0 and r["volume_ratio"] >= 1.2):
        return None
    return {"symbol": symbol, "strategy": "momentum",  # reuses the 3% target and 2% stop
            "score": round(min(float(r["volume_ratio"]), 5) * 20, 1), "rank_value": float(r["return_20"]),
            "entry_low": close * 0.9925, "entry_high": close * 1.0075}


def breakout_candidate(symbol, r, sentiment):
    """A strong close above the recent range."""
    needed = ("close", "high", "low", "high_20_prev", "return_20", "volume_ratio", "avg_value_20")
    if any(pd_is_missing(r[k]) for k in needed):
        return None
    close, high, low = float(r["close"]), float(r["high"]), float(r["low"])
    score = float((sentiment or {}).get("score", 50))
    if close < 50 or r["avg_value_20"] < LIQUID_VALUE or score < 30 or high <= low:
        return None
    if not (close > r["high_20_prev"] and (close - low) / (high - low) >= 0.75 and r["volume_ratio"] >= 1.5):
        return None
    return {"symbol": symbol, "strategy": "momentum",  # reuses the 3% target and 2% stop
            "score": round(min(float(r["volume_ratio"]), 5) * 20, 1), "rank_value": float(r["return_20"]),
            "entry_low": close * 0.9925, "entry_high": close * 1.0075}


def make_signal_rule(entry, industries=None, strong=None):
    def rule(symbol, r, benchmark_return, capital, sentiment, date):
        if strong is not None and industries.get(symbol) not in strong.get(date, ()):
            return None
        if entry == "cross":
            return crossover_candidate(symbol, r, sentiment)
        if entry == "breakout":
            return breakout_candidate(symbol, r, sentiment)
        if entry == "liquid" and not r["avg_value_20"] >= LIQUID_VALUE:
            return None
        return score_indicated_row(symbol, r, benchmark_return, capital, sentiment, "momentum")
    return rule


def compare(data, industries, period="5y"):
    indexed, _, benchmark_returns, _ = _market_context(data["market"], data["benchmark"], data["bank"], data["vix"])
    strong = strong_sectors(indexed, benchmark_returns, industries)
    variants = {
        "momentum (live rules)": make_signal_rule("momentum"),
        "momentum + strong sector": make_signal_rule("momentum", industries, strong),
        "20-day crossover": make_signal_rule("cross"),
        "crossover + strong sector": make_signal_rule("cross", industries, strong),
        "momentum + 5 crore": make_signal_rule("liquid"),
        "price breakout": make_signal_rule("breakout"),
    }
    rows = []
    for name, rule in variants.items():
        print(f"Testing: {name}...", flush=True)
        report = run_backtest(lambda *_: None, period, "momentum", data, save=False, signal_rule=rule)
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
    industries = load_industries()
    cache = Path(f"data/market_cache_{args.period}.pkl")
    if cache.exists() and not args.refresh:
        data = pd.read_pickle(cache)
    else:
        print("Downloading price history (several minutes)...", flush=True)
        data = load_market_data(lambda *_: None, args.period)
        pd.to_pickle(data, cache)
    table = compare(data, industries, args.period)
    table.to_csv("data/factor_comparison.csv", index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
