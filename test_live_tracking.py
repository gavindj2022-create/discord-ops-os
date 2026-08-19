import json

from live_session import LiveSessionManager
from live_tracking import append_session_note, build_mirror_embed, update_hud_status


def make_session():
    manager = LiveSessionManager(now=lambda: 100.0, id_factory=lambda: "s1")
    return manager.start("gav", "voice")


def test_append_session_note_writes_markdown_under_vault_path(tmp_path):
    session = make_session()
    session.add_transcript("gav", "hello")

    path = append_session_note(tmp_path, session, "Session summary")

    assert path.parent == tmp_path / "Private" / "Limitless Founder OS" / "Alfred Live"
    assert path.name.endswith("-s1.md")
    text = path.read_text(encoding="utf-8")
    assert "# Alfred Live Session s1" in text
    assert "Session summary" in text
    assert "- gav: hello" in text


def test_append_session_note_redacts_summary_transcript_and_event_payload(tmp_path):
    session = make_session()
    session.add_transcript("gav", "OPENAI_API_KEY=sk-transcript")
    session.add_event("vision.summary", {"summary": "password: hunter2"})

    path = append_session_note(tmp_path, session, "token Bearer abc123")
    text = path.read_text(encoding="utf-8")

    assert "sk-transcript" not in text
    assert "hunter2" not in text
    assert "abc123" not in text
    assert "[REDACTED" in text


def test_append_session_note_keeps_only_last_50_events(tmp_path):
    session = make_session()
    for index in range(55):
        session.add_event(f"event-{index}", {"index": index})

    text = append_session_note(tmp_path, session, "summary").read_text(encoding="utf-8")

    assert "- event-4:" not in text
    assert "- event-5:" in text
    assert "- event-54:" in text


def test_append_session_note_sanitizes_session_id_for_filename(tmp_path):
    session = make_session()
    session.session_id = "../bad/session"

    path = append_session_note(tmp_path, session, "summary")

    assert path.parent == tmp_path / "Private" / "Limitless Founder OS" / "Alfred Live"
    assert ".." not in path.name
    assert "/" not in path.name
    assert "\\" not in path.name


def test_build_mirror_embed_is_sanitized_truncated_shape():
    embed = build_mirror_embed(
        "voice.reply",
        "OPENAI_API_KEY=sk-secret " + ("x" * 2000),
        color="123",
    )

    assert embed["title"] == "Alfred Live: voice.reply"
    assert len(embed["description"]) == 1800
    assert "sk-secret" not in embed["description"]
    assert embed["color"] == 123
    assert embed["footer"] == {"text": "Limitless - Alfred Live"}


def test_update_hud_status_preserves_existing_keys_and_creates_parent(tmp_path):
    status_path = tmp_path / "nested" / "OLIVIA_STATUS.json"
    session = make_session()
    session.record_cost("vision", 1)

    data = update_hud_status(status_path, session)

    assert data["discord_live"]["active"] is True
    assert data["discord_live"]["cost_today"]["vision"] == 1
    assert json.loads(status_path.read_text(encoding="utf-8")) == data

    status_path.write_text(json.dumps({"system": "online"}), encoding="utf-8")
    update_hud_status(status_path, session)
    data = json.loads(status_path.read_text(encoding="utf-8"))

    assert data["system"] == "online"
    assert data["discord_live"]["voice_channel_id"] == "voice"


def test_update_hud_status_writes_inactive_default_when_session_is_missing(tmp_path):
    data = update_hud_status(tmp_path / "OLIVIA_STATUS.json", None)

    assert data["discord_live"] == {
        "active": False,
        "listening": False,
        "muted": True,
        "speaking": False,
        "watching": False,
        "meeting_mode": False,
        "session_id": "",
        "voice_channel_id": "",
        "last_event": "",
        "cost_today": {},
    }
