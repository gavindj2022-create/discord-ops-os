"""Offline contract tests for the reversible five-lane Discord OS."""

import json

import build_minimal_os
from build_minimal_os import apply_plan, build_plan, restore
from founder_scheduler import SCHEDULE
from minimal_os_routes import (
    CANONICAL_CHANNELS,
    SCHEDULE_KIND_ROUTES,
    build_intake_payload,
    capture_mode,
    resolve_channel_key,
    resolve_webhook_lane,
    schedule_destination,
)


ENABLED = {"minimal_os": {"enabled": True}}
DISABLED = {"minimal_os": {"enabled": False}}


def test_runtime_routes_collapse_to_five_lanes_only():
    legacy = {
        "founder-command": "command",
        "personal-brief": "daily",
        "market-brief": "money",
        "ideas-inbox": "capture",
        "maintenance-emergency": "alerts",
    }
    assert {
        resolve_channel_key(source, ENABLED)
        for source in legacy
    } == set(CANONICAL_CHANNELS)
    for source, destination in legacy.items():
        assert resolve_channel_key(source, ENABLED) == destination
        assert resolve_channel_key(source, DISABLED) == source


def test_alert_webhook_alias_keeps_notification_lane():
    assert resolve_webhook_lane("maint_emergency", ENABLED) == "alerts"
    assert resolve_webhook_lane("mail_urgent", ENABLED) == "alerts"
    assert resolve_webhook_lane("personal_brief", ENABLED) == "daily"
    assert resolve_webhook_lane("maint_emergency", DISABLED) == "maint-emergency"


def test_command_chat_is_not_hijacked_by_forge():
    assert build_intake_payload("what should I work on?", False, True) == (
        "what should I work on?",
        False,
    )
    assert build_intake_payload("build: make the dashboard", False, True) == (
        "make the dashboard",
        True,
    )
    assert build_intake_payload("notebook page", True, True) == (
        "notebook page",
        True,
    )
    assert build_intake_payload("legacy note", False, False) == (
        "legacy note",
        True,
    )


def test_capture_is_passive_unless_explicit():
    assert capture_mode("client: Studio B asked for a revision") == (
        "note",
        "client: Studio B asked for a revision",
    )
    assert capture_mode("idea: launch a referral loop") == (
        "idea",
        "launch a referral loop",
    )
    assert capture_mode("forge: build the calculator") == (
        "build",
        "build the calculator",
    )


def test_every_scheduled_kind_has_a_canonical_destination():
    assert {job["kind"] for job in SCHEDULE} <= set(SCHEDULE_KIND_ROUTES)
    assert {
        schedule_destination(job, ENABLED)
        for job in SCHEDULE
    } <= set(CANONICAL_CHANNELS)
    econ = next(job for job in SCHEDULE if job["kind"] == "econ_agenda")
    assert schedule_destination(econ, ENABLED) == "money"


def _category(cid, name, position=0):
    return {
        "id": cid,
        "type": 4,
        "name": name,
        "position": position,
        "permission_overwrites": [],
    }


def _channel(cid, name, parent_id):
    return {
        "id": cid,
        "type": 0,
        "name": name,
        "parent_id": parent_id,
        "position": 0,
        "topic": "",
        "permission_overwrites": [],
        "nsfw": False,
        "rate_limit_per_user": 0,
    }


def test_live_plan_archives_founder_only_and_preserves_people_and_plumbing():
    ids_data = {
        "guild": "guild",
        "categories": {
            "alfred_command": "cat-os",
            "archive": "cat-archive",
            "system": "cat-system",
            "dev_team": "cat-dev",
            "sales_team": "cat-sales",
            "course": "cat-course",
        },
        "channels": {
            "founder-command": "command-old",
            "personal-brief": "daily-old",
            "money": "money-old",
            "ideas-inbox": "capture-old",
            "maintenance-emergency": "alerts-old",
            "clients": "clients",
            "project-feed": "project-feed",
            "outbound": "outbound",
            "logs": "logs",
            "private-logs": "private-logs",
            "olivia-signals": "signals",
        },
    }
    live = [
        _category("cat-os", "🧠 alfred command", 2),
        _category("cat-archive", "🗄 archive", 14),
        _category("cat-system", "⚙️ system", 8),
        _category("cat-dev", "💻 dev team", 9),
        _category("cat-sales", "📞 sales team", 10),
        _category("cat-course", "🎓 course", 11),
        _category("cat-work", "💼 work", 3),
        _channel("command-old", "🧭-founder-command", "cat-os"),
        _channel("daily-old", "☀️-personal-brief", "cat-os"),
        _channel("money-old", "💵-money", "cat-work"),
        _channel("capture-old", "💡-ideas-inbox", "cat-work"),
        _channel("alerts-old", "maintenance-emergency", "cat-work"),
        _channel("clients", "clients", "cat-work"),
        _channel("project-feed", "project-feed", "cat-work"),
        _channel("outbound", "outbound", "cat-work"),
        _channel("logs", "logs", "cat-system"),
        _channel("private-logs", "private-logs", "cat-system"),
        _channel("signals", "olivia-signals", "cat-os"),
        _channel("dev-help", "dev-help", "cat-dev"),
        _channel("old-founder-room", "old-founder-room", "cat-work"),
        _channel("already-archived", "already-archived", "cat-archive"),
    ]

    plan = build_plan(ids_data, live)
    actions = {row["before"]["id"]: row for row in plan["actions"]}
    assert actions["old-founder-room"]["kind"] == "archive"
    assert actions["signals"]["kind"] == "plumbing"
    assert actions["signals"]["after"]["parent_id"] == "cat-system"
    for preserved in (
        "clients",
        "project-feed",
        "outbound",
        "logs",
        "private-logs",
        "dev-help",
        "already-archived",
    ):
        assert preserved not in actions
    for lane, channel_id in plan["survivors"].items():
        assert actions[channel_id]["kind"] == "survivor"
        assert actions[channel_id]["after"]["name"] == lane


