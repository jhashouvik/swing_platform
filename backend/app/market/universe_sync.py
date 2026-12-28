"""Refresh the NIFTY 500 equity universe from published NSE Indices CSVs.

The scan fails closed if the exchange endpoints cannot provide a plausible
constituent list; it never silently treats the five-symbol sample as NIFTY 500.
"""
from io import BytesIO
from pathlib import Path

import pandas as pd
import requests

CONSTITUENT_URLS = (
    "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
    "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
    "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    "Accept": "text/csv,application/csv,*/*",
    "Referer": "https://www.niftyindices.com/",
}


def refresh_nifty500(output_path="data/nifty500_symbols.csv", minimum_symbols=450):
    last_error = None
    for url in CONSTITUENT_URLS:
        try:
            response = requests.get(url, headers=HEADERS, timeout=30)
            response.raise_for_status()
            frame = pd.read_csv(BytesIO(response.content))
            frame.columns = [str(column).strip() for column in frame.columns]
            symbol_column = next((column for column in frame.columns if column.lower() == "symbol"), None)
            if symbol_column is None:
                raise ValueError(f"CSV does not contain a Symbol column: {frame.columns.tolist()}")
            series_column = next((column for column in frame.columns if column.lower() == "series"), None)
            if series_column:
                frame = frame[frame[series_column].astype(str).str.upper().eq("EQ")]
            symbols = (
                frame[symbol_column].dropna().astype(str).str.strip().str.upper()
                .str.replace(".NS", "", regex=False)
            )
            symbols = symbols[symbols.str.fullmatch(r"[A-Z0-9&-]+")].drop_duplicates().sort_values()
            if len(symbols) < minimum_symbols:
                raise ValueError(f"Only {len(symbols)} valid symbols received; refusing to replace universe.")
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            pd.DataFrame({"symbol": symbols.tolist()}).to_csv(path, index=False)
            print(f"Refreshed NIFTY 500 universe with {len(symbols)} EQ symbols from {url}")
            return len(symbols)
        except Exception as exc:
            last_error = exc
            print(f"Constituent source failed ({url}): {exc}")
    raise RuntimeError(
        "Could not refresh the NIFTY 500 universe from official CSV endpoints. "
        "The scan was stopped to avoid presenting a partial universe. "
        f"Last error: {last_error}"
    )


if __name__ == "__main__":
    refresh_nifty500()
