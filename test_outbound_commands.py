import asyncio
import importlib
import json
from datetime import datetime
from pathlib import Path


HERE = Path(__file__).parent
BOT_FILE = HERE / "alfred_bot.py"
COMMAND_FILE = HERE / "outbound_commands.py"


SAMPLE_STATS = {
    "configured": True,
    "error": None,
    "last_poll": "2026-06-17T10:00:00",
    "sender_active": False,
    "kpis": {
        "leads_total": 42,
        "contacted": 12,
        "sends_today": 3,
        "sends_total": 19,
        "replies": 2,
        "reply_rate": 16.7,
        "positive": 1,
        "pilots": 1,
        "paying": 1,
        "mrr": 147,
        "opted_out": 0,
    },
    "by_status": {
        "queued": 30,
        "in_sequence": 10,
        "replied": 2,
        "pilot": 1,
        "paying": 1,
    },
    "daily_series": [
        {"date": "2026-06-17", "sends": 3, "replies": 1},
    ],
    "touches": {"1": 10, "2": 6, "3": 3},
    "recent_sends": [
        {"timestamp": "2026-06-17T09:10:00", "business": "Acme Dental", "touch": "1"},
    ],
    "recent_replies": [
        {
            "timestamp": "2026-06-17T09:45:00",
            "business": "StudioBee",
            "email": "founder@example.com",
            "sentiment": "positive",
            "snippet": "Interested. What does setup look like?",
            "draft_reply": "Happy to walk you through it.",
            "review_status": "needs_review",
        },
        {
            "timestamp": "2026-06-17T08:30:00",
            "business": "Closed Lead",
            "email": "closed@example.com",
            "sentiment": "positive",
            "snippet": "Already handled.",
            "review_status": "sent",
        },
    ],
    "invoices": [
        {"date": "2026-06-17", "client": "Pilot Shop", "amount": "147", "status": "paid"},
    ],
}


def test_dashboard_embed_surfaces_stats_and_live_links():
    outbound_commands = importlib.import_module("outbound_commands")

    card = outbound_commands.dashboard_embed(SAMPLE_STATS)
    text = f"{card.get('title', '')}\n{card.get('description', '')}\n{card.get('fields', '')}"

    assert "Outbound" in card["title"]
    assert "DRY-RUN" in text
    assert "42" in text
    assert "16.7%" in text
    assert "http://127.0.0.1:7777/outbound" in text
    assert "https://example.app.n8n.cloud" in text


def test_team_embed_renders_all_six_agent_heartbeats():
    outbound_commands = importlib.import_module("outbound_commands")

    agents = {
        "agents": [
            {"name": f"Agent {idx}", "role": "role", "status": "idle", "last_action": "ok"}
            for idx in range(1, 7)
        ],
        "awaiting_review_total": 2,
    }
    card = outbound_commands.team_embed(agents)
    body = "\n".join(field["value"] for field in card["fields"])

    assert "6-agent" in card["title"]
    assert body.count("Agent ") == 6
    assert "awaiting review" in body.lower()


def test_reply_embed_lists_only_human_review_replies():
    outbound_commands = importlib.import_module("outbound_commands")

    pending = outbound_commands.awaiting_replies(SAMPLE_STATS)
    card = outbound_commands.replies_embed(SAMPLE_STATS)
    text = f"{card.get('description', '')}\n{card.get('fields', '')}"

    assert [row["business"] for row in pending] == ["StudioBee"]
    assert "human review" in card["title"].lower()
    assert "StudioBee" in text
    assert "Closed Lead" not in text


def test_sender_toggle_is_staging_only_without_explicit_api_flag(tmp_path):
    outbound_commands = importlib.import_module("outbound_commands")
    state_path = tmp_path / "outbound_control_state.json"

    paused = asyncio.run(
        outbound_commands.set_sender_active(False, state_path=state_path, api_enabled=False)
    )
    resumed = asyncio.run(
        outbound_commands.set_sender_active(True, state_path=state_path, api_enabled=False)
    )

    assert paused["sender_active"] is False
    assert paused["dry_run"] is True
    assert resumed["sender_active"] is True
    assert resumed["dry_run"] is True
    assert "live email sending remains disabled" in resumed["message"].lower()


