import csv, uuid
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
from .market.provider import YahooEodProvider
from .market.universe_sync import refresh_nifty500
from .strategy.engine import evaluate_symbol
from .agents.graph import build_graph
from .db import save_recommendation_run
from .config import settings

def load_symbols():
    p = Path("data/nifty500_symbols.csv")
    with p.open(newline="") as f:
        return [r["symbol"].strip().upper() for r in csv.DictReader(f) if r.get("symbol")]

def run_scan():
    # Refresh before every run. Fail closed instead of scanning the checked-in
    # five-symbol sample or an old partial constituent file.
    universe_count = refresh_nifty500()
    symbols = load_symbols()
    if universe_count < 450 or len(symbols) < 450:
        raise RuntimeError(f"NIFTY 500 universe validation failed: {len(symbols)} symbols loaded.")

    provider = YahooEodProvider()
    benchmark = provider.fetch_daily("^NSEI")
    benchmark_return = None
    if not benchmark.empty and len(benchmark) >= 21:
        benchmark_return = float(benchmark["close"].iloc[-1] / benchmark["close"].iloc[-21] - 1)

    candidates = []
    for symbol in symbols:
        try:
            df = provider.fetch_daily(symbol)
            candidate = evaluate_symbol(symbol, df, benchmark_return)
            if candidate and candidate["quantity"] > 0:
                candidates.append(candidate)
        except Exception as e:
            print(f"Skipping {symbol}: {e}")
    candidates.sort(key=lambda x: x["score"], reverse=True)
    candidates = candidates[:settings.max_recommendations]
    result = build_graph().invoke({"candidates": candidates})
    now = datetime.now(timezone.utc)
    doc = {
        "run_id": str(uuid.uuid4()),
        "as_of_date": now.strftime("%Y-%m-%d"),
        "created_at": now,
        "universe": "NIFTY 500",
        "universe_count": len(symbols),
        "capital_inr": settings.capital_inr,
        "recommendations": result.get("explained", []),
        "selection_count": len(result.get("explained", [])),
        "status": "research_only",
        "disclaimer": "Research candidates only; not investment advice or guaranteed returns."
    }
    save_recommendation_run(doc)
    print(f"Scanned {len(symbols)} NIFTY 500 symbols; stored {doc['selection_count']} candidates.")
    return doc

if __name__ == "__main__":
    run_scan()
