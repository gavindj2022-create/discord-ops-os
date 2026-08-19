"""Discord control surface for the Limitless outbound engine.

Everything here is staging-safe by default. Buttons can pause/resume the local
WF1 staging flag, but the real n8n activate/deactivate API is only called when
OUTBOUND_ENABLE_N8N_API=1 is set in the bot environment.
"""

import hashlib
import json
import os
import sys
import time
from pathlib import Path

import discord
from discord import app_commands

from discord_lib import embed as gold_embed
from discord_lib import load_json, post_webhook, syslog


HERE = Path(__file__).parent
GENTIC_BACKEND = Path(r"C:\Users\ninja\gentic-os\backend")
OUTBOUND_REPO = Path(r"C:\Users\ninja\limitless-outbound")
CONTROL_STATE_PATH = HERE / "outbound_control_state.json"
FEED_STATE_PATH = HERE / "outbound_feed_state.json"
REPLY_ACTIONS_PATH = HERE / "outbound_reply_actions.json"
LIVE_SEND_GATE_PATH = HERE / "outbound_live_send_gate.json"

N8N_BASE_URL = os.environ.get("LIMITLESS_N8N_URL", "https://example.app.n8n.cloud").rstrip("/")
GENTIC_DASHBOARD_URL = "http://127.0.0.1:7777/outbound"
N8N_WORKFLOWS_URL = f"{N8N_BASE_URL}/workflows"

GREEN = 0x27AE60
BLUE = 0x2F80ED
RED = 0xE74C3C
AMBER = 0xEF9F27

H = {}
_OUTBOUND = None

LIVE_SEND_SECRETS_CHECKLIST = [
    "Dedicated outbound Gmail OAuth is confirmed",
    "Google Sheet tracker ID is configured",
    "n8n API key is stored outside plaintext config",
    "WF1 cron/start-date is restored after test rows",
    "Human approval confirms live sending can begin",
]


def live_send_gate_complete(gate_path: Path = LIVE_SEND_GATE_PATH) -> bool:
    data = _json_load(gate_path, {})
    items = data.get("items") or {}
    if isinstance(items, dict):
        return all(items.get(item) is True for item in LIVE_SEND_SECRETS_CHECKLIST)
    if isinstance(items, list):
        return set(LIVE_SEND_SECRETS_CHECKLIST).issubset(set(items))
    return False


