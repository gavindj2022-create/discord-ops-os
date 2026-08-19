"""Sales-team slash commands for the Limitless bot — thin wrappers over Steve.

Kept out of alfred_bot.py to stay lean (same pattern as finance_commands).
alfred_bot imports this and calls `register(bot, helpers)` once. All sales
logic lives in AGENTS.steve_agent.sales (imported read-only); this module only
translates Discord interactions to those calls and formats the replies.

Commands (scope "sales" in discord_structure.APPLICATION_COMMANDS):
    /precall   — the 60-second pre-dial pack: checklist, opener, flow, objections
    /logcall   — log a call outcome into Steve's rep tracker
    /scorecard — the rep leaderboard (dials/contacts/demos/pilots/paid)
    /coach     — objection comeback / sales advice from Steve's playbook
    /bookdemo  — log a demo booking + booking-link reply
    /leads     — newest ranked call sheets from the lead machine
    /playbook  — attach a niche playbook from Rep Onboarding/Playbooks

No-slash coaching: @Alfred in any sales channel routes the message through
coach_text() (alfred_bot.on_message) — reps never type slashes mid-call.
"""

import re
import sys
from datetime import datetime
from pathlib import Path

import discord
from discord import app_commands

# Make the steve_agent package importable (vault root on path).
_VAULT = Path(__file__).parent.parent.parent
if str(_VAULT) not in sys.path:
    sys.path.insert(0, str(_VAULT))

from AGENTS.steve_agent import config as steve_config  # noqa: E402
from AGENTS.steve_agent.sales import booking as sales_booking  # noqa: E402
from AGENTS.steve_agent.sales import coach as sales_coach  # noqa: E402
from AGENTS.steve_agent.sales import demo_room  # noqa: E402
from AGENTS.steve_agent.sales import playbook_data as P  # noqa: E402
from AGENTS.steve_agent.sales import rep_tracker  # noqa: E402

# Helpers injected by register().
H = {}

MAX_FILE = 7 * 1024 * 1024  # stay under Discord's 8 MB per-file cap

OUTCOME_CHOICES = [app_commands.Choice(name=o, value=o) for o in rep_tracker.OUTCOMES]
OFFER_CHOICES = [
    app_commands.Choice(name="🤖 Bella receptionist", value="receptionists"),
    app_commands.Choice(name="🌐 Website", value="websites"),
]


def _sales_paths() -> dict:
    return steve_config.get_sales_config().get("paths", {})


def _call_sheets() -> list[Path]:
    """Call-sheet files, newest first."""
    d = Path(_sales_paths().get("call_sheets", ""))
    if not d.exists():
        return []
    files = [p for p in d.glob("Call Sheet*.*") if p.suffix.lower() in (".md", ".xlsx")]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def _playbook_files() -> list[Path]:
    d = Path(_sales_paths().get("rep_onboarding", "")) / "Playbooks"
    return sorted(d.glob("*.md")) if d.exists() else []


def _match_playbook(niche: str) -> tuple[Path | None, list[Path]]:
    """Best-scoring playbook for a free-text niche, plus the full list."""
    files = _playbook_files()
    tokens = [t for t in re.split(r"[^a-z0-9]+", niche.lower()) if len(t) > 2]
    best, best_score = None, 0
    for f in files:
        name = f.stem.lower()
        score = sum(1 for t in tokens if t.rstrip("s") in name or t in name)
        if score > best_score:
            best, best_score = f, score
    return best, files


def coach_text(query: str) -> str:
    """No-slash coaching entry point used by alfred_bot.on_message (@Alfred
    mentions in the sales channels). Pure playbook lookup — no AI call."""
    return sales_coach.coach(query)


