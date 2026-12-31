"""Yahoo Finance EOD adapter.

For development only: Yahoo Finance availability, throttling and terms may vary.
Production trading research should use a licensed NSE market-data provider.
"""
import time
import json
from datetime import datetime, time as clock_time
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from .cache import get_or_load
from .calendar import IST


def completed_bars(frame, now=None):
    """Drop today's candle until the NSE session has closed and data has settled."""
    now = now or datetime.now(ZoneInfo("Asia/Kolkata"))
    if frame is None or frame.empty or now.time() >= clock_time(16, 0):
        return frame
    return frame[frame["date"] < pd.Timestamp(now.date())].reset_index(drop=True)


class YahooEodProvider:
    def fetch_daily(self, symbol: str, period="2y") -> pd.DataFrame:
        result = self.fetch_many([symbol], period=period)
        return result.get(symbol, pd.DataFrame())

    def fetch_many(self, symbols: list[str], period="2y", chunk_size=50, auto_adjust=True,
                   max_age_seconds=6 * 60 * 60) -> dict[str, pd.DataFrame]:
        """Read/write shared OHLCV in bounded batches so cache documents stay below Mongo's 16 MB limit."""
        clean = list(dict.fromkeys(str(s).strip().upper() for s in symbols if s))
        now = datetime.now(IST)
        session = now.strftime("%Y-%m-%d") + ("-eod" if now.time() >= clock_time(16, 0) else "-intraday")
        output = {}
        for offset in range(0, len(clean), chunk_size):
            batch = clean[offset:offset + chunk_size]
            key = {"symbols": sorted(batch), "period": period, "auto_adjust": auto_adjust, "session": session}
            if max_age_seconds < 6 * 60 * 60:  # never serve a longer-lived copy to a caller wanting fresh prices
                key["max_age"] = max_age_seconds

            def load(batch=batch):
                frames = self._fetch_many_uncached(batch, period, chunk_size, auto_adjust)
                return {symbol: json.loads(frame.to_json(orient="records", date_format="iso"))
                        for symbol, frame in frames.items()}

            records = get_or_load(
                "daily_ohlcv", key, load,
                ttl_seconds=lambda rows, size=len(batch): max_age_seconds if len(rows) >= max(1, int(size * 0.9)) else 60,
                wait_seconds=660,
            )
            for symbol, rows in records.items():
                frame = pd.DataFrame(rows)
                if not frame.empty:
                    frame["date"] = pd.to_datetime(frame["date"])
                    output[symbol] = frame
        return output

    def _fetch_many_uncached(self, symbols: list[str], period="2y", chunk_size=50, auto_adjust=True) -> dict[str, pd.DataFrame]:
        """Download symbols in batches instead of issuing 500 serial HTTP calls."""
        clean = list(dict.fromkeys(str(s).strip().upper() for s in symbols if s))
        output: dict[str, pd.DataFrame] = {}
        for offset in range(0, len(clean), chunk_size):
            batch = clean[offset:offset + chunk_size]
            # Indices (^NSEI), futures (BZ=F) and currencies (INR=X) take no exchange suffix.
            tickers = [s if s.startswith("^") or "=" in s else f"{s}.NS" for s in batch]
            try:
                raw = yf.download(
                    tickers=tickers,
                    period=period,
                    interval="1d",
                    auto_adjust=auto_adjust,
                    group_by="ticker",
                    threads=True,
                    progress=False,
                    timeout=25,
                )
            except Exception as exc:
                print(f"Yahoo batch {offset // chunk_size + 1} failed: {exc}")
                time.sleep(1)
                continue

            if raw is None or raw.empty:
                time.sleep(0.5)
                continue

            for symbol, ticker in zip(batch, tickers):
                try:
                    if isinstance(raw.columns, pd.MultiIndex):
                        if ticker in raw.columns.get_level_values(0):
                            frame = raw[ticker].copy()
                        elif ticker in raw.columns.get_level_values(-1):
                            frame = raw.xs(ticker, axis=1, level=-1).copy()
                        else:
                            continue
                    elif len(batch) == 1:
                        frame = raw.copy()
                    else:
                        continue

                    frame = frame.rename_axis("date").reset_index()
                    frame.columns = [str(c).lower().replace(" ", "_") for c in frame.columns]
                    if "adj_close" in frame.columns and "close" not in frame.columns:
                        frame["close"] = frame["adj_close"]
                    required = ["date", "open", "high", "low", "close", "volume"]
                    if not all(c in frame.columns for c in required):
                        continue
                    frame = frame[required].dropna(subset=["open", "high", "low", "close"])
                    frame["date"] = pd.to_datetime(frame["date"], utc=True).dt.tz_convert(None)
                    frame = frame.sort_values("date").reset_index(drop=True)
                    if not frame.empty:
                        output[symbol] = frame
                except Exception as exc:
                    print(f"Could not parse {symbol}: {exc}")
            time.sleep(0.5)
        return output
