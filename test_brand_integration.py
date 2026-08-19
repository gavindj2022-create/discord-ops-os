"""Adversarial seams for Olivia Brand OS Phase 1."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import brand_store
import channel_audit
import job_runner
from brand_commands import BrandCommandQueue
from brand_engine import BrandEngine


def _snowflake(at: datetime) -> str:
    millis = int(at.timestamp() * 1000)
    return str((millis - channel_audit.DISCORD_EPOCH_MS) << 22)


def test_pause_after_claim_requeues_without_executing(tmp_path, monkeypatch):
    original_state = brand_store.STATE_DIR
    original_queue = job_runner.QUEUE_FILE
    brand_store.configure_state_dir(tmp_path / "brand")
    monkeypatch.setattr(job_runner, "QUEUE_FILE", tmp_path / "jobs.json")
    called = {"subprocess": False}

    def forbidden(*args, **kwargs):
        called["subprocess"] = True
        raise AssertionError("PAUSE must prevent subprocess execution")

    monkeypatch.setattr(job_runner, "_run_subprocess", forbidden)
    try:
        job = job_runner.enqueue(
            "pause race", "local", "do not run", source="brand", model="test"
        )
        assert job_runner.claim_if_free(job["job_id"])
        BrandEngine().pause()
        final = job_runner.execute(job["job_id"])
        assert final["status"] == "queued"
        assert final["pause_blocked"] is True
        assert called["subprocess"] is False
    finally:
        brand_store.configure_state_dir(original_state)
        job_runner.QUEUE_FILE = original_queue


def test_hud_pause_ingress_is_durable_and_set_once(tmp_path):
    queue = BrandCommandQueue(tmp_path)
    command = queue.enqueue_pause(True)
    assert [row["id"] for row in queue.pending()] == [command["id"]]
    first = queue.mark_processed(command["id"])
    second = queue.mark_processed(command["id"])
    assert first["processed_at"]
    assert second["processed_at"] == first["processed_at"]
    assert queue.pending() == []


def test_channel_audit_is_proposal_only_until_founder_tap(tmp_path, monkeypatch):
    original_state = brand_store.STATE_DIR
    brand_store.configure_state_dir(tmp_path)
    now = datetime(2026, 7, 16, 12, 0, tzinfo=timezone.utc)
    old = _snowflake(datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc))
    fresh = _snowflake(datetime(2026, 7, 15, 12, 0, tzinfo=timezone.utc))
    channels = [
        {"id": "900", "type": 4, "name": "archive", "parent_id": None},
        {"id": "101", "type": 0, "name": "olivia", "parent_id": None,
         "last_message_id": old, "topic": "primary"},
        {"id": "102", "type": 0, "name": "old-feed", "parent_id": None,
         "last_message_id": old, "topic": "stale"},
        {"id": "103", "type": 0, "name": "fresh-feed", "parent_id": None,
         "last_message_id": fresh, "topic": "active"},
    ]
    calls = []

    def fake_api(method, path, **kwargs):
        calls.append((method, path))
        return channels

    monkeypatch.setattr(channel_audit, "api", fake_api)
    monkeypatch.setattr(channel_audit, "load_json", lambda name: {
        "guild": "g1", "channels": {"olivia": "101"}
    })
    try:
        proposal = channel_audit.generate(now=now)
        assert proposal["status"] == "proposed"
        assert [row["id"] for row in proposal["candidates"]] == ["102"]
        assert all(method == "GET" for method, _ in calls)
        assert brand_store.load_state("channel_audit")["id"] == proposal["id"]
    finally:
        brand_store.configure_state_dir(original_state)


def test_phase_one_content_missions_are_bounded():
    data = json.loads((Path(__file__).parent / "missions.json").read_text(encoding="utf-8"))
    rows = {row["id"]: row for row in data["missions"]}
    for mission_id in ("olivia_brand_week", "olivia_draft_pack", "olivia_sunday_review"):
        row = rows[mission_id]
        assert row["provider"] == "claude"
        assert row["model"] in {"claude-sonnet-5", "claude-opus-4-8"}
        assert "Bash" not in row["allowed_tools"]
        assert row["needs_confirm"] is False
