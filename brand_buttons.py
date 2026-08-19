"""Persistent Discord DynamicItems for Olivia Brand OS.

No slash commands are registered here. Every custom ID is namespaced and
survives bot restarts once ``register`` is called from ``alfred_bot.py``.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import sys
from pathlib import Path


DEPS = Path(__file__).parent / ".deps"
if DEPS.exists():
    sys.path.insert(0, str(DEPS))

import discord

from brand_engine import (
    AUTO_POST,
    FULL_ENGINE,
    PLAN_PROMPTS,
    BrandEngine,
    BrandEngineError,
    ContentModeLocked,
)
from quests import QuestLog
from trust_ladder import PromotionLocked, TrustLadder, TrustLadderError


H = {}
MODE_MAP = {"full": FULL_ENGINE, "prompts": PLAN_PROMPTS, "auto": AUTO_POST}


def _is_founder(user) -> bool:
    checker = H.get("is_founder")
    return bool(checker and checker(user))


async def _founder_only(interaction: discord.Interaction) -> bool:
    if _is_founder(interaction.user):
        return True
    await interaction.response.send_message("Olivia Brand OS is founder-only.", ephemeral=True)
    return False


async def _call(function, *args, **kwargs):
    runner = H.get("run_blocking")
    if runner:
        if kwargs:
            function = functools.partial(function, **kwargs)
        return await runner(function, *args)
    return await asyncio.to_thread(function, *args, **kwargs)


async def _hook(name: str, *args):
    callback = H.get(name)
    if not callback:
        return None
    result = callback(*args)
    return await result if inspect.isawaitable(result) else result


class VerdictModal(discord.ui.Modal):
    feedback = discord.ui.TextInput(
        label="What should Olivia learn?",
        style=discord.TextStyle.paragraph,
        max_length=1200,
    )

    def __init__(self, skill: str, item_id: str, verdict: str):
        title = "Save the tweak" if verdict == "tweak" else "Why reject this?"
        super().__init__(title=title)
        self.skill, self.item_id, self.verdict = skill, item_id, verdict

    async def on_submit(self, interaction: discord.Interaction):
        if not await _founder_only(interaction):
            return
        kwargs = (
            {"preference": str(self.feedback)}
            if self.verdict == "tweak"
            else {"reason": str(self.feedback)}
        )
        try:
            result = await _call(
                TrustLadder().record_verdict,
                self.skill,
                self.item_id,
                self.verdict,
                **kwargs,
            )
            await _hook("on_verdict", result, interaction)
            meter = result["meter"]
            await interaction.response.send_message(
                f"Saved {self.verdict}. {self.skill}: {meter['xp']}/100 XP.",
                ephemeral=True,
            )
        except TrustLadderError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)


class XPButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"xp:(?P<verdict>approve|tweak|reject):(?P<skill>[a-z0-9_-]{1,48}):(?P<item>[a-z0-9_-]{1,48})",
):
    def __init__(self, verdict: str, skill: str, item: str):
        self.verdict, self.skill, self.item_id = verdict, skill, item
        labels = {"approve": ("Approve · +10", "✅", discord.ButtonStyle.success),
                  "tweak": ("Tweak · +5", "✏️", discord.ButtonStyle.primary),
                  "reject": ("Reject · -5", "✖️", discord.ButtonStyle.danger)}
        label, emoji, style = labels[verdict]
        super().__init__(discord.ui.Button(
            label=label, emoji=emoji, style=style,
            custom_id=f"xp:{verdict}:{skill}:{item}",
        ))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["verdict"], match["skill"], match["item"])

    async def callback(self, interaction: discord.Interaction):
        if not await _founder_only(interaction):
            return
        if self.verdict in {"tweak", "reject"}:
            await interaction.response.send_modal(
                VerdictModal(self.skill, self.item_id, self.verdict)
            )
            return
        try:
            result = await _call(
                TrustLadder().record_verdict,
                self.skill,
                self.item_id,
                "approve",
            )
            await _hook("on_verdict", result, interaction)
            meter = result["meter"]
            prefix = "Saved" if result["applied"] else "Already saved"
            await interaction.response.send_message(
                f"{prefix}. {self.skill}: {meter['xp']}/100 XP.", ephemeral=True
            )
        except TrustLadderError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)


class ContentModeButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"cmode:(?P<mode>full|prompts|auto):(?P<item>[a-z0-9_-]{1,48})",
):
    def __init__(self, mode: str, item: str, disabled: bool = False):
        self.mode, self.item_id = mode, item
        label = {"full": "Full Engine", "prompts": "Plan + Prompts", "auto": "Auto-Post"}[mode]
        emoji = {"full": "⚙️", "prompts": "🗺️", "auto": "🚀"}[mode]
        super().__init__(discord.ui.Button(
            label=label, emoji=emoji,
            style=discord.ButtonStyle.success if mode == "auto" else discord.ButtonStyle.primary,
            custom_id=f"cmode:{mode}:{item}", disabled=disabled,
        ))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["mode"], match["item"])

    async def callback(self, interaction: discord.Interaction):
        if not await _founder_only(interaction):
            return
        try:
            result = await _call(BrandEngine().set_content_mode, self.item_id, MODE_MAP[self.mode])
            await _hook("on_content_mode", result, interaction)
            await interaction.response.send_message(
                f"Mode set: **{result['mode'].replace('_', ' ').title()}**.", ephemeral=True
            )
        except ContentModeLocked:
            await interaction.response.send_message(
                "🔒 Auto-Post stays locked until this platform reaches AUTONOMOUS.",
                ephemeral=True,
            )
        except BrandEngineError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)


class PromoteButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"promote:(?P<action>up|down):(?P<skill>[a-z0-9_-]{1,48})",
):
    def __init__(self, action: str, skill: str):
        self.action, self.skill = action, skill
        super().__init__(discord.ui.Button(
            label="Promote" if action == "up" else "Demote",
            emoji="⬆️" if action == "up" else "⬇️",
            style=discord.ButtonStyle.success if action == "up" else discord.ButtonStyle.secondary,
            custom_id=f"promote:{action}:{skill}",
        ))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["skill"])

    async def callback(self, interaction: discord.Interaction):
        if not await _founder_only(interaction):
            return
        try:
            ladder = TrustLadder()
            result = await _call(ladder.promote if self.action == "up" else ladder.demote, self.skill)
            await interaction.response.send_message(
                f"{self.skill} is now **{result['level']}**.", ephemeral=True
            )
        except PromotionLocked as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)


class PauseButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"pause:(?P<action>toggle|on|off)",
):
    def __init__(self, action: str = "toggle"):
        self.action = action
        super().__init__(discord.ui.Button(
            label="PAUSE OLIVIA", emoji="⏸️", style=discord.ButtonStyle.danger,
            custom_id=f"pause:{action}",
        ))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"])

    async def callback(self, interaction: discord.Interaction):
        if not await _founder_only(interaction):
            return
        engine = BrandEngine()
        paused = engine.paused("all")
        turn_on = self.action == "on" or (self.action == "toggle" and not paused)
        result = await _call(
            engine.pause if turn_on else engine.resume,
            "Founder PAUSE" if turn_on else None,
        ) if turn_on else await _call(engine.resume)
        await _hook("on_pause_changed", result, interaction)
        await interaction.response.send_message(
            "⏸️ Olivia autonomy is frozen." if result["paused"] else "▶️ Olivia autonomy resumed.",
            ephemeral=True,
        )


class QuestButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"quest:(?P<action>done|skip):(?P<quest>[a-z0-9_-]{1,48})",
):
    def __init__(self, action: str, quest: str):
        self.action, self.quest_id = action, quest
        super().__init__(discord.ui.Button(
            label="Quest Done" if action == "done" else "Skip",
            emoji="⚔️" if action == "done" else "⏭️",
            style=discord.ButtonStyle.success if action == "done" else discord.ButtonStyle.secondary,
            custom_id=f"quest:{action}:{quest}",
        ))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["quest"])

    async def callback(self, interaction: discord.Interaction):
        if not await _founder_only(interaction):
            return
        try:
            log = QuestLog()
            result = await _call(log.complete if self.action == "done" else log.skip, self.quest_id)
            await _hook("on_quest", result, interaction)
            xp = result.get("quest", result).get("xp", 0)
            await interaction.response.send_message(
                f"Quest complete · +{xp} XP" if self.action == "done" else "Quest skipped and reshuffled.",
                ephemeral=True,
            )
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)


class ChannelAuditButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"audit:(?P<action>approve|dismiss):(?P<audit>[a-z0-9-]{1,48})",
):
    def __init__(self, action: str, audit_id: str):
        self.action, self.audit_id = action, audit_id
        super().__init__(discord.ui.Button(
            label="Approve reversible archive" if action == "approve" else "Keep channels",
            emoji="\U0001f5c4\ufe0f" if action == "approve" else "\u270b",
            style=(discord.ButtonStyle.success if action == "approve"
                   else discord.ButtonStyle.secondary),
            custom_id=f"audit:{action}:{audit_id}",
        ))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["audit"])

    async def callback(self, interaction: discord.Interaction):
        if not await _founder_only(interaction):
            return
        try:
            result = await _hook("on_channel_audit", self.action, self.audit_id, interaction)
            if self.action == "approve":
                message = f"Archived {len((result or {}).get('moved_channel_ids', []))} channel(s). Exact restore metadata is saved."
            else:
                message = "Kept the current channel layout."
            await interaction.response.send_message(message, ephemeral=True)
        except Exception as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)


def content_mode_view(item_id: str, auto_unlocked: bool = False) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(ContentModeButton("full", item_id))
    view.add_item(ContentModeButton("prompts", item_id))
    view.add_item(ContentModeButton("auto", item_id, disabled=not auto_unlocked))
    return view


def verdict_view(skill: str, item_id: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for verdict in ("approve", "tweak", "reject"):
        view.add_item(XPButton(verdict, skill, item_id))
    return view


def quest_view(quest_id: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(QuestButton("done", quest_id))
    view.add_item(QuestButton("skip", quest_id))
    return view


def pause_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(PauseButton())
    return view


def channel_audit_view(audit_id: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(ChannelAuditButton("approve", audit_id))
    view.add_item(ChannelAuditButton("dismiss", audit_id))
    return view


def register(bot, helpers: dict) -> None:
    """Register persistent item classes; intentionally adds zero commands."""
    H.update(helpers)
    bot.add_dynamic_items(
        XPButton,
        ContentModeButton,
        PromoteButton,
        PauseButton,
        QuestButton,
        ChannelAuditButton,
    )
