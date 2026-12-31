import unittest
from datetime import datetime

import pandas as pd

from app import scan_manager
from app.market.calendar import IST
from app.simulation import SimulationRequest, _live_report, _next_orders, order_charges, shares_for, simulate

DAYS = ["2026-01-01", "2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"]


def bars(rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=DAYS[1:1 + len(rows)])


def pick(symbol, hold=4):
    return {"symbol": symbol, "entry_low": 99, "entry_high": 101, "target": 103, "stop": 98, "hold_days": hold}


def request(**kwargs):
    values = {"amount": 50000, "stocks": 2, "days": 3, "slippage_pct": 0}
    return SimulationRequest(**{**values, **kwargs})


class SimulationTests(unittest.TestCase):
    def test_live_view_buys_at_todays_open_without_selling_on_time(self):
        history = pd.bdate_range(end="2026-12-31", periods=10)

        class Prices:
            def fetch_many(self, symbols, **kwargs):
                return {s: pd.DataFrame({"date": history, "open": 100.0, "high": 101.0, "low": 99.0,
                                         "close": 100.5, "volume": 1}) for s in symbols}

        saved = {"request": request(stocks=1, days=5, start_date="2026-12-31").model_dump()}
        documents = [{"signal_date": "2026-12-30", "created_at": datetime(2026, 12, 30, 11, 0), "recommendations": [
            {"symbol": "A", "close": 100, "entry_low": 99, "entry_high": 101, "target": 103, "stop_loss": 98,
             "max_holding_days": 1}]}]
        answer = _live_report(saved, documents, datetime(2026, 12, 31, 11, 0, tzinfo=IST), Prices())
        report = answer["report"]
        self.assertEqual([h["symbol"] for h in report["holdings"]], ["A"])
        self.assertEqual([e["action"] for e in report["events"]], ["buy"])
        closed = _live_report(saved, documents, datetime(2026, 12, 31, 15, 40, tzinfo=IST), Prices())["report"]
        self.assertEqual([e["action"] for e in closed["events"]], ["buy", "sell"])

    def test_charges_include_brokerage_taxes_and_dp(self):
        self.assertAlmostEqual(order_charges(20000, "buy", 20), 20 + 20 + 0.61 + 0.02 + 3.71 + 3, delta=0.05)
        self.assertGreater(order_charges(20000, "sell", 20), order_charges(20000, "buy", 20))

    def test_whole_shares_leave_room_for_charges(self):
        quantity = shares_for(10000, 100, 20)
        self.assertEqual(quantity, 99)
        self.assertEqual(shares_for(50, 100, 20), 0)

    def test_split_must_match_the_number_of_stocks(self):
        self.assertEqual(request(split="3:2").weights(), [0.6, 0.4])
        with self.assertRaises(ValueError):
            request(split="50:30:20")
        with self.assertRaises(ValueError):
            request(split="a:b")

    def test_target_then_reinvest_next_session_and_hold_at_end(self):
        picks = {DAYS[0]: [pick("A"), pick("B")], DAYS[1]: [pick("C")]}
        data = {
            "A": bars([(100, 104, 99, 103), (103, 104, 102, 103), (103, 104, 102, 103)]),  # target on day 1
            "B": bars([(100, 101, 99, 100), (100, 101, 97, 97), (97, 98, 96, 97)]),  # stop on day 2
            "C": bars([(100, 101, 99, 100), (100, 102, 99, 101), (101, 102, 100, 102)]),  # still held
        }
        report = simulate(request(), DAYS, picks, data, start_index=1)
        actions = [(e["date"], e["action"], e["symbol"]) for e in report["events"]]
        self.assertEqual(actions, [
            (DAYS[1], "buy", "A"), (DAYS[1], "buy", "B"), (DAYS[1], "sell", "A"),
            (DAYS[2], "buy", "C"), (DAYS[2], "sell", "B"),
        ])
        self.assertEqual([h["symbol"] for h in report["holdings"]], ["C"])
        summary = report["summary"]
        self.assertEqual((summary["sold"], summary["wins"]), (2, 1))
        # Money is conserved: everything gained or lost is in the trades and the open holding.
        trades = sum(e["pnl"] for e in report["events"] if e["action"] == "sell")
        self.assertAlmostEqual(summary["profit"], trades + report["holdings"][0]["pnl_if_sold"], delta=0.05)

    def test_sold_at_close_when_the_holding_period_ends(self):
        picks = {DAYS[0]: [pick("A", hold=2)]}
        data = {"A": bars([(100, 101, 99, 100), (100, 102, 99, 101), (101, 102, 100, 101)])}
        report = simulate(request(stocks=1), DAYS, picks, data, start_index=1)
        self.assertEqual(report["events"][-1]["reason"], "time_exit")
        self.assertEqual(report["events"][-1]["date"], DAYS[2])

    def test_open_outside_the_entry_range_is_not_bought(self):
        picks = {DAYS[0]: [pick("A")]}
        data = {"A": bars([(105, 106, 104, 105)])}
        report = simulate(request(stocks=1, days=1), DAYS, picks, data, start_index=1)
        self.assertEqual(report["events"][0]["action"], "skip")
        self.assertEqual(report["summary"]["final_value"], 50000)

    def test_orders_beyond_the_free_slots_are_backups(self):
        orders = _next_orders([pick("A"), pick("B"), pick("C")], [{"symbol": "A"}], stocks=2)
        self.assertEqual([(o["symbol"], o["backup"]) for o in orders], [("B", False), ("C", True)])

    def test_cancel_only_affects_the_running_task_of_that_name(self):
        self.assertFalse(scan_manager.request_cancel("simulation"))


if __name__ == "__main__":
    unittest.main()
