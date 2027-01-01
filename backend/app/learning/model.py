"""Learn from past wins and losses which qualified signals tend to do better.

A ridge regression predicts each signal's net return. It is retrained on all history and is
only used to rank live picks if it beats the current ranking on later data it did not train on.
"""
import numpy as np
import pandas as pd

FEATURES = ("rsi_14", "volume_ratio", "return_5", "return_20", "relative_20", "atr_pct",
            "above_ema21", "macd_strength", "below_high_20", "market_score")
MIN_HOLDOUT_TRADES = 200
MIN_GAIN_PCT = 0.10   # average net return per trade, in percentage points
MIN_T_STAT = 2.0      # the daily improvement must be unlikely to be luck


def signal_features(r, benchmark_return_20, market_score):
    """Values known at the signal close, shared by the backtest and the live scan."""
    def ratio(top, bottom):
        try:
            value = float(r[top]) / float(r[bottom]) - 1
        except (KeyError, TypeError, ZeroDivisionError):
            return None
        return value if np.isfinite(value) else None

    def number(key):
        value = r.get(key)
        return None if value is None or pd.isna(value) else float(value)

    close, atr, hist, ret = number("close"), number("atr_14"), number("macd_hist"), number("return_20")
    values = {
        "rsi_14": number("rsi_14"), "volume_ratio": number("volume_ratio"), "return_5": number("return_5"),
        "return_20": ret, "relative_20": None if ret is None else ret - float(benchmark_return_20 or 0),
        "atr_pct": atr / close if atr and close else None, "above_ema21": ratio("close", "ema_21"),
        "macd_strength": hist / close if hist is not None and close else None,
        "below_high_20": ratio("close", "high_20_prev"), "market_score": float(market_score),
    }
    if values["volume_ratio"] is not None:
        values["volume_ratio"] = float(np.log1p(max(values["volume_ratio"], 0)))
    return values


def _matrix(frame, mean, std):
    x = np.array([[np.nan if f.get(k) is None else f[k] for k in FEATURES] for f in frame["features"]], dtype=float)
    z = np.clip((x - mean) / std, -5, 5)
    return np.nan_to_num(z)  # a missing value counts as average


def fit(frame, penalty=50.0, weights=None):
    raw = np.array([[np.nan if f.get(k) is None else f[k] for k in FEATURES] for f in frame["features"]], dtype=float)
    mean, std = np.nanmean(raw, axis=0), np.nanstd(raw, axis=0)
    mean, std = np.nan_to_num(mean), np.where(np.nan_to_num(std) > 1e-12, std, 1.0)
    z = _matrix(frame, mean, std)
    y = frame["net"].clip(-8, 8).to_numpy(dtype=float)
    w = np.ones(len(y)) if weights is None else np.asarray(weights, dtype=float)
    average = float(np.average(y, weights=w))
    coef = np.linalg.solve(z.T @ (z * w[:, None]) + penalty * np.eye(len(FEATURES)), z.T @ (w * (y - average)))
    return {"features": list(FEATURES), "mean": mean.tolist(), "std": std.tolist(),
            "coef": coef.tolist(), "intercept": average}


def predict(model, frame):
    z = _matrix(frame, np.array(model["mean"]), np.array(model["std"]))
    return z @ np.array(model["coef"]) + model["intercept"]


def _published(frame, order, limit):
    """The top picks per day by `order`, keeping only those that could be bought."""
    top = frame.sort_values(["signal_date"] + order, ascending=[True] + [False] * len(order))
    top = top.groupby("signal_date", sort=False).head(limit)
    return top[top["filled"]]


def _metrics(trades):
    net = trades["net"]
    losses = -net[net < 0].sum()
    return {"trades": int(len(net)), "win_rate_pct": round(float((net > 0).mean() * 100), 1) if len(net) else None,
            "average_return_pct": round(float(net.mean()), 3) if len(net) else None,
            "profit_factor": round(float(net[net > 0].sum() / losses), 3) if losses else None}


def weaknesses(trades, top=3):
    """Conditions under which past trades lost the most on average."""
    values = pd.DataFrame(list(trades["features"]), index=trades.index)
    conditions = {
        "Weak market (score below 45)": values.market_score < 45,
        "Strong market (score above 60)": values.market_score > 60,
        "RSI above 65": values.rsi_14 > 65,
        "Volume over 4 times average": values.volume_ratio > np.log1p(4),
        "Up more than 8% in 5 days": values.return_5 > 0.08,
        "Highly volatile (ATR above 4%)": values.atr_pct > 0.04,
        "More than 8% above 21-day average": values.above_ema21 > 0.08,
    }
    found = [{"condition": name, **_metrics(trades[mask])} for name, mask in conditions.items() if mask.sum() >= 100]
    overall = trades["net"].mean()
    worse = [c for c in found if c["average_return_pct"] < overall]
    return sorted(worse, key=lambda c: c["average_return_pct"])[:top]


