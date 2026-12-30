"""Current global cues and market headlines, cached for 15 minutes."""
from datetime import datetime
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

from .global_markets import global_snapshot
from .news import fetch_headlines, score_news

_lock = Lock()
_cache = {"at": None, "value": None}


def market_intelligence(max_age_seconds=900):
    from ..market.cache import get_or_load
    return get_or_load("derived_market_intelligence", {"scope": "global_india_news"}, 
                       lambda: _market_intelligence_uncached(max_age_seconds), ttl_seconds=max_age_seconds)

def _market_intelligence_uncached(max_age_seconds=900):
    with _lock:
        if _cache["at"] is not None and monotonic() - _cache["at"] < max_age_seconds:
            return _cache["value"]
        try:
            snapshot = global_snapshot()
        except Exception as exc:
            print(f"Global market snapshot failed: {exc}")
            snapshot = {"mood": "unavailable", "points": 0, "factors": []}
        try:
            headlines = fetch_headlines("Indian stock market Nifty Sensex RBI FII", limit=6)
        except Exception as exc:
            print(f"Market news failed: {exc}")
            headlines = []
        value = {"global": snapshot, "headlines": headlines,
                 "news": score_news("the Indian stock market", headlines),
                 "updated_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()}
        _cache.update(at=monotonic(), value=value)
        return value
