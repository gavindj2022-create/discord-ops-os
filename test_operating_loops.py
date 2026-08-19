import importlib
import json
import pathlib
import sys
import tempfile
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class OperatingLoopBackendTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("operating_loops")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.state_path = self.root / "operating_hub_state.json"
        self.work_state = self.root / "rpg_state.live.json"
        self.project_index = self.root / "project_index.json"
        self.reminders = self.root / "Reminders.md"
        self.deploy_dir = self.root / "Agent Deployments"
        self.vault_dir = self.root / "vault"
        self.work_state.write_text(json.dumps({
            "tasks": [
                {"id": "t1", "title": "Ship Limitless OS loop", "priority": "boss", "status": "active", "shipped": False},
                {"id": "t2", "title": "Clean inbox", "priority": "high", "status": "todo", "shipped": False},
                {"id": "t3", "title": "Old done thing", "priority": "low", "status": "done", "shipped": True},
            ],
            "projects": [
                {"name": "Limitless Discord Hub", "status": "active", "progress": 78, "notes": "Discord OS"},
            ],
        }), encoding="utf-8")
        self.project_index.write_text(json.dumps({
            "projects": [
                {"name": "ReceiptVault", "status": "active", "progress": 70, "next": "Beta polish"},
            ],
        }), encoding="utf-8")
        self.reminders.write_text("# Reminders\n\n- [ ] Pay invoice\n- [x] Done old thing\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_mission_card_uses_top_tasks_reminders_and_projects(self):
        card = self.mod.build_mission_card(
            work_state_path=self.work_state,
            reminders_path=self.reminders,
            project_index_path=self.project_index,
            state_path=self.state_path,
        )

        self.assertEqual("Ship Limitless OS loop", card["boss"]["title"])
        self.assertEqual(["Ship Limitless OS loop", "Clean inbox"], [task["title"] for task in card["top_tasks"]])
        self.assertEqual(["Pay invoice"], card["reminders"])
        self.assertEqual("Limitless Discord Hub", card["projects"][0]["name"])

    def test_record_ship_awards_xp_and_updates_streak(self):
        result = self.mod.record_ship(
            "Published mission control",
            state_path=self.state_path,
            vault_dir=self.vault_dir,
        )
        state = json.loads(self.state_path.read_text(encoding="utf-8"))

        self.assertEqual("Published mission control", result["title"])
        self.assertGreaterEqual(state["xp"]["total"], self.mod.XP_SHIP)
        self.assertEqual(1, state["xp"]["streak"])
        self.assertTrue((self.vault_dir / "Private" / "Limitless Founder OS" / "Ship Log.md").exists())

    def test_watchtower_status_reads_process_lines_and_olivia_status(self):
        olivia_status = self.root / "OLIVIA_STATUS.json"
        olivia_status.write_text(json.dumps({"system": "online", "active_projects": [{"name": "ReceiptVault"}]}), encoding="utf-8")

        status = self.mod.build_watchtower_status(
            process_lines=["python alfred_bot.py", "python work_rpg_server.py"],
            olivia_status_path=olivia_status,
        )

        self.assertTrue(status["processes"]["alfred_bot"])
        self.assertTrue(status["processes"]["work_rpg_server"])
        self.assertFalse(status["processes"]["olivia_core"])
        self.assertEqual("online", status["olivia"]["system"])

    def test_create_agent_deployment_writes_prompt_and_queue_state(self):
        deployment = self.mod.create_agent_deployment(
            project="ReceiptVault",
            role="Backend API Specialist",
            brief="Wire the beta status endpoint.",
            project_index_path=self.project_index,
            deploy_dir=self.deploy_dir,
            state_path=self.state_path,
        )
        prompt = pathlib.Path(deployment["path"]).read_text(encoding="utf-8")

        self.assertIn("ReceiptVault", prompt)
        self.assertIn("Backend API Specialist", prompt)
        self.assertIn("Wire the beta status endpoint.", prompt)
        self.assertIn(deployment["id"], json.loads(self.state_path.read_text(encoding="utf-8"))["deployments"][0]["id"])

    def test_triage_capture_routes_to_action_files(self):
        result = self.mod.triage_capture(
            source="ideas-inbox",
            text="Build a better intake card",
            action="task",
            state_path=self.state_path,
            vault_dir=self.vault_dir,
        )

        self.assertEqual("task", result["action"])
        self.assertTrue(pathlib.Path(result["path"]).exists())
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual("Build a better intake card", state["triage"][-1]["text"])

    def test_alfred_bot_exposes_operating_loop_commands(self):
        bot_file = (HERE / "alfred_bot.py").read_text(encoding="utf-8")

        for command in ("mission", "watchtower", "deploy", "xp", "triage"):
            self.assertIn(f'@bot.tree.command(name="{command}"', bot_file)


if __name__ == "__main__":
    unittest.main()
