"""Limitless Mail OS — Discord slash commands + persistent tap-to-relabel buttons
for the 📧 mail section (Icarus inbox auto-labeler).

Kept out of alfred_bot.py to stay lean (mirrors finance_commands / organizer_commands).
alfred_bot imports this and calls `register(bot, helpers)` once.

Buttons are PERSISTENT across restarts: each button's custom_id encodes the target
folder + Gmail message id (mail:mv:<cat>:<msgid>). A tap from Gav's phone hours
later still resolves and moves the email into the right folder on Gmail.
"""

import sys
from pathlib import Path

import discord
from discord import app_commands

from discord_lib import embed as gold_embed

# Vault root on path so we can import the ICARUS package.
_VAULT = Path(__file__).parent.parent.parent
if str(_VAULT) not in sys.path:
    sys.path.insert(0, str(_VAULT))

GOLD = 0xD4AF37
GREEN = 0x27AE60
RED = 0xE74C3C
BLUE = 0x2F80ED

# Helpers injected by register().
H = {}

# Quick-move buttons shown on urgent cards: (category key, emoji, label).
QUICK_MOVE = [
    ("work", "💼", "Work"),
    ("airbnb", "🏠", "Hosting"),
    ("finance", "💰", "Finance"),
    ("personal", "👤", "Personal"),
]

# Folder choices for /relabel (all of Gav's folders).
_FOLDER_CHOICES = [
    ("Airbnb / Hosting", "airbnb"),
    ("Work & Productivity", "work"),
    ("Finance", "finance"),
    ("Personal", "personal"),
    ("Travel", "travel"),
    ("Health", "health"),
    ("Education", "education"),
    ("Alerts & Notifications", "alerts"),
    ("Promotions", "promotions"),
]

_service = None  # lazily-built Gmail service (bot process)


def _gmail():
    """Build the primary_account Gmail service once (needs a valid OAuth token)."""
    global _service
    if _service is None:
        from ICARUS.account_config import load_accounts
        from ICARUS.email_agent import _get_gmail_service
        acct = next(a for a in load_accounts() if a.email.startswith("primary_account"))
        _service = _get_gmail_service(acct.credentials_file, acct.token_file)
    return _service


def _our_label_ids(service) -> dict:
    """category key -> live label id (creating any missing)."""
    from ICARUS import mail_rules
    existing = {l["name"]: l["id"]
                for l in service.users().labels().list(userId="me").execute().get("labels", [])}
    out = {}
    for cat, (name, _hint) in mail_rules.REAL_LABELS.items():
        if name in existing:
            out[cat] = existing[name]
        else:
            new = service.users().labels().create(userId="me", body={
                "name": name, "labelListVisibility": "labelShow",
                "messageListVisibility": "show"}).execute()
            out[cat] = new["id"]
    return out


def move_message(msgid: str, target_cat: str) -> str:
    """Add the target folder label and strip any OTHER Icarus folder label. Blocking."""
    from ICARUS import mail_rules
    service = _gmail()
    ids = _our_label_ids(service)
    target_id = ids.get(target_cat)
    if not target_id:
        return f"Unknown folder: {target_cat}"
    our_ids = set(ids.values())
    msg = service.users().messages().get(userId="me", id=msgid, format="minimal").execute()
    current = set(msg.get("labelIds", []))
    remove = [lid for lid in (current & our_ids) if lid != target_id]
    service.users().messages().modify(userId="me", id=msgid, body={
        "addLabelIds": [target_id], "removeLabelIds": remove}).execute()
    return mail_rules.label_name(target_cat)


# ── persistent buttons ──

class MailButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"mail:(?P<verb>mv|ok):(?P<cat>[a-z]+):(?P<mid>[0-9a-f]+)",
):
    def __init__(self, verb: str, cat: str, mid: str):
        self.verb, self.cat, self.mid = verb, cat, mid
        if verb == "ok":
            btn = discord.ui.Button(label="Keep", style=discord.ButtonStyle.success,
                                    emoji="✅", custom_id=f"mail:ok:x:{mid}")
        else:
            emoji = next((e for c, e, _l in QUICK_MOVE if c == cat), "📁")
            label = next((l for c, _e, l in QUICK_MOVE if c == cat), cat.title())
            btn = discord.ui.Button(label=label, style=discord.ButtonStyle.secondary,
                                    emoji=emoji, custom_id=f"mail:mv:{cat}:{mid}")
        super().__init__(btn)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["verb"], match["cat"], match["mid"])

    async def callback(self, interaction: discord.Interaction):
        if not await H["require_founder"](interaction):
            return
        if self.verb == "ok":
            await interaction.response.send_message("✅ Kept where Icarus filed it.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            folder = await H["run_blocking"](move_message, self.mid, self.cat)
            await interaction.followup.send(f"↦ Moved to **{folder}**.", ephemeral=True)
        except Exception as exc:  # noqa: BLE001
            await interaction.followup.send(f"Couldn't move it: `{exc}`", ephemeral=True)


def urgent_view(msgid: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(MailButton("ok", "x", msgid))
    for cat, _emoji, _label in QUICK_MOVE:
        view.add_item(MailButton("mv", cat, msgid))
    return view


# ── embeds ──

def status_embed() -> dict:
    import json
    cfg = _VAULT / "ICARUS" / "Config" / "processed_emails_primary_account.json"
    processed = 0
    if cfg.exists():
        try:
            processed = len(json.loads(cfg.read_text(encoding="utf-8")).get("processed_ids", []))
        except Exception:
            pass
    from ICARUS import mail_rules
    folders = "\n".join(f"• {name}" for name, _id in
                        (v for v in mail_rules.REAL_LABELS.values()))
    return gold_embed(
        title="📧 Mail agent — Icarus",
        description=f"Auto-sorts your inbox into your folders every pass.\n\n"
                    f"**Processed so far:** {processed} emails\n\n**Folders:**\n{folders}",
        color=GOLD, footer="Limitless · Mail OS · /mailcheck to run now", timestamp=True)


# ── scheduled / on-demand run ──

async def post_urgent_cards(send_channel_embed, run_blocking, results) -> int:
    """Post button cards for urgent/action emails into #mail-urgent. Bot-side."""
    from ICARUS import icarus_discord, mail_rules
    items = [c for c in icarus_discord._flatten(results)
             if c.get("importance") == "urgent" or c.get("action_required")]
    for c in items[:10]:
        folder = mail_rules.label_name(mail_rules.ICARUS_CATEGORY_MAP.get(c.get("category", "other"), "other"))
        mid = c.get("email_id", "")
        e = gold_embed(
            title=f"🔴 {(c.get('subject') or '(no subject)')[:80]}",
            description=(f"{(c.get('summary') or '')[:180]}\n\n"
                        f"**From:** {c.get('sender','')[:80]}\n**Filed in:** {folder}\n"
                        f"[Open in Gmail](https://mail.google.com/mail/u/0/#all/{mid})"),
            color=RED, footer="Icarus · tap a folder to move it", timestamp=True)
        await send_channel_embed("mail-urgent", e, view=urgent_view(mid) if mid else None)
    return len(items)


async def run_mail_pass(send_channel_embed, run_blocking, dry_run=False) -> dict:
    from ICARUS import mail_loop
    out = await run_blocking(mail_loop.run, dry_run)   # posts digest+log via webhook
    await post_urgent_cards(send_channel_embed, run_blocking, out.get("results", []))
    return out


# ── registration ──

def register(bot, helpers):
    H.update(helpers)
    require_founder = helpers["require_founder"]
    run_blocking = helpers["run_blocking"]
    embed_dict = helpers["embed_dict"]
    send_channel_embed = helpers["send_channel_embed"]

    try:
        bot.add_dynamic_items(MailButton)
    except Exception:  # noqa: BLE001 — older discord.py; non-fatal
        pass

    @bot.tree.command(name="mailbox", description="Show the Icarus mail auto-labeler status.")
    async def mailbox_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.send_message(embed=embed_dict(status_embed()), ephemeral=True)

    @bot.tree.command(name="mailcheck", description="Run an inbox auto-label pass now and post the digest.")
    async def mailcheck_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            out = await run_mail_pass(send_channel_embed, run_blocking, dry_run=False)
            await interaction.followup.send(
                f"Sorted **{out.get('processed',0)}** emails "
                f"({out.get('urgent',0)} urgent). See #inbox-digest.", ephemeral=True)
        except Exception as exc:  # noqa: BLE001
            await interaction.followup.send(
                f"Mail pass failed: `{exc}`\nIf this is an auth error, re-run "
                f"`python ICARUS/email_agent.py --auth primary_account`.", ephemeral=True)

    @bot.tree.command(name="relabel", description="Move an email to one of your folders by message id.")
    @app_commands.describe(message_id="Gmail message id (from the card's Open-in-Gmail link)",
                           folder="Destination folder")
    @app_commands.choices(folder=[app_commands.Choice(name=n, value=v) for n, v in _FOLDER_CHOICES])
    async def relabel_cmd(interaction, message_id: str, folder: app_commands.Choice[str]):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            name = await run_blocking(move_message, message_id.strip(), folder.value)
            await interaction.followup.send(f"↦ Moved to **{name}**.", ephemeral=True)
        except Exception as exc:  # noqa: BLE001
            await interaction.followup.send(f"Couldn't move it: `{exc}`", ephemeral=True)
