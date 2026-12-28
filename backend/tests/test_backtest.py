import unittest

import pandas as pd

from app.backtest import _resolve_exit, _simulate_portfolio, _top_daily_trades


class BacktestExitTests(unittest.TestCase):
    def test_gap_through_stop_fills_at_session_open(self):
        bar = {"open": 95, "low": 92, "high": 99}
        self.assertEqual(_resolve_exit(bar, stop=98, target=103), (95.0, "stop_loss"))

    def test_intraday_stop_wins_if_both_levels_are_touched(self):
        bar = {"open": 100, "low": 97, "high": 104}
        self.assertEqual(_resolve_exit(bar, stop=98, target=103), (98, "stop_loss"))

    def test_gap_above_target_fills_at_target(self):
        bar = {"open": 105, "low": 104, "high": 107}
        self.assertEqual(_resolve_exit(bar, stop=98, target=103), (103, "target"))

    def test_daily_trade_selection_matches_live_recommendation_limit(self):
        frame = pd.DataFrame([
            {"signal_date": "2026-01-02", "score": score}
            for score in range(7)
        ] + [
            {"signal_date": "2026-01-03", "score": 1}
        ])

        selected = _top_daily_trades(frame, limit=4)

        self.assertEqual(selected.groupby("signal_date").size().to_dict(), {
            "2026-01-02": 4,
            "2026-01-03": 1,
        })
        self.assertEqual(
            selected.loc[selected.signal_date == "2026-01-02", "score"].tolist(),
            [6, 5, 4, 3],
        )

    def test_portfolio_costs_reduce_returns_and_net_size_respects_risk_budget(self):
        picks = [{
            "symbol": "TEST", "entry_date": "2026-01-02", "exit_date": "2026-01-05",
            "entry": 100, "exit": 103, "score": 90, "signal_date": "2026-01-01",
            "exit_reason": "target",
        }]

        executed, rejected, final_equity = _simulate_portfolio(
            picks, capital_inr=100000, max_positions=4, round_trip_cost_bps=50
        )

        self.assertEqual(rejected, 0)
        self.assertEqual(executed[0]["quantity"], 200)
        self.assertEqual(executed[0]["gross_pnl_pct"], 3.0)
        self.assertEqual(executed[0]["pnl_pct"], 2.5)
        self.assertEqual(executed[0]["pnl_inr"], 500)
        self.assertEqual(final_equity, 100500)

    def test_portfolio_rejects_entries_over_concurrent_position_limit(self):
        picks = [{
            "symbol": symbol, "entry_date": "2026-01-02", "exit_date": "2026-01-05",
            "entry": 100, "exit": 103, "score": score, "signal_date": "2026-01-01",
            "exit_reason": "target",
        } for symbol, score in (("A", 90), ("B", 80), ("C", 70))]

        executed, rejected, _ = _simulate_portfolio(
            picks, capital_inr=100000, max_positions=2, round_trip_cost_bps=50
        )

        self.assertEqual([trade["symbol"] for trade in executed], ["A", "B"])
        self.assertEqual(rejected, 1)


if __name__ == "__main__":
    unittest.main()
