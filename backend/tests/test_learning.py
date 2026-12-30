import unittest

import numpy as np
import pandas as pd

from app.learning.model import FEATURES, apply_learning, train


def history(signal_strength, days=400, per_day=12, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-01", periods=days + 1).strftime("%Y-%m-%d")
    rows = []
    for d in range(days):
        for _ in range(per_day):
            f = {k: float(rng.normal()) for k in FEATURES}
            rows.append({"signal_date": dates[d], "exit_date": dates[d + 1], "matured": True, "filled": True,
                         "score": float(rng.random()), "features": f,
                         "gross_pnl_pct": signal_strength * f["rsi_14"] + float(rng.normal(0, 2))})
    return rows


class LearningTests(unittest.TestCase):
    def test_real_pattern_is_learned_and_used(self):
        result = train(history(1.0), 50, 4)
        self.assertTrue(result["active"])
        ranked, used = apply_learning([{"symbol": "LOW", "features": {"rsi_14": -2.0}},
                                       {"symbol": "HIGH", "features": {"rsi_14": 2.0}}], result)
        self.assertTrue(used)
        self.assertEqual(ranked[0]["symbol"], "HIGH")

    def test_noise_is_not_used(self):
        result = train(history(0.0), 50, 4)
        self.assertFalse(result["active"])
        picks = [{"symbol": "A"}]
        self.assertEqual(apply_learning(picks, result), (picks, False))


if __name__ == "__main__":
    unittest.main()
