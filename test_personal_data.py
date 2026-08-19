import importlib
import json
import pathlib
import sys
import tempfile
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class PersonalDataParsingTests(unittest.TestCase):
    def setUp(self):
        self.personal_data = importlib.import_module("personal_data")

    def test_parse_chat_dump_groups_health_trade_money_and_note(self):
        parsed = self.personal_data.parse_personal_data(
            "slept 6.5h, workout 45m, mood 7, weight 193, "
            "bought NVDA, revenue 500, note felt sharp"
        )

        self.assertEqual(
            {
                "sleep_hours": 6.5,
                "workout_minutes": 45,
                "mood": 7,
                "weight": 193,
            },
            parsed["health"],
        )
        self.assertEqual(
            [{"action": "bought", "symbol": "NVDA"}],
            parsed["trade"],
        )
        self.assertEqual({"revenue": 500}, parsed["money"])
        self.assertEqual(["felt sharp"], parsed["note"])

    def test_parse_chat_dump_accepts_common_variations(self):
        parsed = self.personal_data.parse_personal_data(
            "sleep 7 hours; lift 30 min; mood: 8; sold tsla; expense $42; note: lunch was clean"
        )

        self.assertEqual(7, parsed["health"]["sleep_hours"])
        self.assertEqual(30, parsed["health"]["workout_minutes"])
        self.assertEqual(8, parsed["health"]["mood"])
        self.assertEqual([{"action": "sold", "symbol": "TSLA"}], parsed["trade"])
        self.assertEqual(42, parsed["money"]["expense"])
        self.assertEqual(["lunch was clean"], parsed["note"])


class PersonalChartStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base_dir = pathlib.Path(self.tmp.name)
        self.personal_data = importlib.import_module("personal_data")
        self.chart_state = importlib.import_module("chart_state")

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_personal_data_appends_jsonl_state_under_base_dir(self):
        parsed = self.personal_data.parse_personal_data(
            "slept 6.5h, workout 45m, mood 7, weight 193, bought NVDA, revenue 500, note felt sharp"
        )

        written = self.personal_data.record_personal_data(
            parsed,
            base_dir=self.base_dir,
            timestamp="2026-06-12T08:00:00",
        )

        self.assertEqual(
            {
                "health": self.base_dir / "personal_state" / "health.jsonl",
                "trade": self.base_dir / "personal_state" / "trade.jsonl",
                "money": self.base_dir / "personal_state" / "money.jsonl",
                "note": self.base_dir / "personal_state" / "note.jsonl",
            },
            written,
        )
        health_record = json.loads(written["health"].read_text(encoding="utf-8").strip())
        self.assertEqual("2026-06-12T08:00:00", health_record["timestamp"])
        self.assertEqual(6.5, health_record["sleep_hours"])
        self.assertEqual(7, health_record["mood"])

        trade_record = json.loads(written["trade"].read_text(encoding="utf-8").strip())
        self.assertEqual("NVDA", trade_record["symbol"])
        self.assertEqual("bought", trade_record["action"])

    def test_recent_summaries_render_discord_safe_charts(self):
        entries = [
            ("slept 6h, mood 5, workout 20m, bought NVDA, revenue 100", "2026-06-10T08:00:00"),
            ("slept 7h, mood 7, workout 40m, sold TSLA, revenue 250", "2026-06-11T08:00:00"),
            ("slept 8h, mood 9, workout 60m, bought AMD, revenue 500", "2026-06-12T08:00:00"),
        ]
        for text, timestamp in entries:
            parsed = self.personal_data.parse_personal_data(text)
            self.personal_data.record_personal_data(parsed, self.base_dir, timestamp=timestamp)

        health = self.chart_state.summarize_recent_health(self.base_dir, limit=3)
        market = self.chart_state.summarize_recent_market(self.base_dir, limit=3)
        money = self.chart_state.summarize_recent_money(self.base_dir, limit=3)

        self.assertIn("Sleep 6->8h", health)
        self.assertIn("Mood 5->9", health)
        self.assertIn("Workout 20->60m", health)
        self.assertIn("NVDA", market)
        self.assertIn("TSLA", market)
        self.assertIn("AMD", market)
        self.assertIn("Revenue $100->$500", money)
        for summary in (health, market, money):
            self.assertLessEqual(len(summary), 200)
            self.assertNotIn("\n", summary)


if __name__ == "__main__":
    unittest.main()
