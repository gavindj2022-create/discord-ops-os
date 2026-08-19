import importlib
import json
import pathlib
import sys
import tempfile
import unittest
from datetime import datetime


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class FounderActionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = pathlib.Path(self.tmp.name)
        (self.vault / "Private").mkdir()
        (self.vault / "Reminders.md").write_text("# Reminders\n", encoding="utf-8")
        self.actions = importlib.import_module("founder_actions")
        self.actions.VAULT = self.vault
        self.actions.REMINDERS = self.vault / "Reminders.md"
        self.actions.FOUNDER_OS_DIR = self.vault / "Private" / "Limitless Founder OS"
        self.actions.WORK_OS_STATE = self.vault / "Work_OS" / "rpg_state.live.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_to_vault_writes_private_capture_with_source_metadata(self):
        note = self.actions.save_to_vault(
            title="Morning Brief",
            content="Projects and reminders for the day.",
            source="personal-brief",
        )

        self.assertTrue(note.exists())
        text = note.read_text(encoding="utf-8")
        self.assertIn("source: personal-brief", text)
        self.assertIn("Projects and reminders for the day.", text)
        self.assertIn("[[Codex Hub/000 - Codex Hub|Codex Hub]]", text)

    def test_make_reminder_appends_vault_reminder_and_writes_ics_when_due_exists(self):
        result = self.actions.make_reminder(
            "Call ExampleGym about Retell number",
            due="2026-06-13 09:30",
        )

        reminders = (self.vault / "Reminders.md").read_text(encoding="utf-8")
        self.assertIn("Call ExampleGym about Retell number", reminders)
        self.assertIn("2026-06-13 09:30", reminders)
        self.assertTrue(result["ics_path"].exists())
        ics = result["ics_path"].read_text(encoding="utf-8")
        self.assertIn("BEGIN:VCALENDAR", ics)
        self.assertIn("SUMMARY:Call ExampleGym about Retell number", ics)

    def test_save_health_checkin_records_scores_and_next_action(self):
        path = self.actions.save_health_checkin(
            energy=7,
            sleep_hours=6.5,
            workout="Bike intervals",
            nutrition="Salmon, eggs, water",
            stress=3,
            weight="193",
            note="Felt solid after lunch.",
        )

        text = path.read_text(encoding="utf-8")
        self.assertIn("Energy: 7/10", text)
        self.assertIn("Sleep: 6.5 hours", text)
        self.assertIn("Workout: Bike intervals", text)
        self.assertIn("Next action:", text)

    def test_feedback_capture_records_preference(self):
        path = self.actions.save_feedback(
            action="more_like_this",
            source="market-brief",
            content="AI market summaries are useful.",
        )

        text = path.read_text(encoding="utf-8")
        self.assertIn("more_like_this", text)
        self.assertIn("market-brief", text)
        self.assertIn("AI market summaries are useful.", text)

    def test_mark_founder_item_done_marks_work_os_task_by_id(self):
        state_path = self.vault / "Work_OS" / "rpg_state.live.json"
        state_path.parent.mkdir(parents=True)
        state_path.write_text(
            json.dumps(
                {
                    "tasks": [
                        {
                            "id": "t-ship-demo",
                            "title": "Ship STR website demo",
                            "status": "active",
                            "shipped": False,
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )

        result = self.actions.mark_founder_item_done("t-ship-demo")

        saved = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertTrue(result["matched"])
        self.assertEqual("task", result["type"])
        self.assertEqual("done", saved["tasks"][0]["status"])
        self.assertTrue(saved["tasks"][0]["shipped"])

    def test_mark_founder_item_done_checks_off_matching_reminder(self):
        self.actions.REMINDERS.write_text(
            "# Reminders\n\n- [ ] Call StudioBee about assets\n",
            encoding="utf-8",
        )

        result = self.actions.mark_founder_item_done("StudioBee")

        reminders = self.actions.REMINDERS.read_text(encoding="utf-8")
        self.assertTrue(result["matched"])
        self.assertEqual("reminder", result["type"])
        self.assertIn("- [x] Call StudioBee about assets", reminders)

    def test_record_founder_data_dump_writes_chart_state_and_summary(self):
        result = self.actions.record_founder_data_dump(
            "slept 6.5h, workout 45m, mood 7, bought NVDA, revenue 500",
            source="alpha-chat",
        )

        self.assertTrue(result["matched"])
        self.assertIn("health", result["written"])
        self.assertIn("trade", result["written"])
        self.assertIn("money", result["written"])
        self.assertIn("Sleep", result["summary"])
        self.assertIn("NVDA", result["summary"])
        self.assertTrue((self.actions.FOUNDER_OS_DIR / "personal_state" / "health.jsonl").exists())


class FounderSchedulerTests(unittest.TestCase):
    def test_due_jobs_returns_each_slot_once_per_day(self):
        scheduler = importlib.import_module("founder_scheduler")
        now = datetime(2026, 6, 12, 8, 5)
        last_run = {}

        due = scheduler.due_jobs(now, last_run)
        self.assertIn("morning_brief", [job["id"] for job in due])

        last_run["morning_brief"] = "2026-06-12"
        due_again = scheduler.due_jobs(now, last_run)
        self.assertNotIn("morning_brief", [job["id"] for job in due_again])


class NewsBriefTests(unittest.TestCase):
    def test_parse_rss_items_extracts_titles_links_and_source(self):
        news = importlib.import_module("news_brief")
        rss = """<?xml version="1.0"?>
        <rss><channel><title>World</title>
          <item><title>Major AI policy update</title><link>https://example.com/ai</link><description>New policy details.</description></item>
        </channel></rss>"""

        items = news.parse_rss_items(rss, source="Example")

        self.assertEqual("Major AI policy update", items[0]["title"])
        self.assertEqual("https://example.com/ai", items[0]["link"])
        self.assertEqual("Example", items[0]["source"])

    def test_format_news_items_uses_priority_emoji_and_markdown_links(self):
        news = importlib.import_module("news_brief")

        text = news.format_news_items(
            [
                {
                    "title": "Nvidia raises AI guidance",
                    "link": "https://example.com/nvda",
                    "source": "Example",
                    "lane": "markets",
                }
            ]
        )

        self.assertIn("🟡", text)
        self.assertIn("[Nvidia raises AI guidance](https://example.com/nvda)", text)
        self.assertIn("(Example)", text)


class IPhoneBridgeTests(unittest.TestCase):
    def test_payload_queues_when_webhook_is_not_configured(self):
        bridge = importlib.import_module("iphone_bridge")
        with tempfile.TemporaryDirectory() as tmp:
            bridge.QUEUE_DIR = pathlib.Path(tmp)
            bridge.QUEUE_FILE = pathlib.Path(tmp) / "queue.jsonl"
            payload = bridge.build_payload(
                event="reminder",
                title="Call client",
                message="Call client",
                due="2026-06-13 09:30",
            )

            result = bridge.post_payload(payload, url="")

            self.assertEqual("queued", result["status"])
            self.assertTrue(bridge.QUEUE_FILE.exists())
            self.assertIn("Call client", bridge.QUEUE_FILE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
