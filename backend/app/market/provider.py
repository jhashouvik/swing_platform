import pandas as pd
import yfinance as yf

class YahooEodProvider:
    """Development adapter only. Replace with a licensed market-data API in production."""
    def fetch_daily(self, symbol: str, period="2y") -> pd.DataFrame:
        ticker = symbol if symbol.startswith("^") else f"{symbol}.NS"
        df = yf.Ticker(ticker).history(period=period, interval="1d", auto_adjust=True)
        if df.empty:
            return pd.DataFrame()
        df = df.rename_axis("date").reset_index()
        df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
        df.columns = [str(c).lower().replace(" ", "_") for c in df.columns]
        return df[["date", "open", "high", "low", "close", "volume"]].dropna()
