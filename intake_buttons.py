"""Limitless Discord OS — Build Intake cards & routing buttons ("The Forge").

The Discord surface for ``intake_pipeline``. Persistent DynamicItem buttons
(custom_id template ``intk:<verb>:<order_id>``) survive bot restarts exactly
like MissionButton / BackboneButton, and every tap is founder-gated at the
handler.

Card lifecycle:
  • Intake Card   (project deciphered) → [🧠 Claude][⚡ Codex][☁️ Codex Cloud]
                                          [✏️ Refine][📝 Keep as Note][✖️ Cancel]
  • Plan Card     (planner finished)   → [✅ Approve & Build][♻️ Re-plan][✖️ Cancel]
  • Paused Card   (build hit a credit  → [▶️ Resume][✖️ Cancel]
                   / quota wall)

All AI work is dispatched through ``bridge_commands.enqueue_and_run`` and the
results flow back here via ``on_job_result`` (called from
``bridge_commands.dispatch_job``).
"""

import discord
from discord import app_commands

import intake_pipeline
import bridge_commands
from discord_lib import embed as _embed, load_json, save_json, syslog
from minimal_os_routes import is_enabled as minimal_os_enabled

GOLD = 0xD4AF37
BLUE = 0x2F80ED
GREEN = 0x27AE60
RED = 0xE74C3C
AMBER = 0xEF9F27
GREY = 0x95A5A6

# Injected by register(): is_founder, run_blocking, send_channel_embed,
# embed_dict, bot.
H = {}

_VERB_STYLE = {
    "claude": (discord.ButtonStyle.primary, "Claude (Alfred)", "🧠"),
    "codex": (discord.ButtonStyle.primary, "Codex", "⚡"),
    "codexcloud": (discord.ButtonStyle.primary, "Codex Cloud", "☁️"),
    "refine": (discord.ButtonStyle.secondary, "Refine", "✏️"),
    "note": (discord.ButtonStyle.secondary, "Keep as Note", "📝"),
    "approve": (discord.ButtonStyle.success, "Approve & Build", "✅"),
    "replan": (discord.ButtonStyle.secondary, "Re-plan", "♻️"),
    "resume": (discord.ButtonStyle.success, "Resume", "▶️"),
    "cancel": (discord.ButtonStyle.secondary, "Cancel", "✖️"),
}


# ── persistent buttons ──

class IntakeButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"intk:(?P<verb>claude|codex|codexcloud|refine|note|approve|replan|resume|cancel):(?P<oid>[a-z0-9-]+)",
):
    def __init__(self, verb: str, oid: str):
        self.verb = verb
        self.oid = oid
        style, label, emoji = _VERB_STYLE.get(
            verb, (discord.ButtonStyle.secondary, verb, "•"))
        super().__init__(discord.ui.Button(
            label=label[:80], style=style, emoji=emoji,
            custom_id=f"intk:{verb}:{oid}"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["verb"], match["oid"])

    async def callback(self, interaction: discord.Interaction):
        await handle_intake(interaction, self.verb, self.oid)


def _view(oid: str, verbs: list[str]) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for verb in verbs:
        view.add_item(IntakeButton(verb, oid))
    return view


# ── refine modal ──

class RefineModal(discord.ui.Modal):
    """Add clarifications to an order; optionally re-run the planner."""

    answer = discord.ui.TextInput(
        label="Clarifications / changes",
        style=discord.TextStyle.paragraph,
        placeholder="Anything to sharpen this before/while it's built…",
        max_length=1500,
        required=True,
    )

    def __init__(self, oid: str, mode: str):
        super().__init__(title="Refine this build")
        self.oid = oid
        self.mode = mode  # "route" (before builder pick) or "plan" (re-plan)

    async def on_submit(self, interaction: discord.Interaction):
        run_blocking = H["run_blocking"]
        await run_blocking(intake_pipeline.add_answers, self.oid, str(self.answer))
        if self.mode == "plan":
            order = await run_blocking(intake_pipeline.get_order, self.oid)
            if order and order.get("assigned_provider"):
                job = await bridge_commands.enqueue_and_run(
                    **intake_pipeline.planning_job_kwargs(order))
                await run_blocking(intake_pipeline.attach_job,
                                   self.oid, job["job_id"], "plan")
                await interaction.response.send_message(
                    "♻️ Noted — re-planning with your changes. New plan card incoming.",
                    ephemeral=True)
                return
        await interaction.response.send_message(
            "✏️ Added your notes. Tap a builder when you're ready.", ephemeral=True)


# ── cards ──

def _questions_text(order: dict) -> str:
    qs = order.get("interview_questions") or []
    if not qs:
        return "_(none — looks self-explanatory)_"
    return "\n".join(f"**{i}.** {q}" for i, q in enumerate(qs, 1))


def intake_card(order: dict) -> tuple[dict, discord.ui.View]:
    conf = order.get("confidence")
    conf_txt = f" · confidence {int(conf * 100)}%" if isinstance(conf, (int, float)) else ""
    rec = order.get("recommended_builder") or "claude"
    fields = [
        {"name": "Interview questions", "value": _questions_text(order)[:1024], "inline": False},
        {"name": "Recommended builder", "value": f"`{rec}`", "inline": True},
        {"name": "Order", "value": f"`{order['id']}`", "inline": True},
    ]
    if order.get("brief_path"):
        fields.append({"name": "Full brief", "value": f"`{order['brief_path']}`", "inline": False})
    e = _embed(
        title=f"🧠 Project detected — {order.get('title')}",
        description=(f"{order.get('summary') or 'Deciphered from your drop.'}{conf_txt}\n\n"
                     "**Pick who builds it** (it'll plan first, then wait for your OK), "
                     "refine it, or keep it as a note."),
        fields=fields, color=GOLD, footer="Limitless · The Forge", timestamp=True)
    view = _view(order["id"], ["claude", "codex", "codexcloud", "refine", "note", "cancel"])
    return e, view


def uncertain_card(order: dict) -> tuple[dict, discord.ui.View]:
    e = _embed(
        title=f"❓ Note or project? — {order.get('title')}",
        description=(f"{order.get('summary') or ''}\n\nI wasn't sure. Pick a builder "
                     "to treat it as a project, or keep it as a note."),
        color=AMBER, footer="Limitless · The Forge", timestamp=True)
    view = _view(order["id"], ["claude", "codex", "note", "cancel"])
    return e, view


def note_filed_embed(order: dict) -> dict:
    return _embed(
        title="📝 Filed as a note",
        description=(f"“{order.get('title')}” looked like a note, so I saved it to your "
                     "Obsidian brain (Inbox/Build Intake/Filed Notes.md) instead of "
                     "spinning up a build. Tap nothing — it's done."),
        color=GREY, footer=f"Limitless · The Forge · {order['id']}", timestamp=True)


def could_not_read_embed(order: dict) -> dict:
    return _embed(
        title="⚠️ Couldn't read that clearly",
        description=(f"I saved the drop (`{order['id']}`) but couldn't decipher a clean "
                     "verdict. Try a sharper photo, or add a line of text describing it."),
        color=RED, footer="Limitless · The Forge", timestamp=True)


def plan_card(order: dict) -> tuple[dict, discord.ui.View]:
    summary = (order.get("result_summary") or "").strip() or "Plan written to the vault."
    e = _embed(
        title=f"🛠️ Plan ready — {order.get('title')}",
        description=f"```\n{summary[-1400:]}\n```",
        fields=[
            {"name": "Builder", "value": f"`{order.get('assigned_provider')}`", "inline": True},
            {"name": "Plan file", "value": f"`{order.get('plan_path')}`", "inline": False},
        ],
        color=BLUE, footer="Limitless · The Forge · approve to build autonomously",
        timestamp=True)
    view = _view(order["id"], ["approve", "replan", "cancel"])
    return e, view


def paused_card(order: dict) -> tuple[dict, discord.ui.View]:
    e = _embed(
        title=f"⏸️ Paused — out of credits — {order.get('title')}",
        description=("The build hit a credit/quota wall and parked itself. Progress is "
                     "saved (progress.md). Tap **Resume** once credits are back — the "
                     "resume-probe will also retry automatically."),
        fields=[{"name": "Order", "value": f"`{order['id']}`", "inline": True}],
        color=AMBER, footer="Limitless · The Forge", timestamp=True)
    view = _view(order["id"], ["resume", "cancel"])
    return e, view


def build_done_embed(order: dict, outcome: str) -> dict:
    ok = outcome == "done"
    summary = (order.get("result_summary") or "").strip() or "(no output)"
    return _embed(
        title=(f"✅ Built — {order.get('title')}" if ok
               else f"❌ Build blocked — {order.get('title')}"),
        description=f"```\n{summary[-1400:]}\n```",
        fields=[{"name": "Order", "value": f"`{order['id']}`", "inline": True},
                {"name": "Log", "value": f"`{order.get('log_path')}`", "inline": False}],
        color=GREEN if ok else RED,
        footer="Limitless · The Forge", timestamp=True)


# ── tap handler ──

async def handle_intake(interaction: discord.Interaction, verb: str, oid: str):
    if not H["is_founder"](interaction.user):
        try:
            await interaction.response.send_message(
                "🧠 The Forge is founder-only.", ephemeral=True)
        except discord.HTTPException:
            pass
        return

    run_blocking = H["run_blocking"]
    embed_dict = H["embed_dict"]
    order = await run_blocking(intake_pipeline.get_order, oid)
    if not order:
        await interaction.response.send_message(
            "That build order is no longer on file.", ephemeral=True)
        return

    if verb == "refine":
        await interaction.response.send_modal(RefineModal(oid, "route"))
        return
    if verb == "replan":
        await interaction.response.send_modal(RefineModal(oid, "plan"))
        return

    if verb == "cancel":
        await run_blocking(intake_pipeline.cancel, oid)
        await interaction.response.edit_message(
            embed=discord.Embed.from_dict(_embed(
                title=f"✖️ Cancelled — {order.get('title')}", color=GREY,
                footer=f"Limitless · The Forge · {oid}")), view=None)
        return

    if verb == "note":
        await run_blocking(intake_pipeline.file_as_note, oid)
        await interaction.response.edit_message(
            embed=discord.Embed.from_dict(note_filed_embed(order)), view=None)
        return

    if verb in ("claude", "codex", "codexcloud"):
        await interaction.response.defer()
        await run_blocking(intake_pipeline.set_builder, oid, verb)
        order = await run_blocking(intake_pipeline.get_order, oid)
        job = await bridge_commands.enqueue_and_run(
            **intake_pipeline.planning_job_kwargs(order))
        await run_blocking(intake_pipeline.attach_job, oid, job["job_id"], "plan")
        await interaction.edit_original_response(
            embed=discord.Embed.from_dict(_embed(
                title=f"🧭 Planning — {order.get('title')}",
                description=(f"`{order.get('assigned_provider')}` is drafting a plan "
                             f"(job `{job['job_id']}`). I'll post it here to approve."),
                color=BLUE, footer="Limitless · The Forge", timestamp=True)),
            view=None)
        return

    if verb in ("approve", "resume"):
        await interaction.response.defer()
        resume = verb == "resume"
        job = await bridge_commands.enqueue_and_run(
            **intake_pipeline.build_job_kwargs(order, resume=resume))
        await run_blocking(intake_pipeline.attach_job, oid, job["job_id"], "build")
        await interaction.edit_original_response(
            embed=discord.Embed.from_dict(_embed(
                title=f"🚀 {'Resuming' if resume else 'Building'} — {order.get('title')}",
                description=(f"`{order.get('assigned_provider')}` is building autonomously "
                             f"in `{intake_pipeline.project_dir(order)}` (job `{job['job_id']}`). "
                             "It'll deploy the Council if useful and report back here."),
                color=BLUE, footer="Limitless · The Forge", timestamp=True)),
            view=None)
        return


# ── result routing (called from bridge_commands.dispatch_job) ──

async def on_job_result(final: dict, helpers: dict):
    """Route a finished intake_* job to the right card. Never raises."""
    if helpers:
        H.update(helpers)
    run_blocking = H["run_blocking"]
    send = H["send_channel_embed"]
    source = final.get("source")
    oid = final.get("mission_id")
    log_path = final.get("log_path")
    summary = final.get("result_summary") or ""

    if source == "intake_decipher":
        order, verdict = await run_blocking(
            intake_pipeline.classify_result, oid, log_path, summary)
        if not order:
            return
        if not verdict or order.get("status") == "blocked":
            await send("build-intake", could_not_read_embed(order))
            return
        if order.get("type") == "note":
            await send("build-intake", note_filed_embed(order))
            return
        conf = order.get("confidence")
        if isinstance(conf, (int, float)) and conf < 0.45:
            e, view = uncertain_card(order)
        else:
            e, view = intake_card(order)
        await send("build-intake", e, view=view)
        return

    if source == "intake_plan":
        order = await run_blocking(intake_pipeline.write_plan, oid, log_path, summary)
        if not order:
            return
        e, view = plan_card(order)
        await send("build-intake", e, view=view)
        return

    if source == "intake_build":
        order, outcome = await run_blocking(
            intake_pipeline.mark_build_result, oid,
            final.get("status"), summary, log_path or "")
        if not order:
            return
        if outcome == "paused":
            e, view = paused_card(order)
            await send("build-intake", e, view=view)
        else:
            await send("build-intake", build_done_embed(order, outcome))
        return


# ── registration ──

def register(bot, helpers):
    H.update(helpers)
    H["bot"] = bot

    try:
        bot.add_dynamic_items(IntakeButton)
    except Exception:  # noqa: BLE001 — older discord.py; non-fatal
        pass

    require_founder = helpers["require_founder"]
    run_blocking = helpers["run_blocking"]
    embed_dict = helpers["embed_dict"]

    @bot.tree.command(
        name="forge-setup",
        description="Bind THIS channel as the 🧠 Build Intake channel + post how-to.")
    async def forge_setup_cmd(interaction: discord.Interaction):
        if not await require_founder(interaction):
            return
        data = load_json("ids.json")
        binding_key = "command" if minimal_os_enabled(data) else "build-intake"
        data.setdefault("channels", {})[binding_key] = str(interaction.channel_id)
        save_json("ids.json", data)
        how = _embed(
            title="🧠 The Forge — Build Intake",
            description=(
                "Drop a **photo of your notebook** or a **note** in this channel.\n\n"
                "1. I decipher the handwriting (no OCR needed) and decide: just a "
                "note, or a project?\n"
                "2. Notes get filed into your Obsidian brain.\n"
                "3. Projects get a **Build Brief** + interview questions here, with "
                "buttons: **🧠 Claude · ⚡ Codex · ☁️ Codex Cloud**.\n"
                "4. Your pick plans it first → you **Approve & Build** → it builds "
                "autonomously, deploys the Council, and resumes if credits run out."),
            color=GOLD, footer="Limitless · The Forge")
        await interaction.channel.send(embed=embed_dict(how))
        await interaction.response.send_message(
            "✅ This channel is now the Build Intake channel.", ephemeral=True)

    @bot.tree.command(name="orders", description="Show recent 🧠 Forge build orders.")
    async def orders_cmd(interaction: discord.Interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        orders = await run_blocking(intake_pipeline.recent, 12)
        if not orders:
            await interaction.followup.send("No build orders yet.", ephemeral=True)
            return
        dot = {"done": "✅", "building": "🛠️", "paused_no_credits": "⏸️",
               "awaiting_approval": "📋", "awaiting_route": "🧭",
               "filed_note": "📝", "cancelled": "✖️", "blocked": "⚠️"}
        lines = [f"{dot.get(o['status'], '•')} `{o['id']}` — {o['title'][:48]} "
                 f"_({o['status']})_" for o in orders]
        await interaction.followup.send(
            embed=embed_dict(_embed(
                title="🧠 Forge — build orders", description="\n".join(lines),
                color=GOLD, footer="Limitless · The Forge")),
            ephemeral=True)
