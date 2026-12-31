import unittest

import numpy as np
import pandas as pd

from app.momentum_research import run

DATES = pd.bdate_range("2024-01-01", periods=400)


def bars(daily_change):
    close = 100 * (1 + daily_change) ** np.arange(len(DATES))
    return pd.DataFrame({"date": DATES, "open": close, "close": close, "volume": 1e7})


class SlowMomentumTests(unittest.TestCase):
    market = {"UP": bars(0.002), "FLAT": bars(0.0), "DOWN": bars(-0.001)}

    def test_holds_the_strongest_and_starts_after_the_decision_day(self):
        curve, traded = run(self.market, bars(0.001), hold=1, keep_within=1)
        self.assertEqual(curve.iloc[0], 1.0)  # nothing is bought on the day it is chosen
        self.assertAlmostEqual(curve.iloc[-1], (1 / 1.0025) * 1.002 ** (len(curve) - 2), places=2)
        self.assertGreater(traded, 0.9)

    def test_stays_in_cash_when_the_index_is_falling(self):
        curve, traded = run(self.market, bars(-0.001), hold=1, keep_within=1)
        self.assertEqual((curve.iloc[-1], traded), (1.0, 0.0))


if __name__ == "__main__":
    unittest.main()
