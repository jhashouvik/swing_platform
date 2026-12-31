import json
import unittest

import pandas as pd

from app.config import Settings
from app.intelligence.review import blocks, market_note, parse_review, review_candidate, risk_flags
from app.intelligence.screen import screen

PICK = {"symbol": "AAA", "entry_high": 100.0, "stop_loss": 98.0, "target": 103.0, "market_regime": "bearish"}
INTEL = {"company": "A", "results_date": None, "news": {"score": 0}, "headlines": [{"title": "A faces probe"}]}


def answer(verdict="reject", confidence="high", evidence=("H1",)):
    return lambda prompt: json.dumps(
        {"verdict": verdict, "confidence": confidence, "evidence": list(evidence), "reason": "probe"})


class ReviewTests(unittest.TestCase):
    def test_rejection_needs_real_evidence_and_confidence(self):
        self.assertTrue(blocks(review_candidate(PICK, INTEL, None, {}, answer())))
        for weak in (answer(evidence=["H9", "made_up"]), answer(confidence="low"), answer(verdict="caution")):
            self.assertFalse(blocks(review_candidate(PICK, INTEL, None, {}, weak)))

    def test_bad_or_missing_answer_keeps_the_pick(self):
        for ask in (lambda p: "I cannot say", answer(verdict="buy")):
            review = review_candidate(PICK, INTEL, None, {}, ask)
            self.assertEqual(review["status"], "unavailable")
            self.assertFalse(blocks(review))

    def test_risk_flags_come_from_the_bars(self):
        n = 120
        close = [100.0] * (n - 1) + [110.0]
        frame = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=n), "open": close, "close": close,
                              "high": [c * 1.04 for c in close], "low": [c * 0.96 for c in close],
                              "volume": [1000] * n})
        flags = risk_flags({**PICK, "entry_high": 111.0, "stop_loss": 108.8, "target": 114.0}, frame)
        for expected in ("weak_market", "thin_liquidity", "high_volatility", "tight_stop", "sharp_move"):
            self.assertIn(expected, flags)

    def test_only_llm_mode_removes_and_order_is_kept(self):
        ranked = [{**PICK, "symbol": s} for s in ("AAA", "BBB", "CCC")]
        reviewer = lambda c, i: review_candidate(
            c, i, None, {}, answer("reject" if c["symbol"] == "AAA" else "pass"))
        run = lambda enforce: screen(ranked, "2026-12-30", 2, inspector=lambda s, d: INTEL,
                                     reviewer=reviewer, enforce_review=enforce)
        shadow, left = run(False)
        self.assertEqual([p["symbol"] for p in shadow], ["AAA", "BBB"])
        self.assertEqual(left, [])
        picked, left = run(True)
        self.assertEqual([p["symbol"] for p in picked], ["BBB", "CCC"])
        self.assertEqual(left[0]["pick"]["stop_loss"], 98.0)

    def test_market_note_is_text_only_and_fails_quietly(self):
        self.assertEqual(market_note({"score": 34}, {}, lambda p: " Weak breadth.\n"), "Weak breadth.")
        for ask in (lambda p: "", lambda p: "x" * 500, lambda p: 1 / 0):
            self.assertIsNone(market_note({"score": 34}, {}, ask))

    def test_mode_setting(self):
        self.assertEqual(Settings(analysis_mode=" LLM ").analysis_mode, "llm")
        self.assertEqual(Settings(analysis_mode="llmm").analysis_mode, "python")
