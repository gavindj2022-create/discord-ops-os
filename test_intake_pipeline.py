"""Unit tests for the Build Intake pipeline (intake_pipeline.py).

Pure/local: no Discord, no provider calls. Vault write dirs + the JSON state
store are redirected to tmp so nothing touches Gav's real vault.
"""

import json
from pathlib import Path

import pytest

import intake_pipeline as ip


@pytest.fixture
def tmp_vault(tmp_path, monkeypatch):
    """Redirect all filesystem writes into a throwaway dir."""
    monkeypatch.setattr(ip, "INTAKE_DIR", tmp_path / "intake")
    monkeypatch.setattr(ip, "ATTACH_DIR", tmp_path / "intake" / "attachments")
    monkeypatch.setattr(ip, "BRIEFS_DIR", tmp_path / "intake" / "briefs")
    monkeypatch.setattr(ip, "PLANS_DIR", tmp_path / "intake" / "plans")
    monkeypatch.setattr(ip, "NOTES_FILE", tmp_path / "intake" / "Filed Notes.md")
    monkeypatch.setattr(ip, "BRAIN_PROFILE", tmp_path / "brain_profile.md")
    monkeypatch.setattr(ip, "PROJECTS_ROOT", tmp_path / "builds")
    return tmp_path


def _state_dir(tmp_vault):
    return str(tmp_vault / "state")


def _write_log(tmp_vault, stdout: str) -> str:
    """Write a job_runner-shaped log file and return its path."""
    log = tmp_vault / "job.log"
    log.write_text(
        "# Job jX — decipher\n# provider=claude\n# prompt:\nx\n\n"
        f"# ── stdout ──\n{stdout}\n\n# ── stderr ──\n\n",
        encoding="utf-8")
    return str(log)


# ── verdict parsing ──

def test_parse_verdict_from_fenced_block():
    text = (
        "## Transcription\nStuff\n\n"
        "Here is my verdict:\n"
        '```json\n{"type": "project", "title": "Phone Record Agent", '
        '"confidence": 0.9, "summary": "an agent", '
        '"interview_questions": ["a", "b"], "recommended_builder": "claude"}\n```\n')
    v = ip.parse_verdict(text)
    assert v and v["type"] == "project"
    assert v["title"] == "Phone Record Agent"
    assert v["recommended_builder"] == "claude"


def test_parse_verdict_takes_last_block():
    text = ('```json\n{"type":"note","title":"x"}\n```\n'
            'more\n```json\n{"type":"project","title":"y"}\n```')
    v = ip.parse_verdict(text)
    assert v["type"] == "project" and v["title"] == "y"


def test_parse_verdict_none_on_garbage():
    assert ip.parse_verdict("no json here at all") is None


# ── intake + status machine ──

