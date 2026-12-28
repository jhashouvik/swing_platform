import csv, uuid
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
from .market.provider import YahooEodProvider
from .strategy.engine import evaluate_symbol
from .agents.graph import build_graph
from .db import save_recommendation_run
from .config import settings

def load_symbols():
    p = Path("data/nifty500_symbols.csv")
    with p.open(newline="") as f:
        return [r["symbol"].strip().upper() for r in csv.DictReader(f) if r.get("symbol")]

def run_scan():
    provider = YahooEodProvider()
    benchmark = provider.fetch_daily("^NSEI") if False else pd.DataFrame()
    benchmark_return = None
    candidates = []
    for symbol in load_symbols():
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
        "capital_inr": settings.capital_inr,
        "recommendations": result.get("explained", []),
        "selection_count": len(result.get("explained", [])),
        "status": "research_only",
        "disclaimer": "Research candidates only; not investment advice or guaranteed returns."
    }
    save_recommendation_run(doc)
    print(f"Stored {doc['selection_count']} candidates.")
    return doc

if __name__ == "__main__":
    run_scan()