def train(signals, cost_bps, limit):
    """Fit on older signals, judge on the latest quarter of dates, then decide whether to use it."""
    frame = pd.DataFrame([s for s in signals if s.get("matured") and s.get("features")])
    if frame.empty or "gross_pnl_pct" not in frame:
        return {"active": False, "reason": "Not enough history to learn from."}
    frame["net"] = frame["gross_pnl_pct"] - cost_bps / 100
    dates = sorted(frame["signal_date"].unique())
    if len(dates) < 200:
        return {"active": False, "reason": "Not enough history to learn from."}
    start = dates[int(len(dates) * .75)]
    filled = frame[frame["filled"]]
    # Training trades must have closed before the holdout starts.
    training = filled[filled["exit_date"] < start]
    holdout = frame[frame["signal_date"] >= start].copy()
    if len(training) < 500:
        return {"active": False, "reason": "Not enough closed trades to learn from."}
    model = fit(training)
    holdout["predicted"] = predict(model, holdout)
    order = ["score"] + (["rank_value"] if "rank_value" in holdout else [])
    current, learned = _published(holdout, order, limit), _published(holdout, ["predicted"], limit)
    gain_by_day = (learned.groupby("signal_date")["net"].mean() - current.groupby("signal_date")["net"].mean()).dropna()
    spread = gain_by_day.std()
    t_stat = float(gain_by_day.mean() / spread * np.sqrt(len(gain_by_day))) if spread else 0.0
    before, after = _metrics(current), _metrics(learned)
    active = bool(after["trades"] >= MIN_HOLDOUT_TRADES
                  and after["average_return_pct"] - before["average_return_pct"] >= MIN_GAIN_PCT
                  and t_stat >= MIN_T_STAT)
    return {
        "active": active,
        "reason": "Beat the current ranking on unseen data." if active
                  else "Did not clearly beat the current ranking on unseen data, so picks are unchanged.",
        "profitable": bool((after["average_return_pct"] or 0) > 0),
        "holdout_from": start, "t_stat": round(t_stat, 2), "current": before, "learned": after,
        "trained_on": int(len(filled)), "weaknesses": weaknesses(filled),
        "model": fit(filled) if active else None,  # once proven, learn from everything
    }


LIVE_HALF = 500       # with this many closed live trades, live and simulated history weigh the same
LIVE_CHECK_FROM = 200  # from here the blended model must also order unseen live trades correctly


def _closed(signals, cost_bps):
    frame = pd.DataFrame([s for s in signals if s.get("matured") and s.get("features") and s.get("filled")])
    if not frame.empty:
        frame["net"] = frame["gross_pnl_pct"] - cost_bps / 100
    return frame


def _blended_fit(simulated, live):
    weight = len(simulated) / LIVE_HALF  # per live trade, so live share = n / (n + LIVE_HALF)
    both = pd.concat([simulated, live], ignore_index=True)
    return fit(both, weights=[1.0] * len(simulated) + [weight] * len(live))


def blend(signals, live_signals, cost_bps, past_check_passed):
    """A model trained on simulated and live trades together, leaning on live ones as they accumulate."""
    simulated, live = _closed(signals, cost_bps), _closed(live_signals, cost_bps)
    count = len(live)
    result = {"live_trades": count, "live_share_pct": round(count / (count + LIVE_HALF) * 100, 1), "active": False,
              "model": None, "live_check": "not enough live trades yet"}
    if simulated.empty or not count:
        return {**result, "reason": "No closed live trades yet." if not count else "No simulated history."}
    result["model"] = _blended_fit(simulated, live)
    live_ok = True
    if count >= LIVE_CHECK_FROM:
        live = live.sort_values("signal_date").reset_index(drop=True)
        newer = live[live["signal_date"] >= live["signal_date"].iloc[int(count * .75)]]
        older = live[live["exit_date"] < newer["signal_date"].iloc[0]]
        ordered = newer.assign(predicted=predict(_blended_fit(simulated, older), newer)).sort_values("predicted")
        half = len(ordered) // 2
        live_ok = bool(half and ordered["net"].iloc[half:].mean() > ordered["net"].iloc[:half].mean())
        result["live_check"] = "passed" if live_ok else "failed"
    result["active"] = bool(past_check_passed and live_ok)
    result["reason"] = ("Passed the safety checks." if result["active"] else
                        "Did not pass the safety checks, so it does not change picks.")
    return result


def choose_model(saved, mode):
    """The model that may re-rank live picks. Only `on` lets the blended one do it, and only if it passed."""
    combined = (saved or {}).get("blend") or {}
    if mode == "on" and combined.get("active") and combined.get("model"):
        return {"active": True, "model": combined["model"]}
    return saved


def preview(saved, qualified, limit):
    """What the blended model would put first, whether or not it is allowed to."""
    combined = (saved or {}).get("blend") or {}
    if not (combined.get("model") and qualified):
        return None
    ranked, _ = apply_learning(qualified, {"active": True, "model": combined["model"]})
    return {"symbols": [c["symbol"] for c in ranked[:limit]], "live_trades": combined["live_trades"],
            "live_share_pct": combined["live_share_pct"]}


def apply_learning(qualified, learned, enabled=True):
    """Re-rank by the learned estimate, only when the latest training run passed its check."""
    if not (enabled and qualified and learned and learned.get("active") and learned.get("model")):
        return qualified, False
    estimates = predict(learned["model"], pd.DataFrame({"features": [c.get("features") or {} for c in qualified]}))
    ranked = [{**c, "learned_score": round(float(v), 3)} for c, v in zip(qualified, estimates)]
    return sorted(ranked, key=lambda c: c["learned_score"], reverse=True), True
