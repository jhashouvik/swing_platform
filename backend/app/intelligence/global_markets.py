"""Global cues that usually move Indian equities. Display and context only."""
from ..market.provider import YahooEodProvider

# ticker, name, effect on Indian equities when it rises (+1 helps, -1 hurts, 0 context), move that matters in %
FACTORS = (
    ("^GSPC", "S&P 500", 1, 0.7), ("^IXIC", "Nasdaq", 1, 1.0), ("^N225", "Nikkei", 1, 1.0),
    ("^HSI", "Hang Seng", 1, 1.0), ("BZ=F", "Brent crude", -1, 2.0), ("INR=X", "USD/INR", -1, 0.4),
    ("^VIX", "US VIX", -1, 8.0), ("^TNX", "US 10Y yield", -1, 2.0), ("GC=F", "Gold", 0, 1.0),
)


def assess(bars_by_ticker):
    items, points = [], 0
    for ticker, name, direction, threshold in FACTORS:
        bars = bars_by_ticker.get(ticker)
        if bars is None or len(bars) < 2:
            continue
        last, previous = float(bars["close"].iloc[-1]), float(bars["close"].iloc[-2])
        change = (last / previous - 1) * 100
        effect = direction * (1 if change >= threshold else -1 if change <= -threshold else 0)
        points += effect
        items.append({"name": name, "value": round(last, 2), "change_pct": round(change, 2), "effect": effect,
                      "date": bars["date"].iloc[-1].strftime("%Y-%m-%d")})
    mood = "unavailable" if not items else "supportive" if points >= 2 else "weak" if points <= -2 else "mixed"
    return {"mood": mood, "points": points, "factors": items}


def global_snapshot():
    return assess(YahooEodProvider().fetch_many([f[0] for f in FACTORS], period="5d",
                                               max_age_seconds=3300))
