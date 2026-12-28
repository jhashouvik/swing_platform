"""Deterministic market regime score from Yahoo EOD index/VIX and NIFTY 500 breadth."""
import pandas as pd


def _latest_return(frame, days=20):
    if frame is None or len(frame) <= days:
        return None
    close = pd.to_numeric(frame["close"], errors="coerce").dropna()
    if len(close) <= days:
        return None
    return float(close.iloc[-1] / close.iloc[-days-1] - 1)


def _trend_points(value):
    if value is None: return 50
    if value >= 0.03: return 100
    if value > 0: return 70
    if value > -0.03: return 40
    return 10


def calculate_market_sentiment(nifty, bank, vix, market):
    """Score 0-100. Breadth, index trend, bank trend and volatility are observable inputs."""
    nifty_ret = _latest_return(nifty)
    bank_ret = _latest_return(bank)
    vix_close = None
    if vix is not None and not vix.empty:
        vix_close = float(pd.to_numeric(vix["close"], errors="coerce").dropna().iloc[-1])
    breadth_returns = []
    for frame in market.values():
        ret = _latest_return(frame)
        if ret is not None:
            breadth_returns.append(ret)
    breadth = (sum(r > 0 for r in breadth_returns) / len(breadth_returns)) if breadth_returns else 0.5
    breadth_points = min(100, max(0, breadth * 100))
    vix_points = 80 if vix_close is None else (100 if vix_close < 13 else 80 if vix_close < 18 else 55 if vix_close < 23 else 25 if vix_close < 30 else 5)
    nifty_points, bank_points = _trend_points(nifty_ret), _trend_points(bank_ret)
    # Breadth 35%, NIFTY trend 30%, Bank trend 15%, India VIX 20%.
    score = round(breadth_points * .35 + nifty_points * .30 + bank_points * .15 + vix_points * .20, 1)
    regime = "strong_bullish" if score >= 75 else "bullish" if score >= 60 else "neutral" if score >= 45 else "bearish" if score >= 30 else "strong_bearish"
    return {
        "score": score, "regime": regime, "breadth_pct": round(breadth * 100, 1),
        "nifty_20d_return_pct": round(nifty_ret * 100, 2) if nifty_ret is not None else None,
        "bank_20d_return_pct": round(bank_ret * 100, 2) if bank_ret is not None else None,
        "india_vix": round(vix_close, 2) if vix_close is not None else None,
        "inputs_available": {"nifty": nifty_ret is not None, "bank": bank_ret is not None, "vix": vix_close is not None, "breadth_symbols": len(breadth_returns)},
        "note": "Yahoo EOD proxy; FII/DII flows and news sentiment are not included."
    }
