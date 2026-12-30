"""Check shortlisted stocks for bad news and imminent results before publishing them."""
from datetime import date, timedelta

import yfinance as yf

from .news import fetch_headlines, score_news

RESULTS_WINDOW_DAYS = 7  # covers a 4-5 session holding period


def company_facts(symbol):
    """Company name and next results date. Either may be unknown."""
    name, dates = symbol, []
    ticker = yf.Ticker(f"{symbol}.NS")
    try:
        name = ticker.info.get("longName") or symbol
    except Exception as exc:
        print(f"No company name for {symbol}: {exc}")
    try:
        dates = (ticker.calendar or {}).get("Earnings Date") or []
    except Exception as exc:
        print(f"No results calendar for {symbol}: {exc}")
    return name, dates


def next_results(dates, signal_date):
    start = date.fromisoformat(signal_date)
    upcoming = sorted(d for d in dates if start < d <= start + timedelta(days=RESULTS_WINDOW_DAYS))
    return upcoming[0].isoformat() if upcoming else None



def inspect(symbol, signal_date):
    from ..market.cache import get_or_load
    return get_or_load(
        "derived_company_intelligence",
        {"symbol": symbol, "signal_date": signal_date},
        lambda: _inspect_uncached(symbol, signal_date),
        ttl_seconds=24 * 60 * 60,
    )


def rejection_reason(intel):
    if intel.get("results_date"):
        return f"Results due on {intel['results_date']}"
    news = intel.get("news", {})
    # Keyword matching is crude, so it needs a stronger signal than the model to reject.
    limit = -1 if news.get("method") == "llm" else -2
    if news.get("score") is not None and news["score"] <= limit:
        return "Negative news" + (f": {news['reason']}" if news.get("reason") else "")
    return None


def _inspect_uncached(symbol, signal_date):
    name, dates = company_facts(symbol)
    try:
        headlines = fetch_headlines(f'"{name}" stock')
        news = score_news(name, headlines)
    except Exception as exc:
        print(f"News unavailable for {symbol}: {exc}")
        headlines, news = [], {"score": None, "label": "not checked", "reason": "", "method": "none"}
    return {"company": name, "results_date": next_results(dates, signal_date), "news": news,
            "headlines": headlines[:3]}


def screen(candidates, signal_date, wanted, apply_filter=True, inspector=inspect, max_checks=12):
    """Walk the ranked list until `wanted` stocks pass. Returns (selected, left_out)."""
    selected, left_out = [], []
    for candidate in candidates[:max_checks]:
        if len(selected) == wanted:
            break
        intel = inspector(candidate["symbol"], signal_date)
        reason = rejection_reason(intel)
        if reason and apply_filter:
            left_out.append({"symbol": candidate["symbol"], "reason": reason})
        else:
            selected.append({**candidate, "intelligence": {**intel, "warning": reason}})
    return selected, left_out