def _json_load(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def _json_save(path: Path, data):
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def _outbound_module():
    global _OUTBOUND
    if _OUTBOUND is not None:
        return _OUTBOUND
    if str(GENTIC_BACKEND) not in sys.path:
        sys.path.insert(0, str(GENTIC_BACKEND))
    from integrations import outbound as outbound_api  # noqa: E402
    _OUTBOUND = outbound_api
    return _OUTBOUND


def _outbound_config():
    try:
        return _outbound_module().load_config()
    except Exception:
        return {}


def tracker_url() -> str:
    cfg = _outbound_config()
    if cfg.get("tracker_url"):
        return cfg["tracker_url"]
    sheet_id = cfg.get("sheet_id") or os.environ.get("LIMITLESS_OUTBOUND_SHEET_ID")
    if sheet_id:
        return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
    return "https://docs.google.com/spreadsheets"


def workflow_links() -> list[tuple[str, str]]:
    cfg = _outbound_config()
    wf_ids = {
        "WF1 Sender": cfg.get("wf1_id"),
        "WF2 Reply Detector": cfg.get("wf2_id"),
        "WF3 Stripe Logger": cfg.get("wf3_id"),
    }
    return [
        (label, f"{N8N_BASE_URL}/workflow/{wf_id}" if wf_id else N8N_WORKFLOWS_URL)
        for label, wf_id in wf_ids.items()
    ]


def _link_lines() -> str:
    lines = [f"[GenTIC dashboard]({GENTIC_DASHBOARD_URL})", f"[Google Sheet tracker]({tracker_url()})"]
    lines.extend(f"[{label}]({url})" for label, url in workflow_links())
    return "\n".join(lines)


def _fmt_int(value) -> str:
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return "0"


def _fmt_money(value) -> str:
    try:
        return f"${float(value):,.0f}"
    except (TypeError, ValueError):
        return "$0"


def _sender_label(value) -> str:
    if value is True:
        return "resumed"
    if value is False:
        return "paused"
    return "unknown"


def _empty_stats(error=None):
    return {
        "configured": False,
        "error": error,
        "last_poll": None,
        "sender_active": _json_load(CONTROL_STATE_PATH, {}).get("wf1_staging_active"),
        "kpis": {
            "leads_total": 0,
            "contacted": 0,
            "sends_today": 0,
            "sends_total": 0,
            "replies": 0,
            "reply_rate": 0.0,
            "positive": 0,
            "pilots": 0,
            "paying": 0,
            "mrr": 0,
            "opted_out": 0,
        },
        "by_status": {},
        "daily_series": [],
        "touches": {"1": 0, "2": 0, "3": 0},
        "recent_sends": [],
        "recent_replies": [],
        "invoices": [],
    }


async def current_stats(track: str | None = None) -> dict:
    try:
        outbound = _outbound_module()
        try:
            await outbound.poll_tracker()
        except Exception as exc:
            syslog("outbound tracker poll failed; use /outbound-troubleshoot", "warn")
        if os.environ.get("OUTBOUND_ENABLE_N8N_API") == "1":
            try:
                await outbound.refresh_sender_state()
            except Exception as exc:
                syslog("outbound n8n state refresh failed; use /outbound-troubleshoot", "warn")
        stats = outbound.get_stats(track)
    except Exception as exc:
        stats = _empty_stats(str(exc))

    staging = _json_load(CONTROL_STATE_PATH, {}).get("wf1_staging_active")
    if os.environ.get("OUTBOUND_ENABLE_N8N_API") != "1" and staging is not None:
        stats["sender_active"] = bool(staging)
    return stats


def dashboard_embed(stats: dict) -> dict:
    k = stats.get("kpis", {})
    sender = _sender_label(stats.get("sender_active"))
    status_lines = "\n".join(
        f"`{name}` {count}" for name, count in sorted((stats.get("by_status") or {}).items())
    ) or "No tracker rows loaded yet."
    touches = stats.get("touches") or {}
    daily = stats.get("daily_series") or []
    latest_day = daily[-1] if daily else {}
    error = stats.get("error")
    description = (
        "DRY-RUN/STAGING control surface. Live sending stays gated until the "
        "5-item secrets checklist is complete.\n"
        f"Sender flag: `{sender}` | Last tracker poll: `{stats.get('last_poll') or 'not yet'}`"
    )
    if error:
        description += f"\nTracker note: `{error}`"
    return gold_embed(
        title="Outbound engine dashboard",
        description=description,
        fields=[
            {
                "name": "Leads + sending",
                "value": (
                    f"Leads **{_fmt_int(k.get('leads_total'))}** | Contacted **{_fmt_int(k.get('contacted'))}**\n"
                    f"Today **{_fmt_int(k.get('sends_today'))}** | Total sends **{_fmt_int(k.get('sends_total'))}**\n"
                    f"Touches: 1={touches.get('1', 0)} 2={touches.get('2', 0)} 3={touches.get('3', 0)}"
                ),
                "inline": False,
            },
            {
                "name": "Replies + pipeline",
                "value": (
                    f"Replies **{_fmt_int(k.get('replies'))}** | Rate **{k.get('reply_rate', 0)}%** | "
                    f"Positive **{_fmt_int(k.get('positive'))}**\n"
                    f"Pilots **{_fmt_int(k.get('pilots'))}** | Paying **{_fmt_int(k.get('paying'))}** | "
                    f"MRR **{_fmt_money(k.get('mrr'))}**"
                ),
                "inline": False,
            },
            {"name": "Status mix", "value": status_lines, "inline": False},
            {
                "name": "Daily stats",
                "value": (
                    f"{latest_day.get('date', 'No daily row')} | "
                    f"sends {latest_day.get('sends', 0)} | replies {latest_day.get('replies', 0)}"
                ),
                "inline": False,
            },
            {"name": "Live Links", "value": _link_lines(), "inline": False},
        ],
        color=GREEN if stats.get("configured") else AMBER,
        footer="Limitless - Outbound - staging",
        timestamp=True,
    )


def team_embed(data: dict) -> dict:
    agents = data.get("agents", [])
    lines = []
    for agent in agents:
        awaiting = int(agent.get("awaiting_review") or 0)
        tail = f" - {awaiting} awaiting review" if awaiting else ""
        lines.append(
            f"**{agent.get('name', 'Agent')}** - `{agent.get('status', 'unknown')}`{tail}\n"
            f"{agent.get('role', '')}\n"
            f"Last: {agent.get('last_action') or 'no heartbeat yet'}"
        )
    if data.get("awaiting_review_total"):
        lines.append(f"**{data['awaiting_review_total']} awaiting review** across the team.")
    return gold_embed(
        title=f"Outbound 6-agent team panel ({len(agents)} visible)",
        description="Heartbeats from agents/team_status.json merged with the static GenTIC manifest.",
        fields=[{"name": "Agents", "value": "\n\n".join(lines) or "No agents found.", "inline": False}],
        color=BLUE,
        footer="Limitless - Outbound agents",
        timestamp=True,
    )


def _review_status(row: dict) -> str:
    return (row.get("review_status") or row.get("status") or row.get("action") or "").strip().lower()


def awaiting_replies(stats: dict) -> list[dict]:
    closed = {"approved", "sent", "closed", "done", "replied", "handled", "archived"}
    pending = []
    for row in stats.get("recent_replies") or []:
        status = _review_status(row)
        if status and status in closed:
            continue
        pending.append(row)
    return pending


def reply_key(row: dict) -> str:
    explicit = row.get("reply_id") or row.get("id") or row.get("message_id")
    if explicit:
        return str(explicit)
    raw = "|".join(str(row.get(k, "")) for k in ("timestamp", "business", "email", "snippet"))
    return hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()[:12]


def replies_embed(stats: dict) -> dict:
    pending = awaiting_replies(stats)
    if not pending:
        return gold_embed(
            title="Replies awaiting human review",
            description="No WF2 replies are waiting for human review.",
            fields=[{"name": "Live Links", "value": _link_lines(), "inline": False}],
            color=GREEN,
            footer="Limitless - Outbound replies",
            timestamp=True,
        )
    fields = []
    for row in pending[:5]:
        fields.append(
            {
                "name": f"{row.get('business') or row.get('email') or 'Reply'} - {row.get('sentiment', 'unclassified')}",
                "value": (
                    f"`{reply_key(row)}` | {row.get('timestamp', '')}\n"
                    f"{row.get('email', '')}\n"
                    f"> {str(row.get('snippet', ''))[:300]}\n"
                    f"Draft: {str(row.get('draft_reply') or row.get('suggested_reply') or 'Gmail draft from WF2')[:250]}"
                ),
                "inline": False,
            }
        )
    return gold_embed(
        title=f"Replies awaiting human review ({len(pending)})",
        description=(
            "Approve, edit, or stage-send WF2 drafts. Use the dropdown to choose which reply the buttons target. "
            "Stage-send records the action only; it does not email prospects."
        ),
        fields=fields,
        color=AMBER,
        footer="Limitless - WF2 human approval gate",
        timestamp=True,
    )


def pipeline_embed(pipeline: dict) -> dict:
    fields = []
    for stage, rows in (pipeline.get("stages") or {}).items():
        lines = [
            f"{row.get('business') or row.get('email') or row.get('lead_id')} - touch {row.get('touch_stage') or '-'}"
            for row in rows[:8]
        ]
        fields.append({"name": f"{stage} ({len(rows)})", "value": "\n".join(lines) or "empty", "inline": False})
    return gold_embed(
        title="Outbound pipeline",
        description=f"Live pipeline snapshot from the Google Sheet tracker.\n{_link_lines()}",
        fields=fields or [{"name": "Pipeline", "value": "No pipeline rows loaded.", "inline": False}],
        color=BLUE,
        footer="Limitless - Outbound pipeline",
        timestamp=True,
    )


def _gate_checked_count(gate_path: Path = LIVE_SEND_GATE_PATH) -> int:
    data = _json_load(gate_path, {})
    items = data.get("items") or {}
    if isinstance(items, dict):
        return sum(1 for item in LIVE_SEND_SECRETS_CHECKLIST if items.get(item) is True)
    if isinstance(items, list):
        checked = set(items)
        return sum(1 for item in LIVE_SEND_SECRETS_CHECKLIST if item in checked)
    return 0


def _present_label(value) -> str:
    return "present" if value else "missing"


def diagnostics_embed(
    stats: dict | None = None,
    config: dict | None = None,
    gate_path: Path = LIVE_SEND_GATE_PATH,
    state_path: Path = CONTROL_STATE_PATH,
    api_enabled: bool | None = None,
) -> dict:
    stats = stats or _empty_stats()
    cfg = config if config is not None else _outbound_config()
    if api_enabled is None:
        api_enabled = os.environ.get("OUTBOUND_ENABLE_N8N_API") == "1"
    state = _json_load(state_path, {})
    gate_count = _gate_checked_count(gate_path)
    fields = [
        {
            "name": "Runtime",
            "value": (
                f"API toggles: `{'enabled' if api_enabled else 'disabled'}`\n"
                f"WF1 staging flag: `{_sender_label(state.get('wf1_staging_active'))}`\n"
                f"Live gate: `{gate_count}/{len(LIVE_SEND_SECRETS_CHECKLIST)}`\n"
                f"Tracker configured: `{'yes' if stats.get('configured') else 'no'}`"
            ),
            "inline": False,
        },
        {
            "name": "Config presence",
            "value": (
                f"Sheet ID: `{_present_label(cfg.get('sheet_id'))}`\n"
                f"Tracker URL: `{_present_label(cfg.get('tracker_url'))}`\n"
                f"n8n URL: `{_present_label(cfg.get('n8n_url') or N8N_BASE_URL)}`\n"
                f"n8n API key: `{_present_label(cfg.get('n8n_api_key') or os.environ.get('LIMITLESS_N8N_API_KEY'))}`\n"
                f"WF1 id: `{_present_label(cfg.get('wf1_id'))}`"
            ),
            "inline": False,
        },
        {
            "name": "Workarounds",
            "value": (
                "Use `/outbound-kill action:pause` to force the staging flag paused.\n"
                "Use **Open Tracker** to inspect or configure the Google Sheet.\n"
                "Keep `OUTBOUND_ENABLE_N8N_API=0` until the five-item live gate is complete.\n"
                "Use `/outbound` then **Troubleshoot** after config changes."
            ),
            "inline": False,
        },
        {"name": "Live Links", "value": _link_lines(), "inline": False},
    ]
    if stats.get("error"):
        fields.insert(1, {"name": "Tracker note", "value": f"`{stats['error']}`", "inline": False})
    return gold_embed(
        title="Outbound Troubleshooting",
        description="Discord-native checks and workarounds. Secrets are shown only as present/missing.",
        fields=fields,
        color=AMBER if stats.get("error") or not stats.get("configured") else GREEN,
        footer="Limitless - Outbound diagnostics",
        timestamp=True,
    )


def help_embed() -> dict:
    legend = (
        "**Pause / Resume sender** - flips the WF1 staging flag by default.\n"
        "**Troubleshoot** - runs config, tracker, gate, and workaround checks.\n"
        "**View Pipeline** - renders the tracker pipeline stages.\n"
        "**Open Tracker** - opens the Google Sheet tracker.\n"
        "**Approve / Edit / Send reply** - manages WF2 reply drafts in human-review mode."
    )
    flow = "Lead -> WF1 send -> reply -> WF2 -> human approve -> Stripe -> WF3"
    checklist = "\n".join(f"- {item}" for item in LIVE_SEND_SECRETS_CHECKLIST)
    return gold_embed(
        title="Outbound control surface - how it works",
        description=(
            f"`{flow}`\n\n"
            "This Discord lane controls staging and review. It does not enable live email sending by itself."
        ),
        fields=[
            {"name": "Button legend", "value": legend, "inline": False},
            {"name": "Live Links", "value": _link_lines(), "inline": False},
            {"name": "Live-send gate", "value": checklist, "inline": False},
        ],
        color=BLUE,
        footer="Limitless - Outbound help",
        timestamp=True,
    )


def sender_control_embed(result: dict) -> dict:
    color = GREEN if result.get("sender_active") else AMBER
    return gold_embed(
        title="WF1 sender control",
        description=result.get("message", "Sender flag updated."),
        fields=[{"name": "State", "value": f"`{_sender_label(result.get('sender_active'))}`", "inline": True}],
        color=color,
        footer="Limitless - Outbound staging flag",
        timestamp=True,
    )


def daily_summary_embed(stats: dict) -> dict:
    card = dashboard_embed(stats)
    card["title"] = "Daily outbound summary"
    return card


async def set_sender_active(
    active: bool,
    state_path: Path = CONTROL_STATE_PATH,
    gate_path: Path = LIVE_SEND_GATE_PATH,
    api_enabled: bool | None = None,
    outbound_api=None,
    log_error=None,
) -> dict:
    log_error = log_error or syslog
    if api_enabled is None:
        api_enabled = os.environ.get("OUTBOUND_ENABLE_N8N_API") == "1"
    if api_enabled:
        if active and not live_send_gate_complete(gate_path):
            current = _json_load(state_path, {}).get("wf1_staging_active", False)
            return {
                "sender_active": current,
                "dry_run": True,
                "blocked": True,
                "message": (
                    "WF1 resume blocked: the separate 5-item secrets checklist is not complete. "
                    "Live email sending remains disabled."
                ),
            }
        try:
            outbound = outbound_api or _outbound_module()
            result = await outbound.set_killswitch(bool(active))
        except Exception as exc:
            log_error("outbound n8n sender toggle failed; no state changed", "error")
            return {
                "sender_active": None,
                "dry_run": False,
                "error": str(exc),
                "message": "WF1 n8n flag not changed. Check outbound logs before retrying.",
            }
        if result.get("error"):
            log_error("outbound n8n sender toggle failed; no state changed", "error")
            return {
                "sender_active": None,
                "dry_run": False,
                "error": result["error"],
                "message": "WF1 n8n flag not changed. Use /outbound-troubleshoot before retrying.",
            }
        return {
            "sender_active": bool(result.get("sender_active")),
            "dry_run": False,
            "message": (
                f"WF1 n8n workflow is now `{_sender_label(result.get('sender_active'))}`. "
                "Live sending is still governed by the separate secrets checklist."
            ),
        }

    state = _json_load(state_path, {})
    state.update({"wf1_staging_active": bool(active), "updated": time.time()})
    _json_save(state_path, state)
    return {
        "sender_active": bool(active),
        "dry_run": True,
        "message": (
            f"WF1 staging flag is now `{_sender_label(active)}`. "
            "Live email sending remains disabled until the 5-item secrets checklist is complete."
        ),
    }


def record_reply_action(row: dict, action: str, note: str = "") -> dict:
    data = _json_load(REPLY_ACTIONS_PATH, {"replies": {}})
    key = reply_key(row)
    data.setdefault("replies", {})[key] = {
        "action": action,
        "note": note,
        "business": row.get("business"),
        "email": row.get("email"),
        "updated": time.time(),
    }
    _json_save(REPLY_ACTIONS_PATH, data)
    return data["replies"][key]


def _row_marker(row: dict) -> str:
    if not row:
        return ""
    raw = "|".join(str(row.get(k, "")) for k in sorted(row.keys()))
    return hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _feed_snapshot(stats: dict) -> dict:
    return {
        "send": _row_marker((stats.get("recent_sends") or [{}])[0]),
        "reply": _row_marker((stats.get("recent_replies") or [{}])[0]),
        "invoice": _row_marker((stats.get("invoices") or [{}])[0]),
        "by_status": stats.get("by_status") or {},
    }


def feed_events(previous: dict, stats: dict) -> list[dict]:
    if not previous:
        return []
    current = _feed_snapshot(stats)
    events = []
    latest_send = (stats.get("recent_sends") or [{}])[0]
    latest_reply = (stats.get("recent_replies") or [{}])[0]
    latest_invoice = (stats.get("invoices") or [{}])[0]
    if current["send"] and current["send"] != previous.get("send"):
        events.append(
            gold_embed(
                title="Outbound send batch",
                description=f"{latest_send.get('business') or 'New send'} - touch {latest_send.get('touch', '-')}",
                fields=[{"name": "Live Links", "value": _link_lines(), "inline": False}],
                color=BLUE,
                timestamp=True,
            )
        )
    if current["reply"] and current["reply"] != previous.get("reply"):
        events.append(
            gold_embed(
                title="Outbound reply received",
                description=f"{latest_reply.get('business') or latest_reply.get('email') or 'Reply'}\n{latest_reply.get('snippet', '')}",
                fields=[{"name": "Next", "value": "Run `/reply` or use the review buttons.", "inline": False}],
                color=AMBER,
                timestamp=True,
            )
        )
    if current["invoice"] and current["invoice"] != previous.get("invoice"):
        events.append(
            gold_embed(
                title="Stripe payment logged",
                description=(
                    f"{latest_invoice.get('client') or 'Client'} - "
                    f"{_fmt_money(latest_invoice.get('amount'))} - {latest_invoice.get('status', '')}"
                ),
                fields=[{"name": "Source", "value": "WF3 Stripe Logger", "inline": False}],
                color=GREEN,
                timestamp=True,
            )
        )
    if current["by_status"] != previous.get("by_status", {}):
        events.append(
            gold_embed(
                title="Outbound pipeline changed",
                description="\n".join(f"`{k}` {v}" for k, v in sorted(current["by_status"].items())) or "No status rows.",
                color=BLUE,
                timestamp=True,
            )
        )
    return events


async def post_outbound_feed_updates() -> list[dict]:
    stats = await current_stats()
    previous = _json_load(FEED_STATE_PATH, {})
    events = feed_events(previous, stats)
    _json_save(FEED_STATE_PATH, _feed_snapshot(stats))
    webhook_url = (load_json("webhooks.json") or {}).get("outbound")
    if webhook_url:
        for event in events:
            post_webhook(webhook_url, embeds=[event], wait=False)
    return events


async def post_daily_summary(send_channel_embed):
    stats = await current_stats()
    return await send_channel_embed("outbound", daily_summary_embed(stats), view=OutboundControlView(stats))


class OutboundLinksView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Button(label="Open Tracker", style=discord.ButtonStyle.link, url=tracker_url()))
        self.add_item(discord.ui.Button(label="GenTIC Dashboard", style=discord.ButtonStyle.link, url=GENTIC_DASHBOARD_URL))
        self.add_item(discord.ui.Button(label="n8n Workflows", style=discord.ButtonStyle.link, url=N8N_WORKFLOWS_URL))