def test_save_intake_and_get(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("Build me a thing", [("note.png", b"\x89PNG bytes")],
                           "discord:build-intake", state_dir=sd)
    assert order["status"] == "captured"
    assert order["images"] and Path(order["images"][0]).exists()
    got = ip.get_order(order["id"], state_dir=sd)
    assert got["id"] == order["id"]


def test_save_intake_requires_content(tmp_vault):
    with pytest.raises(ValueError):
        ip.save_intake("", [], "discord:build-intake", state_dir=_state_dir(tmp_vault))


def test_attach_job_advances_status(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("x", [], state_dir=sd)
    up = ip.attach_job(order["id"], "j123", "decipher", state_dir=sd)
    assert up["status"] == "deciphering" and up["decipher_job_id"] == "j123"


# ── classify: project vs note ──

def test_classify_project_writes_brief(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("phone record agent", [], state_dir=sd)
    stdout = (
        "## Transcription\nphone record agent, books appts\n\n"
        "## Interpreted Intent\nAn agent that records calls.\n\n"
        '```json\n{"type":"project","title":"Phone Record Agent","confidence":0.88,'
        '"summary":"records calls","interview_questions":["which CRM?","which phone?"],'
        '"recommended_builder":"claude"}\n```')
    log = _write_log(tmp_vault, stdout)
    up, verdict = ip.classify_result(order["id"], log, stdout[-900:], state_dir=sd)
    assert verdict["type"] == "project"
    assert up["status"] == "awaiting_route"
    assert up["type"] == "project"
    assert up["interview_questions"] == ["which CRM?", "which phone?"]
    assert up["recommended_builder"] == "claude"
    assert Path(up["brief_path"]).exists()
    assert "Phone Record Agent" in Path(up["brief_path"]).read_text(encoding="utf-8")


def test_classify_note_files_note(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("remember to call the pool guy", [], state_dir=sd)
    stdout = ('## Transcription\ncall the pool guy tuesday\n\n'
              '```json\n{"type":"note","title":"Call pool guy","confidence":0.95,'
              '"summary":"a reminder","interview_questions":[],'
              '"recommended_builder":"claude"}\n```')
    log = _write_log(tmp_vault, stdout)
    up, verdict = ip.classify_result(order["id"], log, stdout[-900:], state_dir=sd)
    assert verdict["type"] == "note"
    assert up["status"] == "filed_note"
    assert ip.NOTES_FILE.exists()
    assert "pool guy" in ip.NOTES_FILE.read_text(encoding="utf-8")


def test_classify_unparseable_blocks(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("blurry", [], state_dir=sd)
    log = _write_log(tmp_vault, "I could not read anything useful here.")
    up, verdict = ip.classify_result(order["id"], log, "garbage", state_dir=sd)
    assert verdict is None
    assert up["status"] == "blocked"


# ── routing + build kwargs ──

def test_set_builder_and_planning_kwargs(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("thing", [], state_dir=sd)
    ip.set_builder(order["id"], "codex", state_dir=sd)
    order = ip.get_order(order["id"], state_dir=sd)
    assert order["assigned_provider"] == "codex"
    kw = ip.planning_job_kwargs(order)
    assert kw["provider"] == "codex" and kw["writes"] is False
    assert kw["source"] == "intake_plan"


def test_build_kwargs_writes_and_council(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("thing", [], state_dir=sd)
    ip.set_builder(order["id"], "claude", state_dir=sd)
    order = ip.get_order(order["id"], state_dir=sd)
    kw = ip.build_job_kwargs(order)
    assert kw["writes"] is True
    assert "Task" in kw["allowed_tools"]  # can deploy Council
    assert kw["source"] == "intake_build"
    # Full spec (with the Council clause) is written to a file to avoid Windows
    # argv truncation; the argv prompt is just a short ASCII pointer to it.
    assert "_FORGE_BUILD.md" in kw["prompt"]
    spec = Path(ip.project_dir(order)) / "_FORGE_BUILD.md"
    assert spec.exists() and "/council" in spec.read_text(encoding="utf-8")


def test_build_kwargs_codex_no_task_tool(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("thing", [], state_dir=sd)
    ip.set_builder(order["id"], "codex", state_dir=sd)
    order = ip.get_order(order["id"], state_dir=sd)
    kw = ip.build_job_kwargs(order)
    assert "Task" not in kw["allowed_tools"]
    assert kw["provider"] == "codex"


# ── build result: done / paused / failed ──

def test_mark_build_done(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("thing", [], state_dir=sd)
    up, outcome = ip.mark_build_result(order["id"], "ok", "built it", "", state_dir=sd)
    assert outcome == "done" and up["status"] == "done"


def test_mark_build_paused_on_quota(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("thing", [], state_dir=sd)
    up, outcome = ip.mark_build_result(
        order["id"], "failed", "Error: you have hit your usage limit / rate limit",
        "", state_dir=sd)
    assert outcome == "paused" and up["status"] == "paused_no_credits"


def test_mark_build_failed_non_quota(tmp_vault):
    sd = _state_dir(tmp_vault)
    order = ip.save_intake("thing", [], state_dir=sd)
    up, outcome = ip.mark_build_result(
        order["id"], "failed", "Traceback: NameError foo", "", state_dir=sd)
    assert outcome == "failed" and up["status"] == "blocked"


def test_is_quota_error():
    assert ip.is_quota_error("429 Too Many Requests")
    assert ip.is_quota_error("insufficient credit")
    assert not ip.is_quota_error("all good, done")


# ── prompts are safe (untrusted-data framing) ──

def test_decipher_prompt_frames_note_as_data(tmp_vault):
    order = ip.save_intake("do something", [("x.png", b"x")],
                           state_dir=_state_dir(tmp_vault))
    p = ip.decipher_prompt(order)
    assert "DATA" in p and "not" in p.lower()
    assert order["images"][0] in p  # image path referenced for the Read tool
