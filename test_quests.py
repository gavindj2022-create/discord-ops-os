"""Offline tests for daily quests and idempotent player XP."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from quests import QuestLog


class TestQuestLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = QuestLog(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_day_creation_is_idempotent(self):
        first = self.log.create_day(
            date.today(), main={"title": "Book one sales call", "xp": 60},
            sides=["Ship a Bella short"],
        )
        again = self.log.create_day(
            date.today(), main="This replacement must not happen", sides=[]
        )
        self.assertEqual(first["quests"][0]["id"], again["quests"][0]["id"])
        self.assertEqual(len(again["quests"]), 2)

    def test_completion_awards_xp_and_kpi_once(self):
        day = self.log.create_day(date.today(), main={"title": "Sell", "xp": 60})
        quest_id = day["quests"][0]["id"]
        first = self.log.complete(quest_id, {"leads": 2})
        again = self.log.complete(quest_id, {"leads": 2})
        self.assertTrue(first["applied"])
        self.assertFalse(again["applied"])
        self.assertEqual(again["game"]["player_xp"], 60)
        self.assertEqual(again["game"]["kpis"]["leads"], 2)

    def test_skip_never_awards_xp(self):
        day = self.log.create_day(date.today(), main="Main", sides=["Side"])
        quest_id = day["quests"][1]["id"]
        self.assertEqual(self.log.skip(quest_id)["status"], "skipped")
        self.assertEqual(self.log.game.load()["player_xp"], 0)

    def test_olivia_level_is_derived_from_trust_and_wins(self):
        level = self.log.sync_olivia_level(
            {"skills": {"ig": {"level": "AUTONOMOUS"}, "yt": {"level": "PROPOSE"}}},
            wins_contributed=2,
        )
        self.assertEqual(level, 2)
        self.assertEqual(self.log.game.load()["olivia_level"], 2)


if __name__ == "__main__":
    unittest.main()
