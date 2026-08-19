"""Offline tests for content gates, PAUSE, and durable /notes intake."""

import tempfile
import unittest
from pathlib import Path

from brand_engine import (
    AUTO_POST,
    FULL_ENGINE,
    BrandEngine,
    BrandEngineError,
    BrandPaused,
    ContentModeLocked,
)


class TestBrandEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = BrandEngine(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def _content(self):
        return self.engine.create_content_item(
            "Bella answers a missed call",
            platform="instagram",
            pillar="watch_me_build",
            offer="bella_receptionist",
        )

    def _make_autonomous(self, skill):
        for rung in range(2):
            for index in range(10):
                self.engine.trust.record_verdict(
                    skill, f"r{rung}_item_{index}", "approve"
                )
            self.engine.trust.promote(skill)

    def test_auto_post_locked_until_platform_is_autonomous(self):
        item = self._content()
        with self.assertRaises(ContentModeLocked):
            self.engine.set_content_mode(item["id"], AUTO_POST)
        self._make_autonomous(item["skill"])
        selected = self.engine.set_content_mode(item["id"], AUTO_POST)
        self.assertEqual(selected["mode"], AUTO_POST)

    def test_pause_freezes_enqueue_and_resume_restores_it(self):
        item = self._content()
        self.engine.set_content_mode(item["id"], FULL_ENGINE)
        self.engine.pause("Founder test")
        with self.assertRaises(BrandPaused):
            self.engine.enqueue_content(item["id"])
        self.engine.resume()
        self.assertEqual(self.engine.enqueue_content(item["id"])["status"], "queued")

    def test_content_pause_does_not_block_note_claim(self):
        note = self.engine.capture_note("Build a missed-call calculator")
        self.engine.set_note_plan(
            note["id"],
            objective="Ship calculator",
            steps=["Define formula", "Build", "Verify"],
            next_action="Define inputs",
        )
        self.engine.pause("Budget red", scope="content")
        self.assertEqual(self.engine.set_note_status(note["id"], "working")["status"], "working")

    def test_notes_are_exact_plannable_memory_ready_and_nudge_once(self):
        text = "Follow up with the pool owner about Bella."
        note = self.engine.capture_note(text, source="discord", channel_id="123")
        self.assertEqual(note["text"], text)
        planned = self.engine.set_note_plan(
            note["id"],
            objective="Book Bella follow-up",
            steps=["Review context", "Draft follow-up"],
            next_action="Review the last conversation",
            memory_path="Business/Limitless/BrandOS/notes/note.md",
            next_nudge_at="2026-07-17T15:00:00-05:00",
        )
        self.assertTrue(planned["memory"]["ready"])
        nudged = self.engine.record_note_nudge(note["id"])
        self.assertEqual(nudged["notifications"]["count"], 1)
        with self.assertRaises(BrandEngineError):
            self.engine.record_note_nudge(note["id"])


if __name__ == "__main__":
    unittest.main()
