import unittest
from datetime import datetime
from unittest.mock import patch

import pandas as pd

from app.backtest import _apply_today, _daily_history, _recent_days, _simulate_trade, _top_daily_trades
from app.config import Settings
from app.market.provider import YahooEodProvider, completed_bars


def bars(rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close", "sma_5"])


class StrategyTests(unittest.TestCase):
    def test_ties_are_broken_by_strength_not_symbol_order(self):
        frame = pd.DataFrame([
            {"signal_date": "2026-01-02", "symbol": "AAA", "score": 90, "rank_value": 1},
            {"signal_date": "2026-01-02", "symbol": "ZZZ", "score": 90, "rank_value": 5},
        ])
        self.assertEqual(_top_daily_trades(frame, 1).symbol.tolist(), ["ZZZ"])

    def test_bounce_exit_fills_at_following_open(self):
        x = bars([[100, 101, 99, 100, 102], [100, 101, 99, 100, 102], [101, 104, 100, 103, 101], [104, 105, 103, 104, 102]])
        candidate = {"strategy": "pullback", "entry_low": 97, "entry_high": 101, "stop_distance": 5,
                     "target_distance": None, "max_holding_days": 7, "exit_rule": "close_above_sma5"}
        entry, exit_price, index, reason, stop_pct = _simulate_trade(x, 0, candidate, 4)
        self.assertEqual((entry, exit_price, index, reason, stop_pct), (100.0, 104.0, 3, "signal_exit", 0.05))

    def test_missed_entry_zone_is_not_filled(self):
        x = bars([[100, 101, 99, 100, 100], [110, 111, 109, 110, 100]])
        candidate = {"strategy": "momentum", "entry_low": 99, "entry_high": 101}
        self.assertIsNone(_simulate_trade(x, 0, candidate, 4))

    def test_unfinished_session_is_dropped(self):
        frame = pd.DataFrame({"date": pd.to_datetime(["2026-01-01", "2026-01-02"])})
        self.assertEqual(len(completed_bars(frame, datetime(2026, 1, 2, 11, 0))), 1)
        self.assertEqual(len(completed_bars(frame, datetime(2026, 1, 2, 16, 15))), 2)

    def test_index_tickers_get_no_nse_suffix(self):
        with patch("app.market.provider.yf.download", return_value=None) as download, patch("app.market.provider.time.sleep"):
            YahooEodProvider().fetch_many(["^NSEI", "RELIANCE"])
        self.assertEqual(download.call_args.kwargs["tickers"], ["^NSEI", "RELIANCE.NS"])

    def test_daily_history_keeps_unfilled_and_skipped_picks(self):
        picks = pd.DataFrame([
            {"signal_date": "2026-01-02", "symbol": "A", "filled": True, "entry": 100.0},
            {"signal_date": "2026-01-02", "symbol": "B", "filled": False, "entry": float("nan")},
            {"signal_date": "2026-01-02", "symbol": "C", "filled": True, "entry": 50.0},
        ])
        days = _daily_history(picks, [{"signal_date": "2026-01-02", "symbol": "A", "pnl_inr": 10}])
        rows = days[0]["recommendations"]
        self.assertEqual([r["status"] for r in rows], ["executed", "entry_missed", "skipped_capital"])
        self.assertNotIn("entry", rows[1])

    def test_local_mongo_uri_is_replaced_inside_docker(self):
        docker = "mongodb://mongo:27017"
        local = Settings(mongodb_uri="mongodb://localhost:27017", docker_mongodb_uri=docker)
        atlas = Settings(mongodb_uri="mongodb+srv://u:p@cluster.example.net", docker_mongodb_uri=docker)
        self.assertEqual(local.mongodb_uri, docker)
        self.assertEqual(atlas.mongodb_uri, "mongodb+srv://u:p@cluster.example.net")

    def test_unfinished_trade_is_reported_open(self):
        x = bars([[100, 101, 99, 100, 100], [100, 101, 99, 100.5, 100], [100, 102, 99, 101, 100]])
        candidate = {"strategy": "momentum", "entry_low": 99, "entry_high": 101}
        _, exit_price, index, reason, _ = _simulate_trade(x, 0, candidate, 4)
        self.assertEqual((exit_price, index, reason), (101.0, 2, "open"))

    def test_recent_days_include_days_without_picks(self):
        signals = [{"symbol": "A", "signal_date": "2026-01-02", "score": 90, "status": "open", "pnl_pct": 1.0}]
        days = _recent_days(signals, pd.to_datetime(["2026-01-02", "2026-01-05"]), 4, 50)
        self.assertEqual([d["signal_date"] for d in days], ["2026-01-05", "2026-01-02"])
        self.assertEqual(days[0]["picks"], [])
        self.assertEqual(days[1]["picks"][0]["pnl_pct"], 0.5)

    def test_waiting_pick_uses_todays_open(self):
        pick = {"symbol": "A", "status": "awaiting_entry", "strategy": "momentum", "entry_low": 99, "entry_high": 101}
        bar = {"date": pd.Timestamp("2026-01-05"), "open": 100, "high": 101, "low": 99, "close": 100.5}
        bought = _apply_today(pick, bar)
        self.assertEqual((bought["status"], bought["entry"], bought["days_held"]), ("open", 100.0, 1))
        self.assertEqual(_apply_today(pick, {**bar, "low": 97})["status"], "stop_loss")
        self.assertEqual(_apply_today(pick, {**bar, "open": 105})["status"], "entry_missed")
        self.assertEqual(_apply_today(pick, None)["status"], "awaiting_entry")


if __name__ == "__main__":
    unittest.main()
