"""Offline tests for set-once XP and manual Trust Ladder promotion."""

import tempfile
import unittest
from pathlib import Path

from trust_ladder import (
    PromotionLocked,
    TrustLadder,
    TrustLadderError,
    VerdictAlreadySet,
)


class TestTrustLadder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ladder = TrustLadder(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_once_verdict_is_idempotent(self):
        first = self.ladder.record_verdict("content_ig", "draft_1", "approve")
        again = self.ladder.record_verdict("content_ig", "draft_1", "approve")
        self.assertTrue(first["applied"])
        self.assertFalse(again["applied"])
        self.assertEqual(self.ladder.get("content_ig")["xp"], 10)
        with self.assertRaises(VerdictAlreadySet):
            self.ladder.record_verdict(
                "content_ig", "draft_1", "reject", reason="Wrong angle"
            )

    def test_feedback_requirements_and_preference_capture(self):
        with self.assertRaises(TrustLadderError):
            self.ladder.record_verdict("content_ig", "draft_1", "tweak")
        result = self.ladder.record_verdict(
            "content_ig", "draft_1", "tweak", preference="Lead with the number"
        )
        self.assertEqual(result["meter"]["xp"], 5)
        self.assertEqual(result["meter"]["preferences"][0]["text"], "Lead with the number")
        diary = self.ladder.preferences.load()["items"]
        self.assertEqual(diary["content_ig:draft_1"]["text"], "Lead with the number")

    def test_meter_never_auto_promotes(self):
        for index in range(10):
            self.ladder.record_verdict("content_ig", f"draft_{index}", "approve")
        meter = self.ladder.get("content_ig")
        self.assertEqual(meter["level"], "OBSERVE")
        self.assertTrue(meter["eligible_for_promotion"])
        self.assertEqual(self.ladder.promote("content_ig")["level"], "PROPOSE")
        with self.assertRaises(PromotionLocked):
            self.ladder.promote("content_ig")

    def test_autonomous_requires_two_explicit_promotions_and_can_demote(self):
        for rung in range(2):
            for index in range(10):
                self.ladder.record_verdict(
                    "content_yt", f"r{rung}_draft_{index}", "approve"
                )
            self.ladder.promote("content_yt")
        self.assertTrue(self.ladder.is_autonomous("content_yt"))
        self.assertEqual(self.ladder.demote("content_yt")["level"], "PROPOSE")


if __name__ == "__main__":
    unittest.main()
