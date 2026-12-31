import unittest

import pandas as pd

from app.factor_research import crossover_candidate, make_signal_rule, strong_sectors

ROW = {"close": 99.5, "sma_20": 100.0, "return_5": 0.02, "return_20": 0.01, "volume_ratio": 1.5,
       "avg_value_20": 1e8}


class FactorResearchTests(unittest.TestCase):
    def test_only_a_rising_stock_just_under_the_average_counts(self):
        self.assertIsNotNone(crossover_candidate("A", ROW, {"score": 60}))
        for change in ({"close": 100.5}, {"close": 98.5}, {"return_5": -0.01}, {"volume_ratio": 1.0}):
            self.assertIsNone(crossover_candidate("A", {**ROW, **change}, {"score": 60}))

    def test_sector_filter_keeps_only_sectors_beating_the_index(self):
        day = pd.Timestamp("2026-01-02")
        indexed = {s: pd.DataFrame({"return_20": [v]}, index=[day]) for s, v in (("A", 0.05), ("B", -0.02))}
        industries = {"A": "IT", "B": "Metals"}
        strong = strong_sectors(indexed, {day: 0.01}, industries)
        self.assertEqual(strong[day], {"IT"})
        rule = make_signal_rule("cross", industries, strong)
        self.assertIsNotNone(rule("A", ROW, 0.01, 100000, {"score": 60}, day))
        self.assertIsNone(rule("B", ROW, 0.01, 100000, {"score": 60}, day))


if __name__ == "__main__":
    unittest.main()
