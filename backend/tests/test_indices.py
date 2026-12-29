import unittest

import pandas as pd

from app.market.indices import latest_quote, quote


class IndexQuoteTests(unittest.TestCase):
    def test_change_is_measured_from_previous_close(self):
        bars = pd.DataFrame({"date": pd.to_datetime(["2027-01-04", "2027-01-05"]), "close": [200.0, 190.0]})
        result = quote("NIFTY 50", bars)
        self.assertEqual((result["value"], result["change"], result["change_pct"]), (190.0, -10.0, -5.0))

    def test_needs_two_bars(self):
        self.assertIsNone(quote("SENSEX", pd.DataFrame({"date": [], "close": []})))

    def test_latest_quote_uses_ist_trading_date(self):
        # 29 Dec 2026, 15:31 IST
        info = {"regularMarketPrice": 25274.85, "regularMarketPreviousClose": 25390.65, "regularMarketTime": 1798538460}
        result = latest_quote("NIFTY 50", info)
        self.assertEqual((result["value"], result["change"], result["change_pct"], result["date"]),
                         (25274.85, -115.8, -0.46, "2026-12-29"))

    def test_incomplete_quote_is_rejected(self):
        self.assertIsNone(latest_quote("SENSEX", {"regularMarketPrice": 1.0}))


if __name__ == "__main__":
    unittest.main()
