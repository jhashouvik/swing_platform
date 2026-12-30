"""When one day touches both target and stop, use 5-minute bars to see which came first."""
from datetime import date, timedelta
import json

import pandas as pd
import yfinance as yf

MAX_AGE_DAYS = 59  # Yahoo keeps 5-minute history for about 60 days


def first_touch(bars, stop, target):
    """('target'|'stop_loss') exit for the first 5-minute bar that reaches a level, else None."""
    for bar in bars.itertuples():
        # If one 5-minute bar holds both, keep the cautious answer.
        if bar.open <= stop:
            return float(bar.open), "stop_loss"
        if bar.low <= stop:
            return float(stop), "stop_loss"
        if bar.high >= target:
            return float(target), "target"
    return None


class IntradayResolver:
    def __init__(self, auto_adjust=True):
        self.auto_adjust, self.cache = auto_adjust, {}

    def _fetch_bars(self, symbol, day):
        key = (symbol, day)
        if key not in self.cache:
            start = date.fromisoformat(day)
            frame = None
            if (date.today() - start).days <= MAX_AGE_DAYS:
                try:
                    frame = yf.Ticker(f"{symbol}.NS").history(
                        start=start, end=start + timedelta(days=1), interval="5m", auto_adjust=self.auto_adjust)
                    frame = frame.rename(columns=str.lower)[["open", "high", "low", "close"]].dropna()
                except Exception as exc:
                    print(f"No 5-minute data for {symbol} on {day}: {exc}")
                    return None  # try again next time
            self.cache[key] = frame
        return self.cache[key]


    def bars(self, symbol, day):
        key = (symbol, day)
        if key not in self.cache:
            from .cache import get_or_load
            def load():
                frame = self._fetch_bars(symbol, day)
                return {"_empty": True} if frame is None else json.loads(frame.to_json(orient="records"))
            records = get_or_load("live_intraday_ohlcv", {"symbol": symbol, "day": day},
                                  load, ttl_seconds=300)
            self.cache[key] = None if records is None or records == {"_empty": True} else pd.DataFrame(records)
        return self.cache[key]

    def __call__(self, symbol, day, stop, target):
        bars = self.bars(symbol, pd.Timestamp(day).strftime("%Y-%m-%d"))
        return None if bars is None or bars.empty else first_touch(bars, stop, target)