def build_precall(niche: str = "") -> str:
    """The 60-second pre-dial pack: read it, then dial. Composed read-only
    from Steve's playbook_data so it never drifts from the handbook."""
    lines = ["**📞 PRE-CALL PACK** — read this, breathe, dial.", ""]

    lines.append("**✅ Before you dial (30 sec):**")
    lines.append("• Pull the lead's row on the call sheet — stars, niche, best-time window")
    lines.append("• 20-sec look at their website/Google listing: what's broken or missing?")
    lines.append("• Know your offer for this list: Bella receptionist or website")
    lines.append("• Have `/logcall` ready for the second you hang up")
    lines.append("")

    lines.append("**🎬 Opener — pick ONE, say it slow, then STOP:**")
    for o in P.OPENERS[:2]:
        lines.append(f"• *{o['name']}:* {o['line']}")
    lines.append("")

    lines.append("**🗺 The call in 7 steps:**")
    for i, (step, how) in enumerate(P.CALL_FLOW, 1):
        lines.append(f"{i}. **{step}** — {how}")
    lines.append("")

    lines.append("**❓ Qualify — ask ONE, then listen:**")
    for q in P.QUALIFYING[:3]:
        lines.append(f"• {q}")
    lines.append("")

    lines.append("**🛡 Top objections (acknowledge → reframe → ask again):**")
    for ob in P.OBJECTIONS[:4]:
        lines.append(f"• *\"{ob['triggers'][0]}...\"* → {ob['comeback']}")
    lines.append("")

    lines.append(f"**📼 Voicemail (15 sec):** {P.VOICEMAIL}")
    lines.append("")
    lines.append("**📲 After the call:** `/logcall` it. Stuck on what they said? "
                 "@mention Alfred with it — no slash needed — or run `/coach`.")
    if niche:
        lines.append(f"Full **{niche}** script: `/playbook {niche}`")
    return "\n".join(lines)


async def _send_chunks(interaction: discord.Interaction, text: str, ephemeral: bool = False):
    chunks = [text[i:i + 1900] for i in range(0, len(text), 1900)] or ["(empty)"]
    for part in chunks:
        await interaction.followup.send(part, ephemeral=ephemeral)


