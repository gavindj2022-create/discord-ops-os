import pytest

from live_session import LiveSession, LiveSessionManager


class Clock:
    def __init__(self, value):
        self.value = value

    def __call__(self):
        return self.value

    def advance(self, amount):
        self.value += amount


def test_live_session_defaults_match_contract():
    session = LiveSession(
        session_id="session-1",
        owner_id="owner-1",
        voice_channel_id="voice-1",
        started_at=100.0,
    )

    assert session.active is True
    assert session.listening is True
    assert session.muted is False
    assert session.speaking is False
    assert session.watching is False
    assert session.meeting_mode is False
    assert session.capture_consent_token is None
    assert session.stopped_at is None
    assert session.stop_reason == ""
    assert session.transcript == []
    assert session.events == []
    assert session.costs == {}


def test_add_transcript_stringifies_values_returns_item_and_trims_to_200():
    session = LiveSession("session-1", "owner-1", "voice-1", 100.0)

    first = session.add_transcript(123, None, created_at=101.0)
    for index in range(205):
        session.add_transcript("speaker", f"text-{index}", created_at=200.0 + index)

    assert first == {"speaker": "123", "text": "None", "created_at": 101.0}
    assert len(session.transcript) == 200
    assert session.transcript[0]["text"] == "text-5"
    assert session.transcript[-1]["text"] == "text-204"


def test_add_event_stringifies_event_copies_payload_returns_item_and_trims_to_300():
    session = LiveSession("session-1", "owner-1", "voice-1", 100.0)
    payload = {"voice_channel_id": "voice-1", "nested": {"value": "original"}}

    first = session.add_event(123, payload, created_at=101.0)
    payload["voice_channel_id"] = "changed"
    payload["nested"]["value"] = "changed"
    for index in range(305):
        session.add_event("event", {"index": index}, created_at=200.0 + index)

    assert first == {
        "event": "123",
        "payload": {"voice_channel_id": "voice-1", "nested": {"value": "original"}},
        "created_at": 101.0,
    }
    assert len(session.events) == 300
    assert session.events[0]["payload"] == {"index": 5}
    assert session.events[-1]["payload"] == {"index": 304}


def test_record_cost_stringifies_kind_adds_integer_units_and_returns_total():
    session = LiveSession("session-1", "owner-1", "voice-1", 100.0)

    assert session.record_cost(123, "2") == 2
    assert session.record_cost(123, 3) == 5

    assert session.costs == {"123": 5}


def test_record_cost_rejects_non_positive_and_non_integer_units():
    session = LiveSession("session-1", "owner-1", "voice-1", 100.0)

    for units in (0, -1, "0", "-1", 1.5, True, None):
        with pytest.raises(ValueError):
            session.record_cost("model", units)


def test_set_muted_updates_listening_from_active_state():
    session = LiveSession("session-1", "owner-1", "voice-1", 100.0)

    session.set_muted(True)

    assert session.muted is True
    assert session.listening is False

    session.set_muted(False)

    assert session.muted is False
    assert session.listening is True

    session.active = False
    session.set_muted(False)

    assert session.listening is False


def test_stop_clears_runtime_state_consent_and_records_defaults():
    session = LiveSession(
        "session-1",
        "owner-1",
        "voice-1",
        100.0,
        speaking=True,
        watching=True,
        meeting_mode=True,
        capture_consent_token="consent-1",
    )

    session.stop("", stopped_at=150.0)

    assert session.active is False
    assert session.listening is False
    assert session.muted is True
    assert session.speaking is False
    assert session.watching is False
    assert session.meeting_mode is False
    assert session.capture_consent_token is None
    assert session.stop_reason == "stopped"
    assert session.stopped_at == 150.0


def test_stop_is_idempotent_and_preserves_first_reason_and_time():
    session = LiveSession("session-1", "owner-1", "voice-1", 100.0)

    session.stop("first", stopped_at=150.0)
    session.stop("second", stopped_at=200.0)

    assert session.stop_reason == "first"
    assert session.stopped_at == 150.0


def test_status_payload_reports_current_state_last_event_and_costs():
    session = LiveSession("session-1", "owner-1", "voice-1", 100.0)
    session.speaking = True
    session.watching = True
    session.meeting_mode = True
    session.record_cost("model", 2)
    session.add_event("session.start", {"voice_channel_id": "voice-1"}, created_at=101.0)

    assert session.status_payload() == {
        "active": True,
        "listening": True,
        "muted": False,
        "speaking": True,
        "watching": True,
        "meeting_mode": True,
        "session_id": "session-1",
        "voice_channel_id": "voice-1",
        "last_event": "session.start",
        "cost_today": {"model": 2},
    }


def test_manager_start_uses_injected_clock_and_adds_start_event():
    clock = Clock(100.0)
    manager = LiveSessionManager(now=clock, id_factory=lambda: "live-1")

    session = manager.start("owner-1", "voice-1")

    assert session.session_id == "live-1"
    assert session.owner_id == "owner-1"
    assert session.voice_channel_id == "voice-1"
    assert session.started_at == 100.0
    assert session.events == [
        {
            "event": "session.start",
            "payload": {"voice_channel_id": "voice-1"},
            "created_at": 100.0,
        }
    ]
    assert manager.active_session() is session
    assert manager.active() is session


def test_manager_start_replaces_active_session_with_replaced_reason():
    clock = Clock(100.0)
    ids = iter(["live-1", "live-2"])
    manager = LiveSessionManager(now=clock, id_factory=lambda: next(ids))
    first = manager.start("owner-1", "voice-1")

    clock.advance(10)
    second = manager.start("owner-2", "voice-2")

    assert first.active is False
    assert first.stop_reason == "replaced"
    assert first.stopped_at == 110.0
    assert second.session_id == "live-2"
    assert second.active is True
    assert manager.active_session() is second


def test_manager_stop_uses_injected_clock_adds_stop_event_and_is_idempotent():
    clock = Clock(100.0)
    manager = LiveSessionManager(now=clock, id_factory=lambda: "live-1")
    session = manager.start("owner-1", "voice-1")
    session.capture_consent_token = "consent-1"

    clock.advance(15)
    stopped = manager.stop("kill switch")
    stopped_again = manager.stop("second stop")

    assert stopped is session
    assert stopped.active is False
    assert stopped.stop_reason == "kill switch"
    assert stopped.stopped_at == 115.0
    assert stopped.capture_consent_token is None
    assert stopped.events[-1] == {
        "event": "session.stop",
        "payload": {"reason": "kill switch"},
        "created_at": 115.0,
    }
    assert manager.active_session() is None
    assert manager.active() is None
    assert stopped_again is None
