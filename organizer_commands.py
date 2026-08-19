"""Alfred Backbone — Discord slash commands, persistent approval buttons, and
scheduled-post builders for the 🛠️ backbone section.

Kept out of alfred_bot.py to stay lean (mirrors finance_commands). alfred_bot
imports this and calls `register(bot, helpers)` once.

The approval buttons are PERSISTENT across bot restarts: each button is a
discord.ui.DynamicItem whose custom_id encodes the action_id (bkbn:<verb>:<id>).
Registering the class with bot.add_dynamic_items(...) means a tap from Gav's
phone hours later — even after a restart — still resolves the right action and
executes it on the PC via the organizer executor.
"""

import sys
from datetime import date
from pathlib import Path

import discord
from discord import app_commands

from discord_lib import embed as gold_embed, load_json
from minimal_os_routes import is_enabled as minimal_os_enabled

# Make the organizer_agent package importable (vault root on path).
_VAULT = Path(__file__).parent.parent.parent
if str(_VAULT) not in sys.path:
    sys.path.insert(0, str(_VAULT))

from AGENTS.organizer_agent import (  # noqa: E402
    organizer_config as ocfg,
    action_queue,
    executor,
    worker,
    scheduler,
    continuity,
    sensors,
)

# Council bridge (same dir) — used to restart a downed agent from an emergency card.
try:
    import council
    import council_adapters
except Exception:  # noqa: BLE001
    council = None
    council_adapters = None

GOLD = 0xD4AF37
BLUE = 0x2F80ED
GREEN = 0x27AE60
RED = 0xE74C3C
AMBER = 0xEF9F27

# Helpers injected by register().
H = {}

VERB_STYLE = {
    "approve": discord.ButtonStyle.success,
    "reject": discord.ButtonStyle.danger,
    "details": discord.ButtonStyle.secondary,
    "snooze": discord.ButtonStyle.secondary,
}
VERB_EMOJI = {"approve": "✅", "reject": "❌", "details": "📋", "snooze": "⏰"}
VERB_LABEL = {"approve": "Approve", "reject": "Reject", "details": "Details", "snooze": "Snooze"}


# ── embeds ──

def _severity_color(action: dict) -> int:
    return RED if action.get("severity") == "emergency" else GOLD


def approval_embed(action: dict) -> dict:
    ops = action.get("ops", [])
    op_lines = []
    for op in ops[:10]:
        kind = op.get("kind")
        name = Path(op.get("src") or op.get("dst") or "").name or "—"
        op_lines.append(f"• `{kind}` {name}")
    more = "" if len(ops) <= 10 else f"\n…and {len(ops)-10} more"
    body = action.get("summary", "")
    fields = []
    if op_lines:
        fields.append({"name": "Will run on your PC", "value": "\n".join(op_lines) + more, "inline": False})
    fields.append({"name": "Action id", "value": f"`{action['action_id']}`", "inline": True})
    fields.append({"name": "Status", "value": action["status"], "inline": True})
    icon = "🚨" if action.get("severity") == "emergency" else "🛠️"
    return gold_embed(
        title=f"{icon} {action['title']}",
        description=body or "Tap ✅ to run this on your computer, ❌ to dismiss.",
        fields=fields,
        color=_severity_color(action),
        footer="Limitless · Backbone · approve from anywhere — runs on your PC",
        timestamp=True,
    )


def launchpad_embed(plan: dict, resume: str) -> dict:
    block_lines = []
    for b in plan["blocks"]:
        marker = "🎯" if b["kind"] == "focus" else "•"
        suffix = f" — {b['detail']}" if b["detail"] else ""
        block_lines.append(f"{marker} `{b['time']}` {b['label']}{suffix}")
    fields = [{"name": "🧭 Where you left off", "value": resume[:1024] or "—", "inline": False},
              {"name": "🗓️ Today's blocks", "value": "\n".join(block_lines)[:1024] or "—", "inline": False}]
    return gold_embed(
        title=f"🚀 Daily Launchpad — {plan['date']}",
        description="Your resume map + time-blocked day, built from your recent Claude & Codex work.",
        fields=fields, color=GOLD,
        footer="Limitless · Backbone · /schedule-day to rebuild", timestamp=True)