def register(bot, helpers):
    """Attach the sales commands to the bot's command tree."""
    H.update(helpers)
    tree = bot.tree

    @tree.command(name="precall", description="Your 60-second pre-dial pack: checklist, opener, flow, objections.")
    @app_commands.describe(niche="Optional: the niche you're dialing (adds the /playbook pointer)")
    async def precall_command(interaction: discord.Interaction, niche: str = ""):
        # ephemeral: it's the rep's personal warm-up, not channel noise
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            text = await H["run_blocking"](build_precall, niche)
            await _send_chunks(interaction, text, ephemeral=True)
        except Exception as exc:
            await interaction.followup.send(f"⚠️ Pre-call pack failed: {exc}", ephemeral=True)

    @tree.command(name="logcall", description="Log a sales call outcome into Steve's tracker.")
    @app_commands.describe(rep="Your name (as it should show on the scorecard)",
                           business="The business you called",
                           outcome="What happened on the call",
                           notes="Optional notes (callback time, who you spoke to...)")
    @app_commands.choices(outcome=OUTCOME_CHOICES)
    async def logcall_command(interaction: discord.Interaction, rep: str, business: str,
                              outcome: app_commands.Choice[str], notes: str = ""):
        await interaction.response.defer(thinking=True)
        try:
            entry = await H["run_blocking"](
                rep_tracker.log_call, rep, business, outcome.value, notes, "", "discord")
            note_bit = f" — _{entry['notes']}_" if entry.get("notes") else ""
            await interaction.followup.send(
                f"✅ Logged: **{entry['rep']}** — {entry['business']} → `{entry['outcome']}`{note_bit}")
        except Exception as exc:
            await interaction.followup.send(f"⚠️ Couldn't log that: {exc}")

    @tree.command(name="scorecard", description="Show the sales scorecard / leaderboard.")
    @app_commands.describe(rep="Optional: one rep's name to filter to")
    async def scorecard_command(interaction: discord.Interaction, rep: str = ""):
        await interaction.response.defer(thinking=True)
        try:
            text = await H["run_blocking"](rep_tracker.render_scorecard, rep)
            await _send_chunks(interaction, text)
        except Exception as exc:
            await interaction.followup.send(f"⚠️ Scorecard failed: {exc}")

    @tree.command(name="coach", description="Steve coaches you: paste what the prospect said.")
    @app_commands.describe(said="What the prospect said, or a topic (openers, voicemail, gatekeeper...)")
    async def coach_command(interaction: discord.Interaction, said: str):
        # ephemeral: reps use this mid-call — keep the channel clean
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            text = await H["run_blocking"](sales_coach.coach, said)
            await _send_chunks(interaction, text, ephemeral=True)
        except Exception as exc:
            await interaction.followup.send(f"⚠️ Coach failed: {exc}", ephemeral=True)

    @tree.command(name="bookdemo", description="Log a booked demo and get the booking link to send.")
    @app_commands.describe(rep="Your name", business="The business", email="Prospect's email",
                           when="When the demo is (e.g. 'Thu 2pm')", offer="Which offer")
    @app_commands.choices(offer=OFFER_CHOICES)
    async def bookdemo_command(interaction: discord.Interaction, rep: str, business: str,
                               email: str, when: str,
                               offer: app_commands.Choice[str] = None):
        await interaction.response.defer(thinking=True)
        try:
            offer_value = offer.value if offer else "receptionists"
            text = await H["run_blocking"](
                sales_booking.book, rep, business, email, when, offer_value)
            await _send_chunks(interaction, text)
        except Exception as exc:
            await interaction.followup.send(f"⚠️ Booking failed: {exc}")

    @tree.command(name="demoroom", description="Generate a minimalist call + setup room for a prospect.")
    @app_commands.describe(rep="Your name", business="The business", city="City / market",
                           vertical="salon, med_spa, contractor, dental, property_management...",
                           phone="Prospect phone for Bella test call",
                           website="Optional website",
                           hook="Optional one-line reason this matters to them")
    async def demoroom_command(interaction: discord.Interaction, rep: str, business: str,
                               city: str = "", vertical: str = "", phone: str = "",
                               website: str = "", hook: str = ""):
        await interaction.response.defer(thinking=True)
        try:
            res = await H["run_blocking"](
                demo_room.generate,
                business,
                city=city,
                website=website,
                vertical=vertical,
                phone=phone,
                rep=rep,
                hook=hook,
            )
            path = Path(res["room_path"])
            msg = (
                f"**Limitless Demo Room ready**\n"
                f"Business: **{res['context']['business']}**\n"
                f"Vertical: `{res['context']['vertical_key']}`\n"
                f"Est. leak: `${res['context']['lost_per_mo']:,}/mo`\n"
                f"Open locally: `{path}`"
            )
            if path.exists() and path.stat().st_size <= MAX_FILE:
                await interaction.followup.send(msg, file=discord.File(str(path)))
            else:
                await interaction.followup.send(msg)
        except Exception as exc:
            await interaction.followup.send(f"âš ï¸ Demo Room failed: {exc}")

    @tree.command(name="leads", description="Get the newest ranked call sheets.")
    @app_commands.describe(count="How many files to attach (1-8, default 4)")
    async def leads_command(interaction: discord.Interaction, count: int = 4):
        await interaction.response.defer(thinking=True)
        try:
            count = max(1, min(8, count))
            sheets = await H["run_blocking"](_call_sheets)
            if not sheets:
                await interaction.followup.send(
                    "No call sheets yet — Steve's lead machine hasn't dropped any. Check back soon.")
                return
            attach = [p for p in sheets[:count] if p.stat().st_size <= MAX_FILE]
            lines = ["**📋 Newest call sheets** (★★★ leads first inside each):"]
            for p in sheets[:10]:
                stamp = datetime.fromtimestamp(p.stat().st_mtime).strftime("%b %d")
                mark = "📎" if p in attach else "•"
                lines.append(f"{mark} `{p.name}` — {stamp}")
            if len(sheets) > 10:
                lines.append(f"…and {len(sheets) - 10} more in the Call Sheets folder.")
            files = [discord.File(str(p)) for p in attach]
            await interaction.followup.send("\n".join(lines)[:1900], files=files)
        except Exception as exc:
            await interaction.followup.send(f"⚠️ Leads lookup failed: {exc}")

    @tree.command(name="playbook", description="Get the sales playbook for a niche.")
    @app_commands.describe(niche="The niche (salons, home services, real estate...)")
    async def playbook_command(interaction: discord.Interaction, niche: str):
        await interaction.response.defer(thinking=True)
        try:
            best, files = await H["run_blocking"](_match_playbook, niche)
            if best and best.stat().st_size <= MAX_FILE:
                await interaction.followup.send(
                    f"**📘 {best.stem}**", file=discord.File(str(best)))
                return
            available = "\n".join(f"• `{f.stem}`" for f in files) or \
                "(none generated yet — QUILL is on it)"
            await interaction.followup.send(
                f"No playbook matched **{niche}**. Available:\n{available}"[:1900])
        except Exception as exc:
            await interaction.followup.send(f"⚠️ Playbook lookup failed: {exc}")
