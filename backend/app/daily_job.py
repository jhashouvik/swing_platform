import csv, uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from .market.provider import YahooEodProvider, completed_bars
from .market.universe_sync import refresh_nifty500
from .strategy.engine import evaluate_symbol
from .agents.graph import build_graph
from .db import save_recommendation_run, recommendation_history, india_today, latest_model
from .tracker import signal_cutoff
from .intelligence.global_markets import global_snapshot
from .intelligence.review import review_candidate
from .intelligence.screen import screen
from .learning.model import apply_learning, choose_model, preview
from .config import settings
from .scan_manager import update_progress
from .market.sentiment import calculate_market_sentiment
from .market.cache import get_or_load


def load_symbols():
    p = Path("data/nifty500_symbols.csv")
    with p.open(newline="") as f:
        return [r["symbol"].strip().upper() for r in csv.DictReader(f) if r.get("symbol")]


def run_scan(progress_callback=None):
    progress = progress_callback or update_progress
    scan_date = india_today()
    provider = YahooEodProvider()
    # Picks belong to the closing prices they were built from, not to the day the button was clicked.
    benchmark = completed_bars(provider.fetch_daily("^NSEI"))
    if benchmark.empty:
        raise RuntimeError("NIFTY 50 benchmark data is unavailable.")
    signal_date = benchmark["date"].iloc[-1].strftime("%Y-%m-%d")
    for existing in recommendation_history(limit=10):
        if signal_cutoff(existing) == signal_date:
            progress(1, 1, f"Picks for the {signal_date} close are already published; next set comes after the next market close.")
            return {**existing, "signal_date": signal_date}

    progress(0, 500, "Refreshing NIFTY 500 constituent list")
    universe_count = refresh_nifty500()
    symbols = load_symbols()
    if universe_count < 450 or len(symbols) < 450:
        raise RuntimeError(f"NIFTY 500 universe validation failed: {len(symbols)} symbols loaded.")

    progress(0, len(symbols), "Downloading daily OHLCV in batches")
    market = provider.fetch_many(symbols, period="2y", chunk_size=50)
    if len(market) < 400:
        raise RuntimeError(f"Market-data coverage too low: received {len(market)}/{len(symbols)} symbols.")

    bank = provider.fetch_daily("^NSEBANK")
    vix = provider.fetch_daily("^INDIAVIX")
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    market = {s: completed_bars(f, now) for s, f in market.items()}
    bank, vix = (completed_bars(f, now) for f in (bank, vix))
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
    sentiment = get_or_load(
        "derived_indicators",
        {"signal_date": signal_date, "benchmark_close": float(benchmark["close"].iloc[-1]),
         "bank_close": float(bank["close"].iloc[-1]) if not bank.empty else None,
         "vix_close": float(vix["close"].iloc[-1]) if not vix.empty else None,
         "breadth_symbols": sorted(market)},
        lambda: calculate_market_sentiment(benchmark, bank, vix, market),
        ttl_seconds=24 * 60 * 60,
    )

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
    saved_model = latest_model(settings.strategy)
    learning_preview = (preview(saved_model, qualified, settings.max_recommendations)
                        if settings.learning_mode != "off" else None)
    qualified, learned_ranking = apply_learning(
        qualified, choose_model(saved_model, settings.learning_mode), settings.learning_enabled)
    progress(len(symbols), len(symbols), "Checking news and results dates for the shortlist")
    try:
        global_context = global_snapshot()
    except Exception as exc:
        print(f"Global market snapshot failed: {exc}")
        global_context = {"mood": "unavailable", "points": 0, "factors": []}
    mode, reviewer = settings.analysis_mode, None
    if mode != "python":
        market_view = {"regime": sentiment.get("regime"), "sentiment_score": sentiment.get("score"),
                       "global_mood": global_context.get("mood")}
        reviewer = lambda candidate, intel: review_candidate(
            candidate, intel, market.get(candidate["symbol"]), market_view)
    selected, left_out = screen(qualified, signal_date, settings.max_recommendations, settings.intelligence_filter,
                                reviewer=reviewer, enforce_review=mode == "llm")
    # Keep removed picks with their levels, so reports and learning can check whether removing them helped.
    removed_picks = [item.pop("pick") for item in left_out if "pick" in item]
    ai_rejected = [pick for pick in removed_picks if pick.get("removed_by") == "ai"]
    reviews = {item["symbol"]: item.pop("ai_review") for item in selected if "ai_review" in item}
    try:
        graph_result = get_or_load(
            "derived_agent_explanations",
            {"signal_date": signal_date, "symbols": [item["symbol"] for item in selected],
             "sentiment": sentiment.get("score")},
            lambda: build_graph().invoke({"candidates": selected, "market_context": str(sentiment)}),
            ttl_seconds=24 * 60 * 60,
        )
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
    recommendations = [{**item, "ai_review": reviews[item["symbol"]]} if item["symbol"] in reviews else item
                       for item in recommendations]

    doc = {
        "run_id": str(uuid.uuid4()), "as_of_date": scan_date, "signal_date": signal_date, "created_at": datetime.now(timezone.utc),
        "universe": "NIFTY 500", "universe_count": len(symbols), "market_data_count": len(market),
        "qualified_count": len(qualified), "selected_count": len(selected), "capital_inr": settings.capital_inr,
        "market_sentiment": sentiment, "recommendations": recommendations,
        "global_context": global_context, "learned_ranking": learned_ranking, "left_out": left_out,
        "analysis_mode": mode, "ai_rejected": ai_rejected, "removed_picks": removed_picks,
        "learning_mode": settings.learning_mode, "learning_preview": learning_preview,
        "selection_count": len(recommendations), "daily_locked": True,
        "strategy": settings.strategy, "status": "research_only",
        "pipeline_message": f"{len(qualified)} passed filters; {len(left_out)} left out on checks; {len(recommendations)} published.",
        "disclaimer": "Research candidates only; not investment advice or guaranteed returns."
    }
    saved = save_recommendation_run(doc)
    return saved or doc


if __name__ == "__main__": run_scan()
