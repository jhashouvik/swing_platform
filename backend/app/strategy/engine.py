from ..learning.model import signal_features
from .indicators import calculate_indicators


STRATEGIES = ("momentum", "pullback", "breakout")


def score_indicated_row(symbol: str, r, benchmark_return_20=None, capital_inr=100000, market_sentiment=None,
                        strategy="momentum", benchmark_uptrend=True):
    """Shared by live scan and backtest, so both apply identical rules."""
    if strategy == "momentum":
        candidate = _score_momentum(symbol, r, benchmark_return_20, capital_inr, market_sentiment)
    elif strategy in ("pullback", "breakout"):
        candidate = _score_atr(symbol, r, benchmark_return_20, capital_inr, market_sentiment, strategy, benchmark_uptrend)
    else:
        raise ValueError(f"Unknown strategy '{strategy}'; choose one of {STRATEGIES}")
    if candidate:
        candidate["features"] = signal_features(r, benchmark_return_20, (market_sentiment or {}).get("score", 50))
    return candidate


def _score_atr(symbol, r, benchmark_return_20, capital_inr, market_sentiment, strategy, benchmark_uptrend):
    """Volatility-scaled setups. Experimental: validate with app.research before use."""
    required = ["sma_5", "sma_50", "sma_200", "rsi_2", "atr_14", "volume_ratio", "avg_value_20",
                "return_20", "high_20_prev"]
    if any(k not in r or pd_is_missing(r[k]) for k in required):
        return None
    close, atr = float(r.close), float(r.atr_14)
    if close < 50 or r.avg_value_20 < 100_000_000 or atr <= 0:
        return None
    # Long-only setups need both the market and the stock in a long-term uptrend.
    if not benchmark_uptrend or not (close > r.sma_200 and r.sma_50 > r.sma_200):
        return None
    relative = float(r.return_20) - float(benchmark_return_20 or 0)
    atr_pct = atr / close

    if strategy == "pullback":
        # Short, sharp dip inside an uptrend; exit on the bounce.
        if r.rsi_2 >= 10 or close >= r.sma_5:
            return None
        score = 100 - float(r.rsi_2) * 2
        rank = (10 - float(r.rsi_2)) + atr_pct * 100
        stop_distance, target_distance, hold, exit_rule = 2.5 * atr, None, 7, "close_above_sma5"
        entry_low, entry_high = close * 0.97, close * 1.01
    else:
        # Volume-backed 20-day breakout in a stock outperforming the index.
        if not (close > r.high_20_prev and r.volume_ratio >= 1.8 and relative > 0):
            return None
        if (close - r.sma_50) > 5 * atr:  # already over-extended
            return None
        score = min(100.0, 70 + float(r.volume_ratio) * 3 + relative * 50)
        rank = relative / atr_pct
        stop_distance, target_distance, hold, exit_rule = 2.0 * atr, 4.0 * atr, 15, "target"
        entry_low, entry_high = close * 0.99, close * 1.015

    stop = entry_high - stop_distance
    qty = max(0, min(int(capital_inr * 0.005 / stop_distance), int(capital_inr * 0.25 / entry_high)))
    if qty <= 0 or stop <= 0:
        return None
    sentiment = market_sentiment or {}
    return {
        "symbol": symbol, "strategy": strategy, "score": round(score, 1), "rank_value": round(rank, 4),
        "market_sentiment_score": float(sentiment.get("score", 50)), "market_regime": sentiment.get("regime", "neutral"),
        "close": round(close, 2), "entry_low": round(entry_low, 2), "entry_high": round(entry_high, 2),
        "target": round(entry_high + target_distance, 2) if target_distance else None,
        "stop_loss": round(stop, 2), "stop_distance": stop_distance, "target_distance": target_distance,
        "max_holding_days": hold, "exit_rule": exit_rule, "quantity": qty,
        "estimated_allocation_inr": round(qty * entry_high, 2), "volume_ratio": round(float(r.volume_ratio), 2),
        "holding_period": f"up to {hold} trading days",
        "technical_facts": {"above_sma200": True, "rsi_2": round(float(r.rsi_2), 1),
            "atr_pct": round(atr_pct * 100, 2), "volume_ratio": round(float(r.volume_ratio), 2),
            "return_20_pct": round(float(r.return_20 * 100), 2), "exit_rule": exit_rule},
    }


def _score_momentum(symbol, r, benchmark_return_20, capital_inr, market_sentiment):
    """Original 3% target / 2% stop momentum baseline."""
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
        "symbol": symbol, "strategy": "momentum", "score": round(score, 1),
        # The score saturates and ties often, so break ties on strength per unit of volatility, not symbol name.
        "rank_value": round(float(r.return_20) / max(float(r.atr_14) / close, 0.005), 4) if "atr_14" in r and not pd_is_missing(r.atr_14) else 0.0,
        "technical_score": round(technical_score, 1),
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


def evaluate_symbol(symbol: str, raw, benchmark_return_20=None, capital_inr=100000, market_sentiment=None,
                    strategy="momentum", benchmark_uptrend=True):
    if raw is None or len(raw) < 60:
        return None
    return score_indicated_row(symbol, calculate_indicators(raw).iloc[-1], benchmark_return_20, capital_inr, market_sentiment,
                               strategy, benchmark_uptrend)