def test_apply_activates_routes_only_after_canonical_config_is_ready(
    monkeypatch, tmp_path,
):
    calls = []
    saved = {}
    plan = {
        "actions": [],
        "survivors": {lane: f"{lane}-id" for lane in CANONICAL_CHANNELS},
        "os_category_id": "cat-os",
    }
    manifest_path = tmp_path / "manifest.json"
    manifest = {"created_webhook_ids": [], "status": "prepared"}
    ids_data = {"channels": {"founder-command": "command-id"}, "categories": {}}
    hooks = {"logs": "logs-url", "personal_brief": "old-daily-url"}

    monkeypatch.setattr(
        build_minimal_os,
        "ensure_lane_webhook",
        lambda lane, channel_id, current: (f"{lane}-url", ""),
    )
    monkeypatch.setattr(
        build_minimal_os,
        "save_json",
        lambda name, data: saved.__setitem__(name, data),
    )
    monkeypatch.setattr(
        build_minimal_os,
        "_atomic_write",
        lambda path, data: calls.append((path, dict(data))),
    )

    apply_plan(plan, manifest_path, manifest, ids_data, hooks)

    assert saved["dashboard_state.json"] == {}
    assert saved["ids.json"]["minimal_os"]["enabled"] is True
    assert saved["ids.json"]["channels"]["command"] == "command-id"
    assert saved["webhooks.json"]["personal_brief"] == "daily-url"
    assert saved["webhooks.json"]["maint_emergency"] == "alerts-url"
    assert calls[-1][1]["status"] == "applied"


def test_restore_round_trip_restores_discord_and_local_configs(
    monkeypatch, tmp_path,
):
    secret_path = tmp_path / "secret.json"
    manifest_path = tmp_path / "manifest.json"
    secret_path.write_text(json.dumps({
        "ids_json": {"legacy": "ids"},
        "webhooks_json": {"legacy": "hooks"},
        "dashboard_state_json": {"message_id": "old"},
    }), encoding="utf-8")
    manifest_path.write_text(json.dumps({
        "secret_backup_path": str(secret_path),
        "created_webhook_ids": ["new-hook"],
        "actions": [{
            "kind": "archive",
            "before": {
                "id": "old-room",
                "type": 0,
                "name": "old-room",
                "parent_id": "old-parent",
                "position": 2,
                "topic": "old topic",
                "permission_overwrites": [],
                "nsfw": False,
                "rate_limit_per_user": 0,
            },
            "after": {"parent_id": "archive"},
        }],
        "status": "applied",
    }), encoding="utf-8")
    api_calls = []
    saved = {}
    monkeypatch.setattr(
        build_minimal_os,
        "api",
        lambda method, path, **kwargs: api_calls.append((method, path, kwargs)),
    )
    monkeypatch.setattr(
        build_minimal_os,
        "save_json",
        lambda name, data: saved.__setitem__(name, data),
    )

    restore(str(manifest_path))

    assert api_calls[0][0:2] == ("PATCH", "/channels/old-room")
    assert ("DELETE", "/webhooks/new-hook") in [
        row[0:2] for row in api_calls
    ]
    assert saved == {
        "ids.json": {"legacy": "ids"},
        "webhooks.json": {"legacy": "hooks"},
        "dashboard_state.json": {"message_id": "old"},
    }
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["status"] == "restored"
