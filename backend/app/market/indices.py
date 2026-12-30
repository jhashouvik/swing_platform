"""Latest NIFTY 50, SENSEX and Bank NIFTY values with the change from the previous close."""
from datetime import datetime
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

import yfinance as yf

from .provider import YahooEodProvider

INDICES = (("^NSEI", "NIFTY 50"), ("^BSESN", "SENSEX"), ("^NSEBANK", "BANK NIFTY"))
_lock = Lock()
_cache = {"at": None, "value": None}


def latest_quote(name, info):
    """Yahoo's latest quote, the figure its website shows. None if any field is missing."""
    value, previous, at = (info.get(k) for k in ("regularMarketPrice", "regularMarketPreviousClose", "regularMarketTime"))
    if not value or not previous or not at:
        return None
    return {"name": name, "value": round(value, 2), "change": round(value - previous, 2),
            "change_pct": round((value / previous - 1) * 100, 2),
            "date": datetime.fromtimestamp(at, ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")}


def fetch_quote(symbol, name):
    try:
        return latest_quote(name, yf.Ticker(symbol).info)
    except Exception as exc:
        print(f"Yahoo quote for {symbol} failed: {exc}")
        return None


def quote(name, bars):
    """Fallback: last daily bar against the one before it. Can lag the latest quote."""
    if bars is None or len(bars) < 2:
        return None
    last, previous = float(bars["close"].iloc[-1]), float(bars["close"].iloc[-2])
    return {"name": name, "value": round(last, 2), "change": round(last - previous, 2),
            "change_pct": round((last / previous - 1) * 100, 2), "date": bars["date"].iloc[-1].strftime("%Y-%m-%d")}


def index_quotes(max_age_seconds=30):
    from .cache import get_or_load
    def load():
        return _index_quotes_uncached(max_age_seconds)
    return get_or_load("live_market_data", {"type": "index_quotes"}, load, ttl_seconds=max(30, max_age_seconds))

def _index_quotes_uncached(max_age_seconds=30):
    with _lock:
        if _cache["at"] is not None and monotonic() - _cache["at"] < max_age_seconds:
            return _cache["value"]
        previous = _cache["value"]
        quotes = {symbol: fetch_quote(symbol, name) for symbol, name in INDICES}
        missing = [symbol for symbol, q in quotes.items() if not q]
        bars = YahooEodProvider().fetch_many(missing, period="5d") if missing else {}
        last_good = {item["name"]: item for item in previous["items"]} if previous else {}
        items = []
        for symbol, name in INDICES:
            item = quotes[symbol] or quote(name, bars.get(symbol))
            # Never replace a value with one from an older day.
            old = last_good.get(name)
            if old and (not item or item["date"] < old["date"]):
                item = old
            if item:
                items.append(item)
        # Keep the last good values if Yahoo fails for a moment.
        value = {"items": items, "updated_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()} if items or not previous else previous
        _cache.update(at=monotonic(), value=value)
        return value
