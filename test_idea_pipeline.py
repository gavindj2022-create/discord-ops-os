from datetime import datetime, timedelta
from pathlib import Path

import idea_pipeline


def _capture(tmp_path: Path, text: str, now=None):
    return idea_pipeline.capture_idea(
        text,
        source="test:/notes",
        now=now or datetime(2026, 7, 16, 10, 0),
        state_dir=tmp_path / "state",
        ideas_dir=tmp_path / "ideas",
        memory_file=tmp_path / "olivia_memory.md",
        reminders_file=tmp_path / "Reminders.md",
    )


def test_capture_safe_idea_creates_plan_memory_reminder_and_state(tmp_path):
    idea = _capture(tmp_path, "Build a draft FAQ for the Bella receptionist offer")

    assert idea["execution_mode"] == "safe_local"
    assert idea["requires_approval"] is False
    assert Path(idea["plan_path"]).exists()
    assert idea["memory_saved"] is True
    assert idea["reminder_saved"] is True
    assert idea["quest_id"]
    assert not (tmp_path / "olivia_memory.md").exists()
    assert not (tmp_path / "Reminders.md").exists()
    assert idea_pipeline.get_idea(idea["id"], state_dir=tmp_path / "state")["status"] == "planned"


def test_risky_idea_is_plan_only(tmp_path):
    idea = _capture(tmp_path, "Deploy it to production and email the client")

    assert idea["execution_mode"] == "plan_only"
    assert idea["requires_approval"] is True
    assert "deployment or services" in idea["approval_flags"]
    assert "external communication" in idea["approval_flags"]


def test_job_result_updates_idea_status(tmp_path):
    idea = _capture(tmp_path, "Draft three local content ideas")
    attached = idea_pipeline.attach_job(idea["id"], "j123", state_dir=tmp_path / "state")
    assert attached["status"] == "working"

    updated = idea_pipeline.mark_job_result({
        "source": "olivia_idea",
        "mission_id": idea["id"],
        "status": "ok",
        "result_summary": "Created a first pass.",
        "log_path": "logs/jobs/j123.log",
    }, state_dir=tmp_path / "state")
    assert updated["status"] == "ready_for_review"
    assert updated["result_summary"] == "Created a first pass."


def test_one_nudge_then_silent(tmp_path):
    captured = datetime(2026, 7, 16, 10, 0)
    idea = _capture(tmp_path, "Outline a new case study", captured)
    due_at = captured + timedelta(hours=4, minutes=1)

    due = idea_pipeline.due_nudges(
        now=due_at, state_dir=tmp_path / "state")
    assert [item["id"] for item in due] == [idea["id"]]

    idea_pipeline.mark_nudged(
        idea["id"], now=due_at, state_dir=tmp_path / "state")
    assert idea_pipeline.due_nudges(
        now=due_at + timedelta(days=2), state_dir=tmp_path / "state") == []
