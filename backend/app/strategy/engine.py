from .indicators import calculate_indicators


def score_indicated_row(symbol: str, r, benchmark_return_20=None, capital_inr=100000, market_sentiment=None):
    """Deterministic technical + market-regime score; shared by live scan and backtest."""
    required = ["rsi_14", "ema_9", "ema_21", "sma_20", "macd_line", "macd_hist",
                "macd_signal", "volume_ratio", "avg_value_20", "return_5", "return_20"]
    if any(k not in r or pd_is_missing(r[k]) for k in required):
        return None
    if r.close < 50 or r.avg_value_20 < 20_000_000:
        return None
    if not 50 <= r.rsi_14 <= 68 or r.volume_ratio < 1.2:
        return None
    if not (r.close > r.ema_21 and r.ema_9 > r.ema_21):
        return None

    momentum = 1 if r.return_5 > 0 and r.return_20 > 0 else 0
    volume = min(float(r.volume_ratio) / 2, 1)
    trend = 1 if r.ema_9 > r.ema_21 and r.close > r.ema_21 else 0
    macd = 1 if r.macd_line > r.macd_signal and r.macd_hist > 0 else 0
    relative = 0.5 if benchmark_return_20 is None else (1 if r.return_20 > benchmark_return_20 else 0)
    technical_score = momentum * 25 + volume * 20 + trend * 25 + macd * 15 + relative * 15
    sentiment_score = float((market_sentiment or {}).get("score", 50))
    if sentiment_score < 30:
        return None
    # Market conditions contribute 20%; technical setup contributes 80%.
    score = technical_score * .8 + sentiment_score * .2
    if sentiment_score < 45 and score < 78:
        return None
    if score < 70:
        return None

    close = float(r.close)
    entry_low, entry_high = close * 0.9925, close * 1.0075
    sizing_entry = entry_high
    stop, target = sizing_entry * 0.98, sizing_entry * 1.03
    risk_budget, allocation_cap = capital_inr * 0.005, capital_inr * 0.25
    qty = max(0, min(int(risk_budget / (sizing_entry - stop)), int(allocation_cap / sizing_entry)))
    if qty <= 0:
        return None
    return {
        "symbol": symbol, "score": round(score, 1), "technical_score": round(technical_score, 1),
        "market_sentiment_score": sentiment_score, "market_regime": (market_sentiment or {}).get("regime", "neutral"),
        "close": round(close, 2), "entry_low": round(entry_low, 2), "entry_high": round(entry_high, 2),
        "target": round(target, 2), "stop_loss": round(stop, 2), "quantity": qty,
        "estimated_allocation_inr": round(qty * sizing_entry, 2), "rsi": round(float(r.rsi_14), 1),
        "volume_ratio": round(float(r.volume_ratio), 2), "holding_period": "3–4 trading days",
        "technical_facts": {"ema9_above_ema21": bool(r.ema_9 > r.ema_21),
            "close_above_ema21": bool(r.close > r.ema_21), "macd_bullish": bool(macd),
            "volume_ratio": round(float(r.volume_ratio), 2), "return_5_pct": round(float(r.return_5 * 100), 2),
            "return_20_pct": round(float(r.return_20 * 100), 2)}
    }


def pd_is_missing(value):
    try:
        import pandas as pd
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return True


def evaluate_symbol(symbol: str, raw, benchmark_return_20=None, capital_inr=100000, market_sentiment=None):
    if raw is None or len(raw) < 60:
        return None
    return score_indicated_row(symbol, calculate_indicators(raw).iloc[-1], benchmark_return_20, capital_inr, market_sentiment)