def organize_summary_embed(result: dict) -> dict:
    if result.get("skipped_quiet"):
        return gold_embed(title="🌙 Organize pass skipped", description="Quiet hours.", color=BLUE)
    desc = worker.summary_text(result)
    color = GREEN if not result.get("auto_failed") else AMBER
    return gold_embed(title="🗂️ Organize pass", description=desc, color=color, timestamp=True)


def queue_embed(actions: list) -> dict:
    if not actions:
        return gold_embed(title="🛠️ Backbone queue", description="Nothing pending. All clear.", color=BLUE)
    lines = []
    for a in actions[:15]:
        icon = "🚨" if a.get("severity") == "emergency" else "•"
        lines.append(f"{icon} `{a['action_id']}` {a['title']} — _{a['status']}_")
    return gold_embed(title=f"🛠️ Backbone queue — {len(actions)} open",
                      description="\n".join(lines), color=GOLD, timestamp=True)


# ── persistent approval buttons ──

class BackboneButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"bkbn:(?P<verb>approve|reject|details|snooze):(?P<aid>[0-9a-f]{8})",
):
    def __init__(self, verb: str, aid: str):
        self.verb = verb
        self.aid = aid
        super().__init__(
            discord.ui.Button(
                label=VERB_LABEL[verb],
                style=VERB_STYLE[verb],
                emoji=VERB_EMOJI[verb],
                custom_id=f"bkbn:{verb}:{aid}",
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["verb"], match["aid"])

    async def callback(self, interaction: discord.Interaction):
        await handle_action(interaction, self.verb, self.aid)


def approval_view(action_id: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for verb in ("approve", "reject", "details", "snooze"):
        view.add_item(BackboneButton(verb, action_id))
    return view


def _run_action_ops(action: dict) -> str:
    """Execute one approved action ON THE PC. Returns a human result string."""
    kind = action.get("kind")
    # Fleet restart: drive the Council instead of the file executor.
    if kind == "fleet_restart" and council and council_adapters:
        agent_key = (action.get("meta") or {}).get("agent")
        agent = council.get(agent_key) if agent_key else None
        if not agent:
            return f"Unknown agent: {agent_key}"
        ok, msg = council_adapters.start(agent)
        return msg
    # Default: file operations via the organizer executor (batch = this action,
    # so a single /undo reverses the whole approved batch).
    res = executor.apply_ops(action.get("ops", []), batch_id=action["action_id"])
    return "\n".join(res["lines"]) or "(no ops)"


async def handle_action(interaction: discord.Interaction, verb: str, aid: str):
    if not await H["require_founder"](interaction):
        return
    action = action_queue.get(aid)
    if not action:
        await interaction.response.send_message("This action is no longer available.", ephemeral=True)
        return

    if verb == "details":
        await interaction.response.send_message(
            embed=H["embed_dict"](approval_embed(action)), ephemeral=True)
        return

    if not action_queue.is_open(aid):
        await interaction.response.send_message(
            f"Already **{action['status']}** — nothing to do.", ephemeral=True)
        return

    if verb == "snooze":
        action_queue.resolve(aid, "snoozed", result="snoozed by Gav")
        await interaction.response.send_message("⏰ Snoozed — it'll resurface next pass.", ephemeral=True)
        return

    if verb == "reject":
        action_queue.resolve(aid, "rejected", result="rejected by Gav")
        done = H["embed_dict"](_resolved_embed(action_queue.get(aid), "❌ Rejected", RED))
        try:
            await interaction.response.edit_message(embed=done, view=None)
        except discord.InteractionResponded:
            await interaction.edit_original_response(embed=done, view=None)
        return

    # approve → run on the PC
    await interaction.response.defer()
    result = await H["run_blocking"](_run_action_ops, action)
    action_queue.resolve(aid, "done", result=result)
    final = action_queue.get(aid)
    done = H["embed_dict"](_resolved_embed(final, "✅ Done", GREEN, result))
    try:
        await interaction.edit_original_response(embed=done, view=None)
    except discord.HTTPException:
        await interaction.followup.send(embed=done, ephemeral=True)
    # log it
    await H["send_channel_embed"]("organize-log", _log_embed(final, result))


def _resolved_embed(action: dict, status_label: str, color: int, result: str = "") -> dict:
    desc = action.get("summary", "")
    if result:
        desc += f"\n\n```\n{result[:900]}\n```"
    return gold_embed(title=f"{status_label} — {action['title']}", description=desc,
                      color=color, footer="Limitless · Backbone · /undo to reverse", timestamp=True)


def _log_embed(action: dict, result: str) -> dict:
    return gold_embed(title=f"🗂️ {action['title']}",
                      description=f"`{action['action_id']}` approved.\n```\n{result[:900]}\n```",
                      color=GREEN, footer="Limitless · Backbone · organize-log", timestamp=True)


# ── scheduled-post builders (called from alfred_bot) ──

async def post_pending_cards(send_channel_embed, *, only_new: bool = True) -> int:
    """Post Discord cards for queued actions that don't have one yet. Routes
    cards silently in-place; true emergencies also get one gated #alerts ping."""
    actions = action_queue.list_unposted_open() if only_new else action_queue.list_open()
    posted = 0
    for a in actions:
        emergency = a.get("severity") == "emergency"
        channel = "maintenance-emergency" if emergency else "maintenance-queue"
        if emergency and minimal_os_enabled(load_json("ids.json")):
            await send_channel_embed(
                "alerts",
                approval_embed(a),
                view=approval_view(a["action_id"]),
                content="@here",
                notification_kind="system_down",
                severity="critical",
                event_id=f"backbone:{a['action_id']}",
            )
        else:
            await send_channel_embed(
                channel, approval_embed(a), view=approval_view(a["action_id"]))
            if emergency:
                await send_channel_embed(
                    "alerts",
                    approval_embed(a),
                    content="@here",
                    notification_kind="system_down",
                    severity="critical",
                    event_id=f"backbone:{a['action_id']}",
                )
        action_queue.mark_posted(a["action_id"])
        posted += 1
    return posted


async def post_organize_pass(send_channel_embed, run_blocking, *, force: bool = False) -> dict:
    """Run a T2 organize pass, post a summary to #organize-log, and post any new
    approval cards. The whole thing runs on the PC the bot lives on."""
    result = await run_blocking(worker.run_pass, force)
    await send_channel_embed("organize-log", organize_summary_embed(result))
    await post_pending_cards(send_channel_embed)
    return result


async def post_launchpad(send_channel_embed, run_blocking) -> dict:
    plan = await run_blocking(scheduler.run_and_save, 2, False)
    resume = await run_blocking(continuity.resume_text, None, 6)
    await send_channel_embed("daily-launchpad", launchpad_embed(plan, resume))
    return plan


# ── master-orchestrator: fleet self-heal ──

def fleet_status() -> list:
    """Per-agent {name, emoji, key, startable, running, tracked} from the Council."""
    if not council or not council_adapters:
        return []
    pids = council_adapters._state().get("pids", {})
    out = []
    for a in council.agents():
        if a.get("chair"):
            continue
        startable = "start_argv" in a
        out.append({
            "name": a["name"], "emoji": a["emoji"], "key": a["key"],
            "startable": startable,
            "running": council_adapters.running(a) if startable else None,
            "tracked": a["key"] in pids,
        })
    return out


def detect_crashes() -> list:
    """Agents the bot started whose process has since died = real crashes. Enqueue
    one emergency restart card each (deduped while open). Returns new actions."""
    if not council or not council_adapters:
        return []
    pids = council_adapters._state().get("pids", {})
    crashed = []
    for a in council.agents():
        if a.get("chair") or "start_argv" not in a:
            continue
        if a["key"] in pids and not council_adapters.running(a):
            action = action_queue.enqueue(
                title=f"{a['emoji']} {a['name']} crashed — restart?",
                ops=[],
                summary=f"**{a['name']}** was running and its process died. "
                        f"Approve to restart it on your PC.",
                severity="emergency",
                kind="fleet_restart",
                meta={"agent": a["key"]},
                dedupe_key=f"restart:{a['key']}",
            )
            crashed.append(action)
    return crashed


def fleet_status_embed(rows: list) -> dict:
    if not rows:
        return gold_embed(title="🛰️ Fleet status", description="Council bridge unavailable.", color=BLUE)
    lines = []
    for r in rows:
        if not r["startable"]:
            dot = "🔵 on-demand"
        elif r["running"]:
            dot = "🟢 running"
        elif r["tracked"]:
            dot = "🔴 CRASHED"
        else:
            dot = "⚪ stopped"
        lines.append(f"{r['emoji']} **{r['name']}** — {dot}")
    return gold_embed(title="🛰️ Agent fleet status",
                      description="\n".join(lines),
                      color=GOLD, footer="Limitless · Backbone · crashes auto-surface to #maintenance-emergency",
                      timestamp=True)


async def backbone_tick(send_channel_embed) -> int:
    """Periodic master-orchestrator beat: catch crashes, then post pending cards."""
    await H["run_blocking"](detect_crashes)
    return await post_pending_cards(send_channel_embed)


# ── registration ──

def register(bot, helpers):
    H.update(helpers)
    require_founder = helpers["require_founder"]
    run_blocking = helpers["run_blocking"]
    embed_dict = helpers["embed_dict"]
    send_channel_embed = helpers["send_channel_embed"]

    # Persistent buttons survive restarts.
    try:
        bot.add_dynamic_items(BackboneButton)
    except Exception:  # noqa: BLE001 — older discord.py; non-fatal
        pass

    @bot.tree.command(name="launchpad", description="Post the morning launchpad: where you left off + today's plan.")
    async def launchpad_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        await post_launchpad(send_channel_embed, run_blocking)
        await interaction.followup.send("Posted to #daily-launchpad.", ephemeral=True)

    @bot.tree.command(name="schedule-day", description="Rebuild today's time-blocked schedule from your recent work.")
    async def schedule_day_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        plan = await run_blocking(scheduler.run_and_save, 2, False)
        resume = await run_blocking(continuity.resume_text, None, 6)
        await interaction.followup.send(embed=embed_dict(launchpad_embed(plan, resume)), ephemeral=True)

    @bot.tree.command(name="organize-now", description="Run a Backbone organize pass now and post any approval cards.")
    async def organize_now_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        result = await post_organize_pass(send_channel_embed, run_blocking, force=True)
        await interaction.followup.send(embed=embed_dict(organize_summary_embed(result)), ephemeral=True)

    @bot.tree.command(name="queue", description="Show pending Backbone approval actions.")
    async def queue_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        actions = await run_blocking(action_queue.list_open)
        await interaction.followup.send(embed=embed_dict(queue_embed(actions)), ephemeral=True)

    @bot.tree.command(name="undo", description="Undo the last Backbone organize action (the whole batch).")
    async def undo_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        out = await run_blocking(executor.undo_last_batch)
        body = "\n".join(out["lines"][:25])
        if len(out["lines"]) > 25:
            body += f"\n…and {len(out['lines'])-25} more"
        await interaction.followup.send(
            embed=embed_dict(gold_embed(title=f"↩️ Undid {out['done']} change(s)",
                                        description=body or "Nothing to undo.", color=BLUE)),
            ephemeral=True)

    @bot.tree.command(name="fleet", description="Show the agent fleet status and surface any crashes.")
    async def fleet_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        rows = await run_blocking(fleet_status)
        crashed = await run_blocking(detect_crashes)
        if crashed:
            await post_pending_cards(send_channel_embed)
        note = f"\n\n🚨 {len(crashed)} crash(es) surfaced to #maintenance-emergency." if crashed else ""
        e = fleet_status_embed(rows)
        if note:
            e["description"] += note
        await interaction.followup.send(embed=embed_dict(e), ephemeral=True)

    @bot.tree.command(name="organizer-status", description="Show Backbone organizer status: findings, queue, last pass.")
    async def organizer_status_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        summary = await run_blocking(sensors.run_and_save, False)
        open_actions = await run_blocking(action_queue.list_open)
        by_type = ", ".join(f"{v} {k}" for k, v in summary["by_type"].items()) or "nothing"
        e = gold_embed(
            title="🛠️ Backbone status",
            description=(f"**Sensors:** {summary['count']} finding(s) — {by_type}\n"
                        f"**Queue:** {len(open_actions)} open approval(s)\n"
                        f"**Watched:** vault (auto-safe) + Downloads/Desktop (approval-gated)"),
            color=GOLD, footer="Limitless · Backbone", timestamp=True)
        await interaction.followup.send(embed=embed_dict(e), ephemeral=True)
