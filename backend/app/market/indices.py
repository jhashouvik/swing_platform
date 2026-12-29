"""Latest NIFTY 50, SENSEX and Bank NIFTY values with the change from the previous close."""
from datetime import datetime
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

from .provider import YahooEodProvider

INDICES = (("^NSEI", "NIFTY 50"), ("^BSESN", "SENSEX"), ("^NSEBANK", "BANK NIFTY"))
_lock = Lock()
_cache = {"at": None, "value": None}


def quote(name, bars):
    """Last bar against the one before it. Today's bar is still forming during market hours."""
    if bars is None or len(bars) < 2:
        return None
    last, previous = float(bars["close"].iloc[-1]), float(bars["close"].iloc[-2])
    return {"name": name, "value": round(last, 2), "change": round(last - previous, 2),
            "change_pct": round((last / previous - 1) * 100, 2), "date": bars["date"].iloc[-1].strftime("%Y-%m-%d")}


def index_quotes(max_age_seconds=30):
    with _lock:
        if _cache["at"] is not None and monotonic() - _cache["at"] < max_age_seconds:
            return _cache["value"]
        bars = YahooEodProvider().fetch_many([symbol for symbol, _ in INDICES], period="5d")
        items = [q for symbol, name in INDICES if (q := quote(name, bars.get(symbol)))]
        previous = _cache["value"]
        # Keep the last good values if Yahoo fails for a moment.
        value = {"items": items, "updated_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()} if items or not previous else previous
        _cache.update(at=monotonic(), value=value)
        return value
