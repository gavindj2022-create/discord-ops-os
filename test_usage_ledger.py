"""Offline tests for usage gauges and content-loop circuit breaking."""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from brand_engine import is_paused
from usage_ledger import UsageLedger


class TestUsageLedger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        self.ledger = UsageLedger(self.path)
        self.ledger.set_budget("claude", 10.0)
        self.now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplicate_event_is_set_once(self):
        first = self.ledger.record(
            provider="claude", model="sonnet", consumer="brief", cost_usd=1,
            event_id="use_1", created_at=self.now,
        )
        again = self.ledger.record(
            provider="claude", model="sonnet", consumer="brief", cost_usd=1,
            event_id="use_1", created_at=self.now,
        )
        self.assertTrue(first["applied"])
        self.assertFalse(again["applied"])
        self.assertEqual(self.ledger.provider_gauge("claude")["spent_usd"], 1)

    def test_gauge_thresholds_and_red_pauses_content(self):
        amber = self.ledger.record(
            provider="claude", model="sonnet", consumer="brief", cost_usd=7.5,
            created_at=self.now,
        )
        self.assertEqual(amber["gauge"]["status"], "amber")
        red = self.ledger.record(
            provider="claude", model="opus", consumer="drafting", cost_usd=2.5,
            created_at=self.now,
        )
        self.assertEqual(red["gauge"]["status"], "red")
        self.assertTrue(is_paused("content", self.path))

    def test_rollup_has_sparkline_shape_and_top_three_consumers(self):
        for index, cost in enumerate((1, 4, 2, 3)):
            self.ledger.record(
                provider="claude", model="sonnet", consumer=f"c{index}",
                cost_usd=cost, event_id=f"use_{index}", created_at=self.now,
                enforce=False,
            )
        rollup = self.ledger.rollup(7)
        self.assertEqual(len(rollup["days"]), 7)
        self.assertEqual(len(rollup["top_consumers"]), 3)
        self.assertEqual(rollup["top_consumers"][0]["consumer"], "c1")


if __name__ == "__main__":
    unittest.main()
