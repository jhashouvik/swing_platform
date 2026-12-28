import pandas as pd
import pandas_ta_classic as ta

def calculate_indicators(df: pd.DataFrame) -> pd.DataFrame:
    x = df.copy().sort_values("date").reset_index(drop=True)
    x["rsi_14"] = ta.rsi(x["close"], length=14)
    x["ema_9"] = ta.ema(x["close"], length=9)
    x["ema_21"] = ta.ema(x["close"], length=21)
    x["sma_20"] = ta.sma(x["close"], length=20)
    macd = ta.macd(x["close"], fast=12, slow=26, signal=9)
    if macd is not None:
        x = pd.concat([x, macd], axis=1)
        x["macd_line"] = macd.iloc[:, 0]
        x["macd_hist"] = macd.iloc[:, 1]
        x["macd_signal"] = macd.iloc[:, 2]
    x["volume_avg_20"] = ta.sma(x["volume"], length=20)
    x["volume_ratio"] = x["volume"] / x["volume_avg_20"]
    x["avg_value_20"] = ta.sma(x["close"] * x["volume"], length=20)
    x["return_5"] = x["close"].pct_change(5)
    x["return_20"] = x["close"].pct_change(20)
    x["high_20_prev"] = x["high"].shift(1).rolling(20).max()
    x["sma_5"] = x["close"].rolling(5).mean()
    x["sma_50"] = x["close"].rolling(50).mean()
    x["sma_200"] = x["close"].rolling(200).mean()
    x["rsi_2"] = ta.rsi(x["close"], length=2)
    prev_close = x["close"].shift(1)
    true_range = pd.concat([x["high"] - x["low"], (x["high"] - prev_close).abs(), (x["low"] - prev_close).abs()], axis=1).max(axis=1)
    x["atr_14"] = true_range.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    return x