def test_sender_resume_with_api_is_blocked_until_live_gate_complete(tmp_path):
    outbound_commands = importlib.import_module("outbound_commands")

    class FakeOutbound:
        def __init__(self):
            self.calls = []

        async def set_killswitch(self, active):
            self.calls.append(active)
            return {"sender_active": active}

    fake = FakeOutbound()
    result = asyncio.run(
        outbound_commands.set_sender_active(
            True,
            state_path=tmp_path / "state.json",
            gate_path=tmp_path / "gate.json",
            api_enabled=True,
            outbound_api=fake,
        )
    )

    assert fake.calls == []
    assert result["blocked"] is True
    assert result["dry_run"] is True
    assert "5-item secrets checklist" in result["message"]


def test_sender_resume_ignores_bare_complete_flag_without_checklist_items(tmp_path):
    outbound_commands = importlib.import_module("outbound_commands")

    class FakeOutbound:
        def __init__(self):
            self.calls = []

        async def set_killswitch(self, active):
            self.calls.append(active)
            return {"sender_active": active}

    gate_path = tmp_path / "gate.json"
    gate_path.write_text('{"complete": true}', encoding="utf-8")
    fake = FakeOutbound()

    result = asyncio.run(
        outbound_commands.set_sender_active(
            True,
            state_path=tmp_path / "state.json",
            gate_path=gate_path,
            api_enabled=True,
            outbound_api=fake,
        )
    )

    assert result["blocked"] is True
    assert fake.calls == []


def test_sender_resume_calls_api_after_all_gate_items_are_checked(tmp_path):
    outbound_commands = importlib.import_module("outbound_commands")

    class FakeOutbound:
        def __init__(self):
            self.calls = []

        async def set_killswitch(self, active):
            self.calls.append(active)
            return {"sender_active": active}

    gate_path = tmp_path / "gate.json"
    gate_path.write_text(
        json.dumps({"items": {item: True for item in outbound_commands.LIVE_SEND_SECRETS_CHECKLIST}}),
        encoding="utf-8",
    )
    fake = FakeOutbound()

    result = asyncio.run(
        outbound_commands.set_sender_active(
            True,
            state_path=tmp_path / "state.json",
            gate_path=gate_path,
            api_enabled=True,
            outbound_api=fake,
        )
    )

    assert result["sender_active"] is True
    assert result["dry_run"] is False
    assert fake.calls == [True]


def test_sender_api_failure_returns_safe_error(tmp_path):
    outbound_commands = importlib.import_module("outbound_commands")

    class BrokenOutbound:
        async def set_killswitch(self, active):
            raise RuntimeError("n8n down")

    result = asyncio.run(
        outbound_commands.set_sender_active(
            False,
            state_path=tmp_path / "state.json",
            api_enabled=True,
            outbound_api=BrokenOutbound(),
            log_error=lambda message, level="info": None,
        )
    )

    assert result["sender_active"] is None
    assert result["error"] == "n8n down"
    assert "not changed" in result["message"].lower()
    assert "n8n down" not in result["message"]


def test_sender_api_failure_logs_generic_discord_message(tmp_path):
    outbound_commands = importlib.import_module("outbound_commands")
    messages = []

    class BrokenOutbound:
        async def set_killswitch(self, active):
            raise RuntimeError("secret transport detail")

    result = asyncio.run(
        outbound_commands.set_sender_active(
            False,
            state_path=tmp_path / "state.json",
            api_enabled=True,
            outbound_api=BrokenOutbound(),
            log_error=lambda message, level="info": messages.append((level, message)),
        )
    )

    assert result["error"] == "secret transport detail"
    assert messages == [("error", "outbound n8n sender toggle failed; no state changed")]


