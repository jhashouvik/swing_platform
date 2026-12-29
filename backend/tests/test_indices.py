import unittest

import pandas as pd

from app.market.indices import quote


class IndexQuoteTests(unittest.TestCase):
    def test_change_is_measured_from_previous_close(self):
        bars = pd.DataFrame({"date": pd.to_datetime(["2027-01-04", "2027-01-05"]), "close": [200.0, 190.0]})
        result = quote("NIFTY 50", bars)
        self.assertEqual((result["value"], result["change"], result["change_pct"]), (190.0, -10.0, -5.0))

    def test_needs_two_bars(self):
        self.assertIsNone(quote("SENSEX", pd.DataFrame({"date": [], "close": []})))


if __name__ == "__main__":
    unittest.main()
