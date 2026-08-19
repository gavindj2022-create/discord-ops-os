import json
from pathlib import Path

import pytest

import alfred_security as security
from alfred_security import (
    AuditSink,
    BudgetLedger,
    ConfirmGate,
    ConsentGate,
    KillSwitch,
    OwnerLock,
    Redactor,
    SecurityConfig,
    SecurityContext,
)


class Clock:
    def __init__(self, now):
        self.value = now

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


def test_security_config_defaults_and_owner_lock():
    config = SecurityConfig(owner_user_id="owner-1")

    assert config.guild_id == ""
    assert config.allowed_voice_channel_ids == set()
    assert config.allowed_text_channel_ids == set()
    assert config.audit_path == Path("live_audit.jsonl")
    assert config.budget_path == Path("live_budget.json")
    assert config.caps == {"voice_minutes": 120, "vision": 20, "model": 200}
    assert config.capture_ttl_seconds == 30

    lock = OwnerLock(config)

    assert lock.allow("owner-1") is True
    assert lock.allow("other-user") is False


def test_security_context_defaults_created_at_to_current_time():
    before = security.time.time()
    ctx = SecurityContext(session_id="session-1", actor_id="owner-1")
    after = security.time.time()

    assert ctx.channel_id == ""
    assert ctx.guild_id == ""
    assert ctx.trigger == ""
    assert before <= ctx.created_at <= after


def test_kill_switch_returns_idempotent_stop_state_and_resets():
    assert hasattr(security, "StopState")
    switch = KillSwitch(now=lambda: 100.0)

    first = switch.trigger("first reason")
    second = switch.trigger("second reason")

    assert isinstance(first, security.StopState)
    assert first.reason == "first reason"
    assert first.created_at == 100.0
    assert second is first
    assert switch.is_tripped() is True
    assert switch.state is first

    switch.reset()

    assert switch.is_tripped() is False
    assert switch.state is None


def test_consent_gate_uses_injected_clock_one_shot_and_expires():
    clock = Clock(100.0)
    gate = ConsentGate(now=clock)

    token = gate.grant("capture", ttl_seconds=10)

    assert gate.consume(token, "capture") is True
    assert gate.consume(token, "capture") is False

    expired = gate.grant("capture", ttl_seconds=10)
    clock.advance(11)

    assert gate.consume(expired, "capture") is False

    fresh = gate.grant("capture", ttl_seconds=10)
    gate.clear()

    assert gate.consume(fresh, "capture") is False


def test_consent_gate_expires_at_exact_expiry_boundary():
    clock = Clock(100.0)
    gate = ConsentGate(now=clock)

    token = gate.grant("capture", ttl_seconds=10)
    clock.advance(10)

    assert gate.consume(token, "capture") is False


def test_redactor_masks_secret_like_text():
    text = (
        "Webhook https://discord.com/api/webhooks/123456/secret-token "
        "OPENAI_API_KEY=sk-test password: hunter2"
    )

    result = Redactor().redact_text(text)

    assert result.changed is True
    assert "secret-token" not in result.text
    assert "sk-test" not in result.text
    assert "hunter2" not in result.text
    assert "[REDACTED" in result.text
    assert {"discord_webhook", "api_key", "password"} <= set(result.findings)


def test_budget_ledger_returns_decisions_defaults_day_and_persists_cap(tmp_path, monkeypatch):
    assert hasattr(security, "BudgetDecision")
    monkeypatch.setattr(security.time, "strftime", lambda pattern: "2026-06-16")
    path = tmp_path / "budget.json"
    ledger = BudgetLedger(path, caps={"vision": 2})

    allowed = ledger.charge("vision")
    warn = ledger.charge("vision")
    blocked = ledger.charge("vision")

    assert isinstance(allowed, security.BudgetDecision)
    assert (allowed.status, allowed.kind, allowed.used, allowed.cap) == ("allowed", "vision", 1, 2)
    assert (warn.status, warn.kind, warn.used, warn.cap) == ("warn", "vision", 2, 2)
    assert (blocked.status, blocked.kind, blocked.used, blocked.cap) == ("blocked", "vision", 2, 2)

    stored = json.loads(path.read_text(encoding="utf-8"))

    assert stored["2026-06-16"]["vision"] == 2


