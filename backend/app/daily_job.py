import csv, uuid
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from .market.provider import YahooEodProvider, completed_bars
from .market.universe_sync import refresh_nifty500
from .strategy.engine import evaluate_symbol
from .agents.graph import build_graph
from .db import save_recommendation_run, recommendation_for_date, india_today
from .config import settings
from .scan_manager import update_progress
from .market.sentiment import calculate_market_sentiment


def load_symbols():
    p = Path("data/nifty500_symbols.csv")
    with p.open(newline="") as f:
        return [r["symbol"].strip().upper() for r in csv.DictReader(f) if r.get("symbol")]


def run_scan(progress_callback=None):
    progress = progress_callback or update_progress
    scan_date = india_today()
    existing = recommendation_for_date(scan_date)
    if existing and existing.get("provisional") and datetime.now(ZoneInfo("Asia/Kolkata")).time() >= time(16, 0):
        existing = None
    if existing:
        progress(1, 1, f"Today's recommendations are locked ({scan_date}); returning the original daily set.")
        existing["daily_locked"] = True
        return existing

    progress(0, 500, "Refreshing NIFTY 500 constituent list")
    universe_count = refresh_nifty500()
    symbols = load_symbols()
    if universe_count < 450 or len(symbols) < 450:
        raise RuntimeError(f"NIFTY 500 universe validation failed: {len(symbols)} symbols loaded.")

    provider = YahooEodProvider()
    progress(0, len(symbols), "Downloading daily OHLCV in batches")
    market = provider.fetch_many(symbols, period="2y", chunk_size=50)
    if len(market) < 400:
        raise RuntimeError(f"Market-data coverage too low: received {len(market)}/{len(symbols)} symbols.")

    benchmark = provider.fetch_daily("^NSEI")
    bank = provider.fetch_daily("^NSEBANK")
    vix = provider.fetch_daily("^INDIAVIX")
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    market = {s: completed_bars(f, now) for s, f in market.items()}
    benchmark, bank, vix = (completed_bars(f, now) for f in (benchmark, bank, vix))
    if benchmark.empty:
        raise RuntimeError("NIFTY 50 benchmark data is unavailable.")
    last_session = benchmark["date"].iloc[-1]
    # A symbol without the latest candle would produce a signal from stale prices.
    market = {s: f for s, f in market.items() if not f.empty and f["date"].iloc[-1] >= last_session}
    if len(market) < 400:
        raise RuntimeError(f"Only {len(market)} symbols have data for {last_session:%Y-%m-%d}; try again later.")
    close = benchmark["close"]
    benchmark_uptrend = len(close) >= 200 and bool(close.iloc[-1] > close.tail(200).mean())
    benchmark_return = None
    if not benchmark.empty and len(benchmark) >= 21:
        benchmark_return = float(benchmark["close"].iloc[-1] / benchmark["close"].iloc[-21] - 1)
    sentiment = calculate_market_sentiment(benchmark, bank, vix, market)

    qualified = []
    for index, symbol in enumerate(symbols, start=1):
        try:
            candidate = evaluate_symbol(symbol, market.get(symbol), benchmark_return, settings.capital_inr, sentiment,
                                        settings.strategy, benchmark_uptrend)
            if candidate: qualified.append(candidate)
        except Exception as exc:
            print(f"Skipping {symbol}: {exc}")
        if index % 25 == 0 or index == len(symbols):
            progress(index, len(symbols), f"Evaluated {index}/{len(symbols)} symbols; {len(qualified)} qualified")
    qualified.sort(key=lambda x: (x["score"], x["rank_value"]), reverse=True)
    selected = qualified[:settings.max_recommendations]
    try:
        graph_result = build_graph().invoke({"candidates": selected, "market_context": str(sentiment)})
        explained = graph_result.get("explained") or selected
    except Exception as exc:
        print(f"Agent explanation stage failed; retaining quantitative candidates: {exc}")
        explained = selected
    source_by_symbol = {item["symbol"]: item for item in selected}
    recommendations, seen = [], set()
    for item in explained:
        symbol = item.get("symbol")
        if symbol in source_by_symbol and symbol not in seen:
            recommendations.append({**source_by_symbol[symbol], **item})
            seen.add(symbol)
    if not recommendations and selected: recommendations = selected

    doc = {
        "run_id": str(uuid.uuid4()), "as_of_date": scan_date, "created_at": datetime.now(timezone.utc),
        "universe": "NIFTY 500", "universe_count": len(symbols), "market_data_count": len(market),
        "qualified_count": len(qualified), "selected_count": len(selected), "capital_inr": settings.capital_inr,
        "market_sentiment": sentiment, "recommendations": recommendations,
        "selection_count": len(recommendations), "daily_locked": True,
        "strategy": settings.strategy, "provisional": now.time() < time(16, 0), "status": "research_only",
        "pipeline_message": f"{len(qualified)} passed filters; {len(recommendations)} daily candidates published.",
        "disclaimer": "Research candidates only; not investment advice or guaranteed returns."
    }
    saved = save_recommendation_run(doc)
    return saved or doc


if __name__ == "__main__": run_scan()
