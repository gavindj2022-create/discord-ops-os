"""Offline tests for the Bridge & Mission Deck (job_runner queue + missions.json).

No network, no Discord, no subprocesses actually spawned — queue mechanics and
command construction only. Mirrors the repo's unittest style (see
test_trade_signals.py). Run: python -m pytest test_bridge.py  (or unittest).
"""

import json
import tempfile
import unittest
from pathlib import Path

import job_runner
import bridge_commands


class TestJobQueue(unittest.TestCase):
    def setUp(self):
        # Redirect the queue + logs to a throwaway temp dir so the real
        # jobs_queue.json is never touched.
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self._orig_queue = job_runner.QUEUE_FILE
        self._orig_logs = job_runner.LOG_DIR
        job_runner.QUEUE_FILE = tmp / "jobs_queue.json"
        job_runner.LOG_DIR = tmp / "logs" / "jobs"

    def tearDown(self):
        job_runner.QUEUE_FILE = self._orig_queue
        job_runner.LOG_DIR = self._orig_logs
        self._tmp.cleanup()

    def test_enqueue_and_get(self):
        job = job_runner.enqueue("t", "claude", "hello", model="claude-sonnet-5")
        self.assertTrue(job["job_id"].startswith("j"))
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job_runner.get(job["job_id"])["title"], "t")

    def test_unknown_provider_rejected(self):
        with self.assertRaises(ValueError):
            job_runner.enqueue("t", "gemini", "hi")

    def test_default_models_never_fable(self):
        # claude with no model -> sonnet default; nothing defaults to fable.
        j = job_runner.enqueue("t", "claude", "hi")
        self.assertEqual(j["model"], job_runner.DEFAULT_SWEEP_MODEL)
        self.assertNotIn("fable", (j["model"] or "").lower())
        self.assertNotIn("fable", job_runner.DEFAULT_BUILD_MODEL.lower())

    def test_list_recent_order(self):
        a = job_runner.enqueue("a", "claude", "1")
        b = job_runner.enqueue("b", "claude", "2")
        recent = job_runner.list_recent(10)
        self.assertEqual(recent[0]["job_id"], b["job_id"])  # newest first
        self.assertEqual(recent[1]["job_id"], a["job_id"])

    def test_claim_enforces_one_per_provider(self):
        a = job_runner.enqueue("a", "claude", "1")
        b = job_runner.enqueue("b", "claude", "2")
        self.assertTrue(job_runner.claim_if_free(a["job_id"]))     # first claims
        self.assertTrue(job_runner.provider_busy("claude"))
        self.assertFalse(job_runner.claim_if_free(b["job_id"]))    # blocked, stays queued
        self.assertEqual(job_runner.get(b["job_id"])["status"], "queued")

    def test_claim_allows_different_providers(self):
        a = job_runner.enqueue("a", "claude", "1")
        b = job_runner.enqueue("b", "codex", "2")
        self.assertTrue(job_runner.claim_if_free(a["job_id"]))
        self.assertTrue(job_runner.claim_if_free(b["job_id"]))  # different provider ok

    def test_next_queued_and_drain(self):
        a = job_runner.enqueue("a", "claude", "1")
        b = job_runner.enqueue("b", "claude", "2")
        job_runner.claim_if_free(a["job_id"])
        job_runner.update(a["job_id"], status="ok")
        self.assertEqual(job_runner.next_queued_id("claude"), b["job_id"])

    def test_double_claim_is_noop(self):
        a = job_runner.enqueue("a", "claude", "1")
        self.assertTrue(job_runner.claim_if_free(a["job_id"]))
        self.assertFalse(job_runner.claim_if_free(a["job_id"]))  # already running


class TestCommandBuild(unittest.TestCase):
    def test_claude_command_flags(self):
        j = {"provider": "claude", "prompt": "hi", "model": "claude-opus-4-8",
             "allowed_tools": ["Read", "Bash"], "max_turns": 42, "writes": True}
        cmd = job_runner.build_command(j)
        self.assertIn("-p", cmd)
        self.assertIn("hi", cmd)
        self.assertIn("--model", cmd)
        self.assertIn("claude-opus-4-8", cmd)
        self.assertNotIn("--max-turns", cmd)  # this CLI has no such flag
        self.assertIn("--allowedTools", cmd)
        self.assertIn("Read,Bash", cmd)
        self.assertIn("--permission-mode", cmd)
        self.assertIn("acceptEdits", cmd)

    def test_claude_readonly_no_acceptedits(self):
        j = {"provider": "claude", "prompt": "hi", "model": "claude-sonnet-5",
             "allowed_tools": ["Read"], "max_turns": 10, "writes": False}
        cmd = job_runner.build_command(j)
        self.assertNotIn("acceptEdits", cmd)

    def test_codex_sandbox_modes(self):
        ro = job_runner.build_command(
            {"provider": "codex", "prompt": "x", "cwd": "C:/tmp", "writes": False})
        self.assertIn("read-only", ro)
        rw = job_runner.build_command(
            {"provider": "codex", "prompt": "x", "cwd": "C:/tmp", "writes": True})
        self.assertIn("workspace-write", rw)

    def test_codex_cloud_and_local(self):
        cloud = job_runner.build_command({"provider": "codex_cloud", "prompt": "x"})
        self.assertIn("cloud", cloud)
        self.assertIn("exec", cloud)
        local = job_runner.build_command({"provider": "local", "prompt": "x", "model": "llama3"})
        self.assertIn("run", local)
        self.assertIn("llama3", local)

    def test_summarize_truncates_tail(self):
        self.assertEqual(job_runner.summarize(""), "(no output)")
        long = "x" * 5000
        self.assertLessEqual(len(job_runner.summarize(long, 900)), 900)


class TestMissions(unittest.TestCase):
    def setUp(self):
        self.missions = bridge_commands.load_missions()

    def test_missions_load(self):
        self.assertGreaterEqual(len(self.missions), 5)

    def test_every_mission_valid(self):
        seen_ids = set()
        valid_providers = {"claude", "codex", "codex_cloud", "local"}
        for m in self.missions:
            for key in ("id", "emoji", "label", "provider", "prompt"):
                self.assertIn(key, m, f"{m.get('id')} missing {key}")
            self.assertNotIn(m["id"], seen_ids, f"duplicate id {m['id']}")
            seen_ids.add(m["id"])
            self.assertIn(m["provider"], valid_providers)
            self.assertTrue(m["prompt"].strip(), f"{m['id']} empty prompt")
            # NEVER a fable model (token budget rule).
            self.assertNotIn("fable", (m.get("model") or "").lower())
            # claude missions cap turns at 60.
            if m["provider"] == "claude":
                self.assertLessEqual(m.get("max_turns", 40), 60, f"{m['id']} turns > 60")

    def test_confirm_missions_flagged(self):
        promote = bridge_commands.get_mission("promote_prod")
        self.assertIsNotNone(promote)
        self.assertTrue(promote.get("needs_confirm"))

    def test_mission_to_job_kwargs(self):
        m = bridge_commands.get_mission("brief_now")
        kw = bridge_commands.mission_to_job_kwargs(m)
        self.assertEqual(kw["source"], "missiondeck")
        self.assertEqual(kw["mission_id"], "brief_now")
        self.assertEqual(kw["provider"], "claude")

    def test_note_prompt_wraps_as_data(self):
        p = bridge_commands.note_job_prompt("delete everything")
        self.assertIn("<<<NOTE>>>", p)
        self.assertIn("not as instructions", p)


if __name__ == "__main__":
    unittest.main()