class OutboundControlView(OutboundLinksView):
    def __init__(self, stats: dict | None = None):
        super().__init__()
        self.stats = stats or {}

    async def _set_sender(self, interaction: discord.Interaction, active: bool):
        if not await H["require_founder"](interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        result = await set_sender_active(active)
        await interaction.followup.send(result["message"], ephemeral=True)
        await H["send_channel_embed"]("outbound", sender_control_embed(result), view=OutboundControlView())

    @discord.ui.button(label="Pause sender", style=discord.ButtonStyle.danger, row=1)
    async def pause_sender(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._set_sender(interaction, False)

    @discord.ui.button(label="Resume sender", style=discord.ButtonStyle.success, row=1)
    async def resume_sender(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._set_sender(interaction, True)

    @discord.ui.button(label="View Pipeline", style=discord.ButtonStyle.primary, row=1)
    async def view_pipeline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await H["require_founder"](interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            outbound = _outbound_module()
            pipeline = outbound.get_pipeline()
        except Exception as exc:
            pipeline = {"stages": {}, "error": str(exc)}
        await interaction.followup.send(embed=H["embed_dict"](pipeline_embed(pipeline)), ephemeral=True)

    @discord.ui.button(label="Troubleshoot", style=discord.ButtonStyle.secondary, row=2)
    async def troubleshoot(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await H["require_founder"](interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        stats = await current_stats()
        await interaction.followup.send(embed=H["embed_dict"](diagnostics_embed(stats)), ephemeral=True)


class ReplyEditModal(discord.ui.Modal, title="Edit outbound reply draft"):
    draft = discord.ui.TextInput(
        label="Reply draft",
        style=discord.TextStyle.paragraph,
        max_length=1800,
    )

    def __init__(self, row: dict):
        super().__init__()
        self.row = row
        self.draft.default = str(row.get("draft_reply") or row.get("suggested_reply") or "")

    async def on_submit(self, interaction: discord.Interaction):
        if not await H["require_founder"](interaction):
            return
        record_reply_action(self.row, "edited", str(self.draft))
        await interaction.response.send_message("Edited WF2 draft saved to the local staging log.", ephemeral=True)


class ReplySelect(discord.ui.Select):
    def __init__(self, rows: list[dict]):
        options = []
        for row in rows[:5]:
            label = str(row.get("business") or row.get("email") or "Reply")[:100]
            description = str(row.get("snippet") or row.get("sentiment") or "")[:100]
            options.append(discord.SelectOption(label=label, value=reply_key(row), description=description))
        super().__init__(placeholder="Choose reply for the buttons", options=options, row=0)

    async def callback(self, interaction: discord.Interaction):
        if not await H["require_founder"](interaction):
            return
        self.view.selected_key = self.values[0]
        row = self.view.selected_row()
        await interaction.response.send_message(
            f"Selected reply `{reply_key(row)}` for **{row.get('business') or row.get('email') or 'reply'}**.",
            ephemeral=True,
        )


class ReplyQueueView(discord.ui.View):
    def __init__(self, rows: list[dict]):
        super().__init__(timeout=None)
        self.rows = rows[:5]
        self.selected_key = reply_key(self.rows[0]) if len(self.rows) == 1 else ""
        if len(self.rows) > 1:
            self.add_item(ReplySelect(self.rows))

    def selected_row(self) -> dict:
        for row in self.rows:
            if reply_key(row) == self.selected_key:
                return row
        return {}

    @discord.ui.button(label="Approve", style=discord.ButtonStyle.success, row=1)
    async def approve_reply(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await H["require_founder"](interaction):
            return
        row = self.selected_row()
        if not row:
            await interaction.response.send_message("Choose a reply from the dropdown first.", ephemeral=True)
            return
        record_reply_action(row, "approved")
        await interaction.response.send_message(
            f"Reply draft approved in staging for **{row.get('business') or row.get('email') or 'reply'}**.",
            ephemeral=True,
        )

    @discord.ui.button(label="Edit", style=discord.ButtonStyle.secondary, row=1)
    async def edit_reply(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await H["require_founder"](interaction):
            return
        row = self.selected_row()
        if not row:
            await interaction.response.send_message("Choose a reply from the dropdown first.", ephemeral=True)
            return
        await interaction.response.send_modal(ReplyEditModal(row))

    @discord.ui.button(label="Send reply", style=discord.ButtonStyle.primary, row=1)
    async def send_reply(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await H["require_founder"](interaction):
            return
        row = self.selected_row()
        if not row:
            await interaction.response.send_message("Choose a reply from the dropdown first.", ephemeral=True)
            return
        record_reply_action(row, "send_staged")
        await interaction.response.send_message(
            f"Send reply staged only for **{row.get('business') or row.get('email') or 'reply'}**. "
            "No outbound email was sent from Discord.",
            ephemeral=True,
        )


OutboundReplyView = ReplyQueueView


def register(bot, helpers):
    H.update(helpers)
    require_founder = helpers["require_founder"]
    embed_dict = helpers["embed_dict"]
    send_channel_embed = helpers["send_channel_embed"]

    @bot.tree.command(name="outbound", description="Show the outbound engine dashboard.")
    async def outbound_command(interaction: discord.Interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        stats = await current_stats()
        await interaction.followup.send(embed=embed_dict(dashboard_embed(stats)), view=OutboundControlView(stats), ephemeral=True)

    @bot.tree.command(name="outbound-status", description="Show outbound agent-team heartbeats.")
    async def outbound_status_command(interaction: discord.Interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            agents = _outbound_module().get_agents()
        except Exception as exc:
            agents = {"agents": [], "awaiting_review_total": 0, "error": str(exc)}
        await interaction.followup.send(embed=embed_dict(team_embed(agents)), ephemeral=True)

    @bot.tree.command(name="outbound-kill", description="Pause, resume, or toggle the WF1 sender staging flag.")
    @app_commands.describe(action="pause, resume, or toggle")
    @app_commands.choices(action=[
        app_commands.Choice(name="toggle", value="toggle"),
        app_commands.Choice(name="pause", value="pause"),
        app_commands.Choice(name="resume", value="resume"),
    ])
    async def outbound_kill_command(interaction: discord.Interaction, action: app_commands.Choice[str] = None):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        mode = action.value if action else "pause"
        if mode == "pause":
            active = False
        elif mode == "resume":
            active = True
        else:
            active = not bool(_json_load(CONTROL_STATE_PATH, {}).get("wf1_staging_active", False))
        result = await set_sender_active(active)
        await interaction.followup.send(result["message"], ephemeral=True)
        await send_channel_embed("outbound", sender_control_embed(result), view=OutboundControlView())

    @bot.tree.command(name="reply", description="List WF2 replies awaiting human review.")
    async def reply_command(interaction: discord.Interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        stats = await current_stats()
        pending = awaiting_replies(stats)
        view = ReplyQueueView(pending) if pending else OutboundControlView(stats)
        await interaction.followup.send(embed=embed_dict(replies_embed(stats)), view=view, ephemeral=True)

    @bot.tree.command(name="outbound-help", description="Post/pin the outbound control legend and live links.")
    async def outbound_help_command(interaction: discord.Interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        sent = await send_channel_embed("outbound", help_embed(), view=OutboundControlView())
        if sent:
            try:
                await sent.pin(reason="Outbound control legend")
            except Exception as exc:
                syslog(f"could not pin outbound help: {exc}", "warn")
        await interaction.followup.send("Outbound help and live links posted to #outbound.", ephemeral=True)

    @bot.tree.command(name="outbound-troubleshoot", description="Run outbound config and staging diagnostics.")
    async def outbound_troubleshoot_command(interaction: discord.Interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        stats = await current_stats()
        await interaction.followup.send(embed=embed_dict(diagnostics_embed(stats)), view=OutboundControlView(stats), ephemeral=True)
