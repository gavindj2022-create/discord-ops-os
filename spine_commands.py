"""Life Spine on Discord — /capture, and the Done / Push / Drop buttons.

Two jobs, both about closing the loop from Gav's phone:

  1. /capture  — anything he thinks of lands on the backlog immediately.
  2. Buttons   — the 06:45 and 20:00 cards get tappable Done / Push / Drop.

Before this, the only way to say "done" was to delete the event off the phone,
which is a strange gesture and easy to get wrong.

The buttons are PERSISTENT (discord.ui.DynamicItem, the same pattern as the
backbone approval buttons): the pick key is encoded in the custom_id, so a tap
hours later — even after a bot restart — still resolves the right task.

The scheduled scripts run as their own processes and cannot post through the
bot, so they leave cards in alfred_calendar/state/cards_pending.json and
drain_cards() below posts them. If the bot is down the scripts fall back to a
plain webhook, so a card never simply vanishes.

NOTHING in this file may raise into the bot. The bot is 24/7; a calendar bug
must never take it down.
"""

from __future__ import annotations

import json
import os
import sys
import traceback

import discord
from discord import app_commands

SPINE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "alfred_calendar")
QUEUE_FALLBACK = os.path.join(SPINE_DIR, "state", "capture_queue.jsonl")

H: dict = {}

VERB_LABEL = {"done": "Done", "push": "Push", "drop": "Drop"}
VERB_STYLE = {
    "done": discord.ButtonStyle.success,
    "push": discord.ButtonStyle.secondary,
    "drop": discord.ButtonStyle.secondary,
}
VERB_EMOJI = {"done": "✅", "push": "→", "drop": "🗑️"}

# Push and Drop are deliberately grey. A red button for "I did not finish this"
# is exactly the shame signal that makes people abandon a system.


def _spine_import(name):
    """Import from the calendar package without permanently polluting sys.path."""
    if SPINE_DIR not in sys.path:
        sys.path.insert(0, SPINE_DIR)
    return __import__(name)


# ── capture ──────────────────────────────────────────────────────────────────

