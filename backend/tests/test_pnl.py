import unittest

from app import db, pnl


def report(start, end, *sales, **extra):
    events = [{"action": "buy", "date": start, "symbol": "A"}]
    events += [{"action": "sell", "date": d, "symbol": s, "pnl": v} for d, s, v in sales]
    return {"mode": "forward", "period_start": start, "period_end": end, "events": events, **extra}


class PnlTests(unittest.TestCase):
    def setUp(self):
        db._db["pnl_trades"].delete_many({})

    def booked(self, owner="u"):
        return [(t["date"], t["symbol"], t["pnl"]) for t in db.pnl_trades(owner)]

    def test_only_sales_are_kept_and_repeating_a_run_does_not_double_count(self):
        run = report("2026-12-30", "2027-01-01", ("2026-12-31", "A", 100.0))
        pnl.record("u", run)
        pnl.record("u", run)
        self.assertEqual(self.booked(), [("2026-12-31", "A", 100.0)])
        self.assertEqual(self.booked("someone-else"), [])

    def test_newer_run_replaces_only_the_days_it_covers(self):
        pnl.record("u", report("2026-12-30", "2027-01-05", ("2026-12-31", "A", 100.0), ("2027-01-04", "B", -50.0)))
        pnl.record("u", report("2027-01-04", "2027-01-05", ("2027-01-05", "C", 20.0)))
        self.assertEqual(self.booked(), [("2026-12-31", "A", 100.0), ("2027-01-05", "C", 20.0)])

    def test_replays_live_views_and_unstarted_runs_are_ignored(self):
        sale = ("2026-12-31", "A", 100.0)
        pnl.record("u", report("2026-12-30", "2026-12-31", sale, mode="replay"))
        pnl.record("u", report("2026-12-30", "2026-12-31", sale, live=True))
        pnl.record("u", report(None, None, sale))
        self.assertEqual(self.booked(), [])
