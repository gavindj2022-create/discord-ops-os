"""Offline tests for the only-two-lanes notification policy."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from notify_gate import may_ping, record_ping, route_notification, sanitize_content


class TestNotifyGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        zone = ZoneInfo("America/Chicago")
        self.noon = datetime(2026, 7, 16, 12, 0, tzinfo=zone)
        self.quiet = datetime(2026, 7, 16, 23, 30, tzinfo=zone)

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_olivia_and_alerts_can_ping(self):
        self.assertTrue(may_ping("nudge", channel="olivia", now=self.noon, state_dir=self.path))
        self.assertFalse(may_ping("nudge", channel="jobs", now=self.noon, state_dir=self.path))
        self.assertFalse(may_ping("info", channel="alerts", now=self.noon, state_dir=self.path))
        self.assertTrue(
            may_ping("system_down", "critical", "alerts", self.quiet, state_dir=self.path)
        )

    def test_quiet_hours_block_normal_pings(self):
        decision = route_notification("nudge", channel="olivia", now=self.quiet, state_dir=self.path)
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "quiet_hours")

    def test_three_ping_cap_but_brief_and_recap_are_exempt(self):
        for index in range(3):
            result = record_ping(
                "nudge", channel="olivia", now=self.noon,
                event_id=f"nudge_{index}", state_dir=self.path,
            )
            self.assertTrue(result["allowed"])
        self.assertFalse(
            may_ping("nudge", channel="olivia", now=self.noon, state_dir=self.path)
        )
        self.assertTrue(
            may_ping("brand_brief", channel="olivia", now=self.noon, state_dir=self.path)
        )
        self.assertTrue(
            may_ping("brand_recap", channel="olivia", now=self.noon, state_dir=self.path)
        )

    def test_duplicate_event_does_not_consume_twice(self):
        self.assertTrue(record_ping(
            "nudge", channel="olivia", now=self.noon, event_id="same", state_dir=self.path
        )["allowed"])
        second = record_ping(
            "nudge", channel="olivia", now=self.noon, event_id="same", state_dir=self.path
        )
        self.assertFalse(second["allowed"])
        self.assertEqual(second["reason"], "duplicate_event")

    def test_mentions_are_neutralized_for_silent_posts(self):
        clean = sanitize_content("@here <@123> <@&456>")
        self.assertNotIn("@here", clean)
        self.assertNotIn("<@123>", clean)
        self.assertNotIn("<@&456>", clean)


if __name__ == "__main__":
    unittest.main()
