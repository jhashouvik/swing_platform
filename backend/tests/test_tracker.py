import unittest
from datetime import datetime, timezone

import pandas as pd

from app.tracker import IST, evaluate_pick, signal_cutoff, summarise, use_published_picks

PICK = {"symbol": "X", "close": 433, "entry_low": 430, "entry_high": 436, "target": 449, "stop_loss": 427}
EVENING = datetime(2027, 1, 20, 18, 0, tzinfo=IST)


def bars(*rows):
    frame = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close"])
    frame["date"] = pd.to_datetime(frame["date"])
    return frame


SIGNAL = ("2027-01-04", 430, 434, 429, 433)


class TrackerTests(unittest.TestCase):
    def run_pick(self, *rows, now=EVENING):
        return evaluate_pick(PICK, "2027-01-04", bars(SIGNAL, *rows), now)

    def test_waits_until_the_next_session(self):
        self.assertEqual(self.run_pick()["status"], "waiting")

    def test_missing_latest_candle_shows_the_signal_close(self):
        older = bars(("2027-01-01", 420, 424, 418, 421))
        result = evaluate_pick(PICK, "2027-01-04", older, EVENING)
        self.assertEqual((result["status"], result["last_price"], result["price_date"]), ("waiting", 433, "2027-01-04"))

    def test_target_and_stop(self):
        self.assertEqual(self.run_pick(("2027-01-05", 433, 450, 431, 448))["status"], "target")
        self.assertEqual(self.run_pick(("2027-01-05", 433, 450, 426, 448))["status"], "stop_loss")

    def test_open_outside_zone_is_not_bought(self):
        self.assertEqual(self.run_pick(("2027-01-05", 440, 450, 438, 448))["status"], "entry_missed")

    def test_stop_hit_during_market_hours_is_shown_but_not_final(self):
        noon = datetime(2027, 1, 5, 12, 0, tzinfo=IST)
        result = self.run_pick(("2027-01-05", 433, 434, 426, 428), now=noon)
        self.assertEqual((result["status"], result["final"]), ("stop_loss", False))

    def test_time_limit_applies_only_after_the_last_session_closes(self):
        rows = [(f"2027-01-0{d}", 433, 440, 430, 435) for d in (5, 6, 7, 8)]
        during = self.run_pick(*rows, now=datetime(2027, 1, 8, 11, 0, tzinfo=IST))
        self.assertEqual((during["status"], during["days_held"]), ("open", 4))
        self.assertEqual(self.run_pick(*rows)["status"], "time_exit")

    def test_split_is_flagged_instead_of_reported_as_a_loss(self):
        frame = bars(("2027-01-04", 215, 217, 214, 216), ("2027-01-05", 216, 218, 214, 217))
        self.assertEqual(evaluate_pick(PICK, "2027-01-04", frame, EVENING)["status"], "price_adjusted")

    def test_old_records_get_a_signal_date_from_their_creation_time(self):
        monday_morning = {"as_of_date": "2027-01-04", "created_at": datetime(2027, 1, 4, 4, 0)}
        evening = {"as_of_date": "2027-01-04", "created_at": datetime(2027, 1, 4, 11, 0, tzinfo=timezone.utc)}
        self.assertEqual(signal_cutoff(monday_morning), "2027-01-01")
        self.assertEqual(signal_cutoff(evening), "2027-01-04")

    def test_summary_counts_closed_trades_only(self):
        items = [{"status": "target", "pnl_pct": 3.0}, {"status": "stop_loss", "pnl_pct": -2.0},
                 {"status": "open", "pnl_pct": 1.0}]
        summary = summarise(items)
        self.assertEqual((summary["open"], summary["closed"], summary["win_rate_pct"]), (1, 2, 50))

    def test_backtest_lists_published_picks_where_they_exist(self):
        report = {"recent_days": [
            {"signal_date": "2027-01-05", "picks": [{"symbol": "NEVER_SHOWN"}]},
            {"signal_date": "2027-01-04", "picks": [{"symbol": "SIM"}]},
        ]}
        items = [{"symbol": "X", "signal_date": "2027-01-05", "status": "waiting", "stop_loss": 427}]
        days = use_published_picks(report, items)["recent_days"]
        self.assertEqual([(d["source"], d["picks"][0]["symbol"]) for d in days], [("published", "X"), ("simulated", "SIM")])
        self.assertEqual((days[0]["picks"][0]["status"], days[0]["picks"][0]["stop"]), ("awaiting_entry", 427))


if __name__ == "__main__":
    unittest.main()
