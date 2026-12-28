import csv, uuid
from datetime import datetime, timezone
from pathlib import Path
from .market.provider import YahooEodProvider
from .market.universe_sync import refresh_nifty500
from .strategy.engine import evaluate_symbol
from .agents.graph import build_graph
from .db import save_recommendation_run
from .config import settings
from .scan_manager import update_progress


def load_symbols():
    p = Path("data/nifty500_symbols.csv")
    with p.open(newline="") as f:
        return [r["symbol"].strip().upper() for r in csv.DictReader(f) if r.get("symbol")]


def run_scan(progress_callback=None):
    progress = progress_callback or update_progress
    progress(0, 500, "Refreshing NIFTY 500 constituent list")
    universe_count = refresh_nifty500()
    symbols = load_symbols()
    if universe_count < 450 or len(symbols) < 450:
        raise RuntimeError(f"NIFTY 500 universe validation failed: {len(symbols)} symbols loaded.")

    provider = YahooEodProvider()
    progress(0, len(symbols), "Downloading daily OHLCV in batches")
    market = provider.fetch_many(symbols, period="2y", chunk_size=50)
    if len(market) < 400:
        raise RuntimeError(
            f"Market-data coverage too low: received {len(market)}/{len(symbols)} symbols. "
            "Check provider availability; refusing to publish partial recommendations."
        )

    benchmark = provider.fetch_daily("^NSEI")
    benchmark_return = None
    if not benchmark.empty and len(benchmark) >= 21:
        benchmark_return = float(benchmark["close"].iloc[-1] / benchmark["close"].iloc[-21] - 1)

    candidates = []
    total = len(symbols)
    for index, symbol in enumerate(symbols, start=1):
        df = market.get(symbol)
        try:
            candidate = evaluate_symbol(symbol, df, benchmark_return, settings.capital_inr)
            if candidate:
                candidates.append(candidate)
        except Exception as exc:
            print(f"Skipping {symbol}: {exc}")
        if index % 25 == 0 or index == total:
            progress(index, total, f"Evaluated {index}/{total} symbols; {len(candidates)} qualified")
    candidates.sort(key=lambda x: x["score"], reverse=True)
    candidates = candidates[:settings.max_recommendations]
    result = build_graph().invoke({"candidates": candidates})
    now = datetime.now(timezone.utc)
    doc = {
        "run_id": str(uuid.uuid4()), "as_of_date": now.strftime("%Y-%m-%d"),
        "created_at": now, "universe": "NIFTY 500", "universe_count": len(symbols),
        "market_data_count": len(market), "capital_inr": settings.capital_inr,
        "recommendations": result.get("explained", []),
        "selection_count": len(result.get("explained", [])), "status": "research_only",
        "disclaimer": "Research candidates only; not investment advice or guaranteed returns."
    }
    save_recommendation_run(doc)
    print(f"Scanned {len(symbols)} symbols ({len(market)} with data); stored {doc['selection_count']} candidates.")
    return doc


if __name__ == "__main__":
    run_scan()
