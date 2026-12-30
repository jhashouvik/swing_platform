import unittest

import pandas as pd

from app.backtest import _resolve_day
from app.market.intraday import first_touch

DAY = {"date": pd.Timestamp("2027-01-05"), "open": 301, "high": 312, "low": 294, "close": 296}


def five_minute(*rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"])


class IntradayTests(unittest.TestCase):
    def test_target_reached_first_counts_as_target(self):
        bars = five_minute((301, 311, 300, 309), (309, 309, 294, 295))
        found = _resolve_day(DAY, 295, 310, "X", lambda s, d, stop, target: first_touch(bars, stop, target))
        self.assertEqual(found, (310.0, "target"))

    def test_stop_reached_first_counts_as_stop(self):
        bars = five_minute((301, 302, 294, 296), (296, 312, 296, 311))
        self.assertEqual(first_touch(bars, 295, 310), (295.0, "stop_loss"))

    def test_without_intraday_data_the_stop_is_assumed(self):
        self.assertEqual(_resolve_day(DAY, 295, 310, "X", lambda *a: None)[1], "stop_loss")


if __name__ == "__main__":
    unittest.main()
