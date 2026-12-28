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

    qualified = []
    total = len(symbols)
    for index, symbol in enumerate(symbols, start=1):
        df = market.get(symbol)
        try:
            candidate = evaluate_symbol(symbol, df, benchmark_return, settings.capital_inr)
            if candidate:
                qualified.append(candidate)
        except Exception as exc:
            print(f"Skipping {symbol}: {exc}")
        if index % 25 == 0 or index == total:
            progress(index, total, f"Evaluated {index}/{total} symbols; {len(qualified)} qualified")

    qualified.sort(key=lambda x: x["score"], reverse=True)
    selected = qualified[:settings.max_recommendations]

    # The LLM is only an explanation layer. It must never be able to erase
    # valid deterministic strategy candidates from the published result.
    try:
        graph_result = build_graph().invoke({"candidates": selected})
        explained = graph_result.get("explained") or selected
    except Exception as exc:
        print(f"Agent explanation stage failed; retaining quantitative candidates: {exc}")
        explained = selected

    # Defensive fallback: preserve candidates even if an agent returns an
    # incomplete list. Match by symbol so original numeric trade levels survive.
    source_by_symbol = {item["symbol"]: item for item in selected}
    recommendations = []
    seen = set()
    for item in explained:
        symbol = item.get("symbol")
        if symbol in source_by_symbol and symbol not in seen:
            recommendations.append({**source_by_symbol[symbol], **item})
            seen.add(symbol)
    if not recommendations and selected:
        recommendations = selected

    now = datetime.now(timezone.utc)
    doc = {
        "run_id": str(uuid.uuid4()),
        "as_of_date": now.strftime("%Y-%m-%d"),
        "created_at": now,
        "universe": "NIFTY 500",
        "universe_count": len(symbols),
        "market_data_count": len(market),
        "qualified_count": len(qualified),
        "selected_count": len(selected),
        "capital_inr": settings.capital_inr,
        "recommendations": recommendations,
        "selection_count": len(recommendations),
        "status": "research_only",
        "pipeline_message": (
            f"{len(qualified)} passed quantitative filters; "
            f"{len(recommendations)} top-ranked candidates published."
        ),
        "disclaimer": "Research candidates only; not investment advice or guaranteed returns."
    }
    save_recommendation_run(doc)
    print(
        f"Scanned {len(symbols)} symbols ({len(market)} with data); "
        f"{len(qualified)} qualified; stored {len(recommendations)} candidates."
    )
    return doc


if __name__ == "__main__":
    run_scan()
