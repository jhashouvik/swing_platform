import unittest
from datetime import date, datetime, timezone

import pandas as pd

from app.intelligence.global_markets import assess
from app.intelligence.news import keyword_score, parse_feed, parse_llm_score
from app.intelligence.screen import next_results, screen


def bars(previous, last):
    return pd.DataFrame({"date": pd.to_datetime(["2027-01-04", "2027-01-05"]), "close": [previous, last]})


def intel(score=0, method="llm", results=None):
    return {"results_date": results, "news": {"score": score, "method": method, "reason": ""}, "headlines": []}


class IntelligenceTests(unittest.TestCase):
    def test_rising_crude_and_falling_us_market_is_weak(self):
        result = assess({"^GSPC": bars(100, 98), "BZ=F": bars(100, 103)})
        self.assertEqual((result["mood"], result["points"]), ("weak", -2))

    def test_old_and_unsafe_headlines_are_dropped(self):
        item = "<item><title>{}</title><link>{}</link><pubDate>{}</pubDate></item>"
        feed = "<rss><channel>" + "".join([
            item.format("new", "https://a.example/1", "Mon, 04 Jan 2027 10:00:00 GMT"),
            item.format("old", "https://a.example/2", "Mon, 04 Jan 2026 10:00:00 GMT"),
            item.format("bad link", "javascript:alert(1)", "Mon, 04 Jan 2027 10:00:00 GMT"),
        ]) + "</channel></rss>"
        titles = [h["title"] for h in parse_feed(feed, now=datetime(2027, 1, 5, tzinfo=timezone.utc))]
        self.assertEqual(titles, ["new"])

    def test_model_score_is_clamped(self):
        self.assertEqual(parse_llm_score('ok {"score": -9, "reason": "x"}')[0], -2)

    def test_keywords_match_whole_words(self):
        self.assertEqual(keyword_score([{"title": "Bank opens branch"}]), 0)
        self.assertEqual(keyword_score([{"title": "SEBI probe into firm"}]), -1)

    def test_only_results_inside_the_holding_window_count(self):
        self.assertEqual(next_results([date(2027, 1, 8)], "2027-01-04"), "2027-01-08")
        self.assertIsNone(next_results([date(2027, 2, 8)], "2027-01-04"))

    def test_rejected_stock_is_replaced_by_the_next_one(self):
        facts = {"A": intel(score=-1), "B": intel(results="2027-01-06"), "C": intel(score=-1, method="keywords"),
                 "D": intel()}
        ranked = [{"symbol": s} for s in "ABCD"]
        selected, left_out = screen(ranked, "2027-01-04", 2, inspector=lambda s, d: facts[s])
        self.assertEqual([x["symbol"] for x in selected], ["C", "D"])
        self.assertEqual([x["symbol"] for x in left_out], ["A", "B"])


if __name__ == "__main__":
    unittest.main()