def queue_fallback(text, category=None, minutes=None, source="discord"):
    """Last-resort capture: one JSON line the 06:45 run drains.

    Used when importing the calendar package fails for any reason. Writing a
    line to a file is about the only thing that cannot go wrong, which is the
    point — the bot survives no matter what is broken downstream.
    """
    os.makedirs(os.path.dirname(QUEUE_FALLBACK), exist_ok=True)
    row = {"text": str(text), "source": source}
    if category:
        row["category"] = category
    if minutes:
        row["minutes"] = int(minutes)
    with open(QUEUE_FALLBACK, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def capture_now(text, category=None, minutes=None, source="discord"):
    """(ok, message). Never raises."""
    try:
        capture = _spine_import("capture")
        item = capture.capture_text(text, category=category, minutes=minutes,
                                    source=source)
        return True, (f"Captured `{item['id']}` — {item['title']} "
                      f"[{item['category']}, {item['minutes']}m]")
    except Exception:
        try:
            queue_fallback(text, category, minutes, source)
            return True, "Captured. It lands on the backlog at 6:45."
        except Exception:
            traceback.print_exc()
            return False, "Could not capture that. Nothing was lost on my side."


# ── buttons ──────────────────────────────────────────────────────────────────

def apply_verb(verb, pick_key):
    """(ok, message). Runs off-thread; never raises."""
    try:
        common = _spine_import("common")
        backlog = common.load_backlog()
        item = next((i for i in backlog if i.get("id") == pick_key), None)

        status = {"done": "done", "push": "open", "drop": "parked"}[verb]
        if item is not None:
            item["status"] = status
            item["resolved_at"] = common.now_central().isoformat(timespec="seconds")
            common.save_backlog(backlog)

        state = common.load_state()
        title = (item or {}).get("title", pick_key)
        found = item is not None
        for day in (state.get("days") or {}).values():
            for pick in day.get("picks") or []:
                if pick.get("key") != pick_key:
                    continue
                found = True
                title = pick.get("title", title)
                if verb == "done":
                    pick["done"] = True
                    pick["done_at"] = common.now_central().isoformat(timespec="seconds")
                    _log_actual_minutes(pick, common)
                elif verb == "drop":
                    pick["dropped"] = True
                else:
                    pick["done"] = False
        common.save_state(state)

        if not found:
            return True, "That one is already gone from the list."

        return True, {
            "done": f"✅ Done — {title}",
            "push": f"→ Carried to tomorrow — {title}",
            "drop": f"🗑️ Dropped — {title}",
        }[verb]
    except Exception:
        traceback.print_exc()
        return False, "Could not update that one."


def _log_actual_minutes(pick, common):
    """Record how long it really took vs what we guessed.

    Nothing reads this yet. It is here now because estimates run well over gut
    feel, and the only fix that works is a person's own history -- which has to
    start accumulating before it can be useful.
    """
    try:
        from datetime import datetime
        start = datetime.strptime(str(pick["start"])[:19], "%Y-%m-%dT%H:%M:%S")
        end = datetime.strptime(str(pick["end"])[:19], "%Y-%m-%dT%H:%M:%S")
        pick.setdefault("estimated_minutes", int((end - start).total_seconds() // 60))
        elapsed = (common.now_central() - start).total_seconds() / 60
        if 0 < elapsed < 24 * 60:
            pick["actual_minutes"] = int(elapsed)
    except Exception:
        pass


class SpineButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"spine:(?P<verb>done|push|drop):(?P<key>[A-Za-z0-9\-_]{1,32})",
):
    def __init__(self, verb: str, key: str):
        self.verb = verb
        self.key = key
        super().__init__(
            discord.ui.Button(
                label=VERB_LABEL[verb],
                style=VERB_STYLE[verb],
                emoji=VERB_EMOJI[verb],
                custom_id=f"spine:{verb}:{key}",
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["verb"], match["key"])

    async def callback(self, interaction: discord.Interaction):
        is_founder = H.get("is_founder")
        if is_founder and not is_founder(interaction.user):
            await interaction.response.send_message("Not yours to tap.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=False)
        run_blocking = H.get("run_blocking")
        if run_blocking:
            ok, message = await run_blocking(apply_verb, self.verb, self.key)
        else:
            ok, message = apply_verb(self.verb, self.key)
        await interaction.followup.send(message, ephemeral=True)


def spine_view(picks):
    """One row of Done / Push / Drop per task, max 3 tasks = 9 buttons, 3 rows."""
    view = discord.ui.View(timeout=None)
    for index, pick in enumerate(list(picks or [])[:3]):
        key = pick.get("key")
        if not key:
            continue
        for verb in ("done", "push", "drop"):
            button = SpineButton(verb, key)
            button.item.row = index
            title = (pick.get("title") or "")[:20]
            if verb == "done":
                button.item.label = f"Done: {title}" if title else "Done"
            view.add_item(button)
    return view


# ── card delivery ────────────────────────────────────────────────────────────

CARD_COLOR = 0x2ECC71      # calm green. Never red -- see the button note above.
CARD_TITLE = {"daily": "Today", "evening": "Wrap"}


async def drain_cards():
    """Post any cards the scheduled scripts left for us. Returns how many.

    Routed through send_channel_embed so the existing notification gate decides
    whether it buzzes. Deliberately sent as a "digest", not a push: the 06:45
    card lands inside Gav's 23:00-09:00 quiet hours, and the real phone nudge is
    the 10-minute popup on each calendar event, which needs no Discord ping.
    """
    send_channel_embed = H.get("send_channel_embed")
    if not send_channel_embed:
        return 0

    try:
        common = _spine_import("common")
        cards = common.take_queued_cards()
    except Exception:
        traceback.print_exc()
        return 0

    posted = 0
    for card in cards:
        try:
            embed = {
                "title": CARD_TITLE.get(card.get("kind"), "Life Spine"),
                "description": card.get("text", ""),
                "color": CARD_COLOR,
            }
            view = spine_view(card.get("picks")) if card.get("picks") else None
            sent = await send_channel_embed(
                H.get("spine_channel", "command"),
                embed,
                view=view,
                notification_kind="digest",
                severity="info",
                event_id=card.get("id"),
            )
            if sent:
                posted += 1
        except Exception:
            traceback.print_exc()
    return posted


# ── registration ─────────────────────────────────────────────────────────────

def register(bot, helpers: dict) -> None:
    """Add /capture and the persistent Done / Push / Drop buttons."""
    H.update(helpers)
    H["bot"] = bot

    try:
        bot.add_dynamic_items(SpineButton)
    except Exception:  # noqa: BLE001 — older discord.py; non-fatal
        pass

    require_founder = helpers.get("require_founder")
    run_blocking = helpers.get("run_blocking")

    @bot.tree.command(name="capture",
                      description="Add anything to the Life Spine backlog.")
    @app_commands.describe(text="The thing to do, in plain words.",
                           minutes="How long it takes (default 45).")
    async def capture_command(interaction: discord.Interaction,
                              text: str, minutes: int = 0):
        if require_founder and not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        if run_blocking:
            ok, message = await run_blocking(capture_now, text, None,
                                             minutes or None, "discord")
        else:
            ok, message = capture_now(text, minutes=minutes or None)
        await interaction.followup.send(message, ephemeral=True)
