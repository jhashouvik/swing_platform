import unittest

import pandas as pd

from app.backtest import _simulate_trade
from app.exit_research import make_trade_rule

PICK = {"symbol": "X", "strategy": "momentum", "entry_low": 99, "entry_high": 101}


def frame(*rows):
    """rows are (open, high, low, close); the first row is the signal day."""
    x = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    x["date"] = pd.bdate_range("2026-01-01", periods=len(x))
    x["ema_9"] = 99.0
    return x


FLAT = (100, 100.5, 99.5, 100)


class ExitRuleTests(unittest.TestCase):
    def run_rule(self, x, *rules):
        return make_trade_rule(rules, {})(x, 0, PICK, 4)

    def test_no_rules_matches_the_backtest(self):
        for x in (frame(*[FLAT] * 8), frame(FLAT, (100, 104, 99, 103), FLAT), frame(FLAT, FLAT)):
            expected, got = _simulate_trade(x, 0, PICK, 4), self.run_rule(x)
            self.assertEqual(expected[:3], got[:3])

    def test_protected_gain_sells_at_the_buy_price_from_the_next_day(self):
        x = frame(FLAT, (100, 102, 99.5, 101), (100.5, 101, 99, 99.5), FLAT)
        self.assertEqual(self.run_rule(x, "breakeven")[1:4], (100.0, 2, "stop_loss"))

    def test_trend_break_sells_at_the_next_open(self):
        x = frame(FLAT, (100, 100, 98.5, 98.8), (98.6, 99, 98.2, 98.5), FLAT)
        self.assertEqual(self.run_rule(x, "trend")[1:4], (98.6, 2, "signal_exit"))

    def test_rising_stock_is_held_longer(self):
        up = (101, 101.5, 100.5, 101)
        x = frame(FLAT, FLAT, *[up] * 9)
        self.assertEqual(self.run_rule(x)[2], 4)
        self.assertEqual(self.run_rule(x, "hold_winners")[2], 8)


if __name__ == "__main__":
    unittest.main()
