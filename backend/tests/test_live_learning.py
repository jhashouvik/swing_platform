import unittest
from datetime import datetime

import numpy as np
import pandas as pd

from app.config import Settings
from app.intelligence.screen import screen
from app.learning.live import live_signals
from app.learning.model import FEATURES, blend, choose_model, preview
from app.tracker import IST


def signals(n, sign, seed):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        value = float(rng.normal())
        day = str(pd.Timestamp("2025-01-01") + pd.Timedelta(days=i // 4))[:10]
        out.append({"signal_date": day, "exit_date": day, "filled": True, "matured": True,
                    "features": {**{k: 0.0 for k in FEATURES}, "rsi_14": value}, "gross_pnl_pct": sign * value})
    return out


class LiveLearningTests(unittest.TestCase):
    def test_live_weight_grows_with_live_trades(self):
        simulated = signals(1000, 1, 1)
        few, many = (blend(simulated, signals(n, -1, 2), 50, True) for n in (10, 1500))
        self.assertEqual((few["live_share_pct"], many["live_share_pct"]), (2.0, 75.0))
        rsi = FEATURES.index("rsi_14")
        self.assertGreater(few["model"]["coef"][rsi], 0)   # simulated history still decides
        self.assertLess(many["model"]["coef"][rsi], 0)     # live results have taken over
        self.assertEqual(many["live_check"], "passed")

    def test_blended_model_only_ranks_in_on_mode_after_passing(self):
        saved = {"active": False, "blend": blend(signals(1000, 1, 1), signals(20, 1, 2), 50, True)}
        self.assertIs(choose_model(saved, "shadow"), saved)
        self.assertTrue(choose_model(saved, "on")["active"])
        saved["blend"]["active"] = False
        self.assertIs(choose_model(saved, "on"), saved)
        picks = [{"symbol": s, "features": {"rsi_14": v}} for s, v in (("LOW", -2.0), ("HIGH", 2.0))]
        self.assertEqual(preview(saved, picks, 1)["symbols"], ["HIGH"])

    def test_live_trades_come_from_published_and_removed_picks(self):
        pick = {"symbol": "A", "close": 100, "entry_low": 99, "entry_high": 101, "target": 103, "stop_loss": 98,
                "strategy": "momentum", "features": {"rsi_14": 60}}
        bars = pd.DataFrame({"date": pd.to_datetime(["2026-12-30", "2026-12-31"]), "open": [100.0, 100.0],
                             "high": [100.0, 104.0], "low": [100.0, 99.5], "close": [100.0, 103.0]})
        runs = [{"signal_date": "2026-12-30", "created_at": datetime(2026, 12, 30, 11, 0),
                 "recommendations": [pick], "removed_picks": [{**pick, "symbol": "B"}]}]
        got = live_signals(runs, {"A": bars, "B": bars}, datetime(2027, 1, 1, 9, 0, tzinfo=IST), "momentum")
        self.assertEqual([s["symbol"] for s in got], ["A", "B"])
        self.assertAlmostEqual(got[0]["gross_pnl_pct"], 3.0)

    def test_news_removals_keep_their_levels(self):
        bad = {"results_date": "2027-01-05", "news": {}, "headlines": []}
        _, left = screen([{"symbol": "A", "stop_loss": 98}], "2026-12-31", 1, inspector=lambda s, d: bad)
        self.assertEqual(left[0]["pick"]["removed_by"], "news_or_results")

    def test_mode_setting(self):
        self.assertEqual(Settings(learning_mode=" Shadow ").learning_mode, "shadow")
        self.assertEqual(Settings(learning_mode="yes").learning_mode, "off")