def test_diagnostics_embed_surfaces_workarounds_without_secrets(tmp_path):
    outbound_commands = importlib.import_module("outbound_commands")
    gate_path = tmp_path / "gate.json"
    gate_path.write_text(
        json.dumps({"items": {outbound_commands.LIVE_SEND_SECRETS_CHECKLIST[0]: True}}),
        encoding="utf-8",
    )

    card = outbound_commands.diagnostics_embed(
        SAMPLE_STATS,
        config={"sheet_id": "sheet-secret-id", "n8n_url": "https://example.app.n8n.cloud", "n8n_api_key": "raw-secret"},
        gate_path=gate_path,
        state_path=tmp_path / "state.json",
        api_enabled=False,
    )
    text = json.dumps(card)

    assert "Troubleshooting" in card["title"]
    assert "API toggles: `disabled`" in text
    assert "Live gate: `1/5`" in text
    assert "Use `/outbound-kill action:pause`" in text
    assert "sheet-secret-id" not in text
    assert "raw-secret" not in text


def test_reply_queue_view_can_target_each_pending_reply():
    outbound_commands = importlib.import_module("outbound_commands")
    stats = dict(SAMPLE_STATS)
    stats["recent_replies"] = [
        {
            "timestamp": "2026-06-17T10:00:00",
            "business": "First Lead",
            "email": "first@example.com",
            "snippet": "First",
            "review_status": "needs_review",
        },
        {
            "timestamp": "2026-06-17T10:05:00",
            "business": "Second Lead",
            "email": "second@example.com",
            "snippet": "Second",
            "review_status": "needs_review",
        },
    ]

    rows = outbound_commands.awaiting_replies(stats)

    async def build_view():
        return outbound_commands.ReplyQueueView(rows)

    view = asyncio.run(build_view())
    assert view.selected_row() == {}

    view.selected_key = outbound_commands.reply_key(rows[1])
    assert view.selected_row()["business"] == "Second Lead"


def test_outbound_slash_commands_are_registered_in_module_source():
    text = COMMAND_FILE.read_text(encoding="utf-8")
    for command in ("outbound", "outbound-status", "outbound-kill", "reply", "outbound-help", "outbound-troubleshoot"):
        assert f'@bot.tree.command(name="{command}"' in text
    assert 'mode = action.value if action else "pause"' in text
    assert 'label="Troubleshoot"' in text


def test_bot_wires_outbound_module_and_scheduler_handler():
    text = BOT_FILE.read_text(encoding="utf-8")

    assert "import outbound_commands" in text
    assert "outbound_commands.register(bot" in text
    assert 'kind == "outbound_daily_summary"' in text
    assert "post_outbound_feed_updates" in text
    assert "OUTBOUND_POST_TROUBLESHOOT_ON_READY" in text
    assert "diagnostics_embed" in text


def test_daily_outbound_summary_is_scheduled():
    scheduler = importlib.import_module("founder_scheduler")

    job = next(item for item in scheduler.SCHEDULE if item["id"] == "daily_outbound_summary")
    due = scheduler.due_jobs(
        now=datetime(2026, 6, 17, 17, 30),
        last_run={},
        schedule=[job],
    )

    assert job["channel"] == "outbound"
    assert job["kind"] == "outbound_daily_summary"
    assert due == [job]
    assert "Daily outbound summary" in scheduler.schedule_summary()


def test_structure_exposes_outbound_control_commands_and_reserved_webhook():
    structure = importlib.import_module("discord_structure")

    command_names = {command["name"] for command in structure.APPLICATION_COMMANDS}
    for command in ("outbound", "outbound-status", "outbound-kill", "reply", "outbound-help", "outbound-troubleshoot"):
        assert command in command_names

    outbound_channel = next(channel for channel in structure.OPERATING_HUB_CHANNELS if channel["key"] == "outbound")
    assert outbound_channel["webhook_key"] == "outbound"
