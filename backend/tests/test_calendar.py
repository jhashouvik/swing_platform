import unittest
from datetime import date, datetime

from app.market.calendar import holiday_notice, IST, buy_day_range, check_buy_day, previous_trading_day, is_market_refresh_window, is_tracker_hours, is_news_hours
from app.simulation import SimulationRequest, _published_picks, _waiting_report

WED_EVENING = datetime(2026, 12, 30, 16, 30, tzinfo=IST)


def saved_set(signal_date, created_utc):
    return {"signal_date": signal_date, "created_at": datetime.fromisoformat(created_utc), "recommendations": [
        {"symbol": "A", "close": 100, "entry_low": 99, "entry_high": 101, "target": 103, "stop_loss": 98}]}


class CalendarTests(unittest.TestCase):
    def test_market_refresh_windows_cover_open_and_close_buffers_only(self):
        cases = [
            (datetime(2026, 12, 30, 8, 59, tzinfo=IST), False),
            (datetime(2026, 12, 30, 9, 0, tzinfo=IST), True),
            (datetime(2026, 12, 30, 9, 30, tzinfo=IST), True),
            (datetime(2026, 12, 30, 9, 31, tzinfo=IST), False),
            (datetime(2026, 12, 30, 15, 14, tzinfo=IST), False),
            (datetime(2026, 12, 30, 15, 15, tzinfo=IST), True),
            (datetime(2026, 12, 30, 15, 45, tzinfo=IST), True),
            (datetime(2026, 12, 30, 15, 46, tzinfo=IST), False),
        ]
        for moment, expected in cases:
            with self.subTest(moment=moment):
                self.assertEqual(is_market_refresh_window(moment), expected)

    def test_market_refresh_windows_skip_weekends_and_holidays(self):
        self.assertFalse(is_market_refresh_window(datetime(2027, 1, 2, 9, 15, tzinfo=IST)))
        self.assertFalse(is_market_refresh_window(datetime(2027, 1, 26, 9, 15, tzinfo=IST)))

    def test_tracker_runs_all_through_the_session(self):
        for hour, minute, expected in ((8, 59, False), (9, 0, True), (11, 30, True), (15, 45, True), (15, 46, False)):
            self.assertEqual(is_tracker_hours(datetime(2026, 12, 31, hour, minute, tzinfo=IST)), expected)
        self.assertFalse(is_tracker_hours(datetime(2027, 1, 2, 11, 0, tzinfo=IST)))

    def test_closing_minute_counts_and_news_runs_8_to_4(self):
        self.assertTrue(is_tracker_hours(datetime(2026, 12, 31, 15, 45, 2, tzinfo=IST)))
        for hour, minute, expected in ((7, 59, False), (8, 0, True), (16, 0, True), (16, 1, False)):
            self.assertEqual(is_news_hours(datetime(2026, 12, 31, hour, minute, 1, tzinfo=IST)), expected)

    def test_holiday_line_shows_only_around_a_holiday(self):
        self.assertIsNone(holiday_notice(date(2026, 12, 31)))  # 1 January is a trading day
        self.assertEqual(holiday_notice(date(2027, 1, 25)), "Market closed tomorrow, 26 Jan: Republic Day.")
        self.assertEqual(holiday_notice(date(2027, 3, 19)), "Market closed on Monday, 22 Mar: Holi.")
        self.assertEqual(holiday_notice(date(2027, 3, 22)), "Market closed today, 22 Mar: Holi.")
        self.assertIsNone(holiday_notice(date(2027, 1, 22)))

    def test_today_is_allowed_only_before_the_open(self):
        self.assertEqual(buy_day_range(datetime(2026, 12, 30, 8, 30, tzinfo=IST))[0], date(2026, 12, 30))
        self.assertEqual(buy_day_range(WED_EVENING)[0], date(2026, 12, 31))

    def test_passed_weekend_holiday_and_far_dates_are_refused(self):
        check_buy_day("2027-01-15", WED_EVENING)
        for value in ("2026-12-30", "2027-01-02", "2027-01-26", "2027-06-01"):
            with self.assertRaises(ValueError, msg=value):
                check_buy_day(value, WED_EVENING)

    def test_picks_come_from_the_trading_day_before(self):
        self.assertEqual(previous_trading_day(date(2027, 1, 27)), date(2027, 1, 25))

    def test_future_start_waits_until_the_close_before_it(self):
        request = SimulationRequest(amount=50000, stocks=1, days=15, start_date="2027-01-15")
        older = _published_picks([saved_set("2026-12-30", "2026-12-30T10:45:00")])
        report = _waiting_report(request, older, WED_EVENING)
        self.assertEqual((report["status"], report["signal_date"], report["next_orders"]),
                         ("waiting_for_picks", "2027-01-14", []))
        ready = _published_picks([saved_set("2027-01-14", "2027-01-14T10:45:00")])
        report = _waiting_report(request, ready, WED_EVENING)
        self.assertEqual((report["status"], report["next_orders"][0]["symbol"]), ("orders_ready", "A"))

    def test_a_set_saved_after_the_open_is_not_used_going_forward(self):
        late = [saved_set("2026-12-29", "2026-12-30T05:00:00")]  # 10:30 in India
        self.assertEqual(_published_picks(late, in_time_only=True), {})
        self.assertIn("2026-12-29", _published_picks(late))


if __name__ == "__main__":
    unittest.main()