def test_budget_ledger_rejects_non_positive_and_non_integer_units(tmp_path):
    ledger = BudgetLedger(tmp_path / "budget.json", caps={"vision": 2}, day="2026-06-16")

    for units in (0, -1, 1.5, "1"):
        with pytest.raises(ValueError):
            ledger.charge("vision", units=units)


def test_budget_ledger_uses_active_day_per_charge_when_not_fixed(tmp_path):
    days = iter(["2026-06-16", "2026-06-17"])
    ledger = BudgetLedger(
        tmp_path / "budget.json",
        caps={"vision": 2},
        day_provider=lambda: next(days),
    )

    first = ledger.charge("vision")
    second = ledger.charge("vision")

    assert (first.status, first.used) == ("allowed", 1)
    assert (second.status, second.used) == ("allowed", 1)

    stored = json.loads((tmp_path / "budget.json").read_text(encoding="utf-8"))

    assert stored["2026-06-16"]["vision"] == 1
    assert stored["2026-06-17"]["vision"] == 1


def test_confirm_gate_uses_injected_clock_default_ttl_and_matching_action_once():
    clock = Clock(100.0)
    gate = ConfirmGate(now=clock)

    token = gate.request("delete-recording")

    clock.advance(59)

    assert gate.consume(token, "other-action") is False
    assert gate.consume(token, "delete-recording") is True
    assert gate.consume(token, "delete-recording") is False

    expired = gate.request("delete-recording")
    clock.advance(61)

    assert gate.consume(expired, "delete-recording") is False


def test_confirm_gate_expires_at_exact_expiry_boundary():
    clock = Clock(100.0)
    gate = ConfirmGate(now=clock)

    token = gate.request("delete-recording", ttl_seconds=60)
    clock.advance(60)

    assert gate.consume(token, "delete-recording") is False


def test_audit_sink_writes_flattened_redacted_jsonl_with_injected_time(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    ctx = SecurityContext(
        session_id="session-1",
        actor_id="owner-1",
        channel_id="text-1",
        guild_id="guild-1",
        trigger="voice",
        created_at=123.0,
    )

    returned_record = AuditSink(audit_path, now=lambda: 456.0).append(
        ctx,
        "capture",
        {"note": "safe", "token": "secret-token", "password": "hunter2"},
    )

    line = audit_path.read_text(encoding="utf-8").strip()
    record = json.loads(line)

    assert returned_record == record
    assert "context" not in record
    assert record["time"] == 456.0
    assert record["event"] == "capture"
    assert record["session_id"] == "session-1"
    assert record["actor_id"] == "owner-1"
    assert record["channel_id"] == "text-1"
    assert record["guild_id"] == "guild-1"
    assert record["trigger"] == "voice"
    assert record["payload"]["note"] == "safe"
    assert "secret-token" not in line
    assert "hunter2" not in line
    assert "password" in record["redaction_findings"]


def test_audit_sink_recursively_redacts_nested_payload_secrets(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    ctx = SecurityContext(session_id="session-1", actor_id="owner-1")

    AuditSink(audit_path, now=lambda: 456.0).append(
        ctx,
        "capture",
        {
            "headers": {"Authorization": "Bearer supersecret"},
            "nested": {
                "api_key": "plain-api-secret",
                "Token": "plain-token",
                "password": "hunter2",
            },
            "items": [
                "Authorization: Bearer listsecret",
                {"secret": "nested-secret", "note": "OPENAI_API_KEY=sk-list"},
            ],
            "tuple_items": ("password: tuplepass",),
        },
    )

    line = audit_path.read_text(encoding="utf-8").strip()
    record = json.loads(line)

    for leaked in (
        "supersecret",
        "plain-api-secret",
        "plain-token",
        "hunter2",
        "listsecret",
        "nested-secret",
        "sk-list",
        "tuplepass",
    ):
        assert leaked not in line

    assert record["payload"]["headers"]["Authorization"].startswith("[REDACTED")
    assert record["payload"]["nested"]["api_key"].startswith("[REDACTED")
    assert record["payload"]["items"][1]["secret"].startswith("[REDACTED")
    assert record["payload"]["tuple_items"][0].startswith("password: [REDACTED")
    assert {"authorization", "api_key", "token", "password", "secret"} <= set(
        record["redaction_findings"]
    )
