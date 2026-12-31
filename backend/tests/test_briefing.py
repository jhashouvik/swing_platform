import unittest

from app.intelligence import daily_briefing as brief

NEWS = [{"category": "Geopolitics", "title": "Tanker attacked near Hormuz - Some Paper", "published": "2026-12-31"}]
MARKET = {"mood": "weak", "factors": [{"name": "Brent crude", "change_pct": 2.4, "effect": -1},
                                      {"name": "S&P 500", "change_pct": -0.2, "effect": 0}]}


class BriefingTests(unittest.TestCase):
    def test_plain_briefing_explains_the_numbers(self):
        key = brief.settings.openrouter_api_key
        brief.settings.openrouter_api_key = ""
        try:
            sections, method = brief.write_briefing(NEWS, MARKET, {"regime": "bearish"})
        finally:
            brief.settings.openrouter_api_key = key
        text = {part["title"]: part["text"] for part in sections}
        self.assertEqual(method, "headline_fallback")
        self.assertIn("weak", text["Bottom line"])
        self.assertIn("S&P 500 down 0.2%", text["Global markets"])
        self.assertIn("Costlier oil", text["What it means for India"])
        self.assertEqual(text["Geopolitics"], "Tanker attacked near Hormuz")


if __name__ == "__main__":
    unittest.main()
