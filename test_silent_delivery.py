"""Regression tests for Discord push-suppression on automated posts."""

import json
from unittest.mock import patch

import discord_lib


class FakeResponse:
    status_code = 200
    text = '{"id":"123"}'

    @staticmethod
    def json():
        return {"id": "123"}


def test_routine_webhook_post_sets_discord_silent_flag():
    captured = {}

    def fake_request(method, url, **kwargs):
        captured.update(kwargs["json"])
        return FakeResponse()

    with (
        patch.object(
            discord_lib,
            "_notification_decision",
            return_value=({"channel": "money"}, None, False),
        ),
        patch.object(discord_lib, "_request", side_effect=fake_request),
    ):
        discord_lib.post_webhook("https://example.invalid/webhook", embeds=[{"title": "News"}])

    assert captured["flags"] == discord_lib.SUPPRESS_NOTIFICATIONS_FLAG
    assert captured["allowed_mentions"]["parse"] == []


def test_critical_alert_does_not_set_silent_flag():
    captured = {}

    def fake_request(method, url, **kwargs):
        captured.update(kwargs["json"])
        return FakeResponse()

    with (
        patch.object(
            discord_lib,
            "_notification_decision",
            return_value=({"channel": "alerts"}, "@here", True),
        ),
        patch.object(discord_lib, "_request", side_effect=fake_request),
        patch("notify_gate.record_ping"),
    ):
        discord_lib.post_webhook(
            "https://example.invalid/webhook",
            content="@here",
            notification_kind="system_down",
            severity="critical",
        )

    assert "flags" not in captured
    assert captured["allowed_mentions"]["parse"] == ["everyone"]


def test_routine_webhook_file_sets_discord_silent_flag(tmp_path):
    captured = {}
    upload = tmp_path / "dashboard.html"
    upload.write_text("<h1>Dashboard</h1>", encoding="utf-8")

    def fake_post(url, **kwargs):
        captured.update(json.loads(kwargs["data"]["payload_json"]))
        return FakeResponse()

    with (
        patch.object(
            discord_lib,
            "_notification_decision",
            return_value=({"channel": "money"}, None, False),
        ),
        patch.object(discord_lib.requests, "post", side_effect=fake_post),
    ):
        discord_lib.post_webhook_file("https://example.invalid/webhook", upload)

    assert captured["flags"] == discord_lib.SUPPRESS_NOTIFICATIONS_FLAG
    assert captured["allowed_mentions"]["parse"] == []


def test_bot_channel_send_uses_same_silent_policy():
    source = (discord_lib.HERE / "alfred_bot.py").read_text(encoding="utf-8")
    assert "silent=not allow_mentions" in source
