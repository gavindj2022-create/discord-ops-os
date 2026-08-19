"""Finance OS slash commands, modal, and close-card buttons for the Limitless bot.

Kept out of alfred_bot.py to stay lean. alfred_bot imports this and calls
`register(bot, helpers)` once, passing the shared helpers (require_founder,
run_blocking, send_long_followup, discord_embed_from_dict, send_channel_embed,
FounderActionView). Renders engine dicts from AGENTS.finance_agent into gold
embeds matching the rest of the OS.
"""

import sys
from datetime import date
from pathlib import Path

import discord
from discord import app_commands

from discord_lib import embed as gold_embed

# Make the finance_agent package importable (vault root on path).
_VAULT = Path(__file__).parent.parent.parent
if str(_VAULT) not in sys.path:
    sys.path.insert(0, str(_VAULT))

from AGENTS.finance_agent import (  # noqa: E402
    finance_config as fcfg,
    ingest as fin_ingest,
    ledger as fin_ledger,
    statements as fin_statements,
    variance as fin_variance,
    reconcile as fin_reconcile,
    close as fin_close,
    finance_ai,
)

GREEN = 0x27AE60
RED = 0xE74C3C
BLUE = 0x2F80ED

# Helpers injected by register(); the modal/view classes read from here.
H = {}

ENTITY_CHOICES = [
    app_commands.Choice(name="All ventures", value="all"),
    app_commands.Choice(name="🏢 Agency", value="agency"),
    app_commands.Choice(name="🏠 STR / real estate", value="str"),
    app_commands.Choice(name="📈 Trading", value="trading"),
    app_commands.Choice(name="🏡 Personal", value="personal"),
]

LEDGER_ENTITY_CHOICES = [
    app_commands.Choice(name="🏢 Agency", value="agency"),
    app_commands.Choice(name="🏡 Personal", value="personal"),
]


def _this_month() -> str:
    return date.today().strftime("%Y-%m")


def money(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    sign = "-" if v < 0 else ""
    return f"{sign}${abs(v):,.2f}"


def _net_color(v) -> int:
    return GREEN if v >= 0 else RED


# ── render: engine dict -> embed dict ──

def pnl_embed(data: dict) -> dict:
    month = data.get("month", "")
    kind = data.get("kind")

    if kind == "snapshot":  # trading
        if not data.get("available"):
            return gold_embed(title="📈 Trading — snapshot",
                              description="Live quotes unavailable right now.", color=BLUE)
        return gold_embed(
            title=f"📈 Trading — snapshot ({month})",
            description=f"Market value **{money(data['value'])}**\n"
                        f"Day P/L **{money(data['day_pl'])}** (`{data['day_pct']:+.2f}%`)",
            color=_net_color(data["day_pl"]),
            footer="Limitless · Finance · trading is market value, not monthly income",
        )

    if kind == "combined":  # all
        be = data.get("by_entity", {})
        fields = [
            {"name": "Revenue", "value": money(data["revenue"]), "inline": True},
            {"name": "Expenses", "value": money(data["total_expenses"]), "inline": True},
            {"name": "Net", "value": f"**{money(data['net'])}**", "inline": True},
            {"name": "By venture",
             "value": (f"🏢 Agency net  {money(be.get('agency', 0))}\n"
                       f"🏡 Personal net  {money(be.get('personal', 0))}\n"
                       f"🏠 STR revenue  {money(be.get('str', 0))}"),
             "inline": False},
        ]
        if data.get("uncategorized"):
            fields.append({"name": "⚠ Needs attention",
                           "value": f"{data['uncategorized']} uncategorized — run `/logexpense` or recategorize.",
                           "inline": False})
        return gold_embed(title=f"💰 All ventures — P&L {month}",
                          fields=fields, color=_net_color(data["net"]), timestamp=True)

    if kind == "str":
        if not data.get("available"):
            return gold_embed(title=f"🏠 STR — P&L {month}",
                              description="STR sheet unavailable (run Steve's Google auth).", color=BLUE)
        prop_lines = "\n".join(f"• {k}: {money(v)}" for k, v in data.get("by_property", {}).items()) or "—"
        return gold_embed(
            title=f"🏠 STR / real estate — {month}",
            fields=[
                {"name": "Booking revenue (net payout)", "value": f"**{money(data['revenue'])}**", "inline": True},
                {"name": "Bookings", "value": str(data.get("bookings", 0)), "inline": True},
                {"name": "By property", "value": prop_lines, "inline": False},
            ],
            color=GREEN, footer="Limitless · Finance · " + data.get("note", ""), timestamp=True)

    # ledger entity
    exp = data.get("expenses_by_category", {})
    exp_lines = "\n".join(f"• {cat}: {money(v)}" for cat, v in list(exp.items())[:8]) or "—"
    fields = [
        {"name": "Revenue", "value": money(data["revenue"]), "inline": True},
        {"name": "Expenses", "value": money(data["total_expenses"]), "inline": True},
        {"name": "Net", "value": f"**{money(data['net'])}**  ·  {data['margin_pct']:.0f}% margin", "inline": True},
        {"name": "Expense breakdown", "value": exp_lines, "inline": False},
    ]
    if data.get("uncategorized"):
        fields.append({"name": "⚠ Uncategorized",
                       "value": f"{data['uncategorized']} txn(s) need a category.", "inline": False})
    emoji = fcfg.entity_emoji(data["entity"])
    return gold_embed(title=f"{emoji} {data['display']} — P&L {month}",
                      fields=fields, color=_net_color(data["net"]),
                      footer=f"Limitless · Finance · {data.get('transactions', 0)} txns", timestamp=True)


def cashflow_embed(data: dict) -> dict:
    emoji = fcfg.entity_emoji(data["entity"])
    return gold_embed(
        title=f"{emoji} {data['display']} — cash flow {data['month']}",
        fields=[
            {"name": "Inflow", "value": money(data["inflow"]), "inline": True},
            {"name": "Outflow", "value": money(data["outflow"]), "inline": True},
            {"name": "Net", "value": f"**{money(data['net'])}**", "inline": True},
        ],
        color=_net_color(data["net"]), timestamp=True)


def networth_embed(data: dict) -> dict:
    lines = []
    for c in data["components"]:
        lines.append(f"{c['label']}  ·  **{money(c['value'])}**")
    notes = []
    if not data["trading_available"]:
        notes.append("trading quotes offline")
    if not data["str_available"]:
        notes.append("STR sheet offline")
    desc = "\n".join(lines) + f"\n\n**Total position  ·  {money(data['total'])}**"
    if data.get("day_pl"):
        desc += f"\nTrading day P/L  {money(data['day_pl'])}"
    return gold_embed(
        title="💎 Net worth — four-venture roll-up",
        description=desc, color=_net_color(data["total"]),
        footer="Limitless · Finance" + (f" · {', '.join(notes)}" if notes else ""),
        timestamp=True)


def variance_embed(data: dict) -> dict:
    rev = data["revenue"]
    lines = []
    for r in data["rows"][:10]:
        mark = "🔺" if r["over"] else "🔻"
        flag = " ⚠" if r["flag"] else ""
        lines.append(f"{mark} {r['category']}: {money(r['actual'])} / {money(r['budget'])} "
                     f"(`{r['pct']:+.0f}%`){flag}")
    fields = [
        {"name": "Revenue vs target",
         "value": f"{money(rev['actual'])} / {money(rev['target'])} (`{rev['pct']:+.0f}%`)",
         "inline": False},
        {"name": "Spend by category (actual / budget)", "value": "\n".join(lines) or "No budget set yet.",
         "inline": False},
    ]
    flagged = data.get("flagged", [])
    if flagged:
        fields.append({"name": f"⚠ {len(flagged)} flagged (>{data['threshold_pct']:.0f}%)",
                       "value": ", ".join(r["category"] for r in flagged), "inline": False})
    emoji = fcfg.entity_emoji(data["entity"])
    return gold_embed(title=f"{emoji} {data['display']} — variance {data['month']}",
                      fields=fields, color=BLUE, timestamp=True)


def reconcile_embed(data: dict) -> dict:
    only_file = data["only_in_file"]
    only_ledger = data["only_in_ledger"]
    color = GREEN if data["balanced"] else 0xEF9F27
    file_lines = "\n".join(f"• {t['date']} {t['description'][:30]} {money(t['amount'])}"
                           for t in only_file[:8]) or "none"
    ledger_lines = "\n".join(f"• {t['date']} {t.get('description', '')[:30]} {money(t['amount'])}"
                             for t in only_ledger[:8]) or "none"
    return gold_embed(
        title=f"🔗 Reconcile {data['display']} — {data['file']}",
        description=f"**{data['matched']}** matched · months: {', '.join(data['months']) or '—'}",
        fields=[
            {"name": f"🟠 In export, not booked ({len(only_file)})", "value": file_lines, "inline": False},
            {"name": f"🔵 Booked, not in export ({len(only_ledger)})", "value": ledger_lines, "inline": False},
        ],
        color=color, timestamp=True)


def close_embed(data: dict) -> dict:
    bar = H["progress_bar"](data["score_pct"]) if H.get("progress_bar") else ""
    lines = []
    for s in data["steps"]:
        icon = "✅" if s["done"] else "⬜"
        lines.append(f"{icon} {s['label']} — {s['detail']}")
    lock = " 🔒 LOCKED" if data["locked"] else ""
    return gold_embed(
        title=f"🧾 Month-end close — {data['month']}{lock}",
        description=f"{bar}  **{data['score_pct']}%** ({data['done']}/{data['total']})\n\n" + "\n".join(lines),
        color=GREEN if data["score_pct"] == 100 else BLUE,
        footer="Limitless · Finance · tap a button below", timestamp=True)


def ingest_summary_embed(results: list) -> dict:
    if not results:
        return gold_embed(title="📥 Books inbox", description="Inbox clear — nothing new to ingest.", color=BLUE)
    total_added = sum(r.get("added", 0) for r in results)
    total_uncat = sum(r.get("uncategorized", 0) for r in results)
    lines = []
    for r in results:
        if r.get("error"):
            lines.append(f"⚠ {r['file']}: {r['error']}")
        else:
            lines.append(f"• {r['file']} → {r['entity']}: +{r['added']} rows "
                         f"({money(r['income'])} in / {money(r['expense'])} out)")
    desc = "\n".join(lines)
    if total_uncat:
        desc += f"\n\n⚠ {total_uncat} uncategorized — recategorize or `/logexpense`."
    return gold_embed(title=f"📥 Ingested {total_added} new transaction(s)",
                      description=desc, color=GREEN if total_added else BLUE, timestamp=True)


# ── modal ──

class LogExpenseModal(discord.ui.Modal, title="Log a transaction"):
    amount = discord.ui.TextInput(label="Amount (+income, -expense)", placeholder="-49.99", max_length=20)
    description = discord.ui.TextInput(label="Description", placeholder="OpenAI subscription", max_length=120)
    category = discord.ui.TextInput(label="Category (optional — auto if blank)", required=False, max_length=40)
    entity = discord.ui.TextInput(label="Entity: agency or personal", placeholder="agency",
                                  required=False, max_length=20)

    async def on_submit(self, interaction: discord.Interaction):
        if not await H["require_founder"](interaction):
            return
        ent = (str(self.entity).strip().lower() or "agency")
        if ent not in fcfg.LEDGER_ENTITIES:
            ent = "agency"
        amt = fcfg.parse_money(str(self.amount))
        desc = str(self.description).strip()
        cat = str(self.category).strip() or fcfg.categorize(desc, ent)
        txn = {
            "date": date.today().isoformat(), "entity": ent, "account": "Manual",
            "description": desc, "amount": round(amt, 2), "category": cat,
            "source": "Manual", "file": "manual",
        }
        await H["run_blocking"](fin_ledger.append_transactions, ent, [txn])
        await interaction.response.send_message(
            f"Logged to **{fcfg.entity_display(ent)}**: {desc} {money(amt)} → _{cat}_", ephemeral=True)


# ── close-card buttons ──

class FinanceCloseView(discord.ui.View):
    def __init__(self, month: str):
        super().__init__(timeout=None)
        self.month = month

    @discord.ui.button(label="Ingest now", emoji="📥", style=discord.ButtonStyle.secondary, row=0)
    async def ingest_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await H["require_founder"](interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        results = await H["run_blocking"](fin_ingest.sweep_all)
        await interaction.followup.send(
            embed=H["embed_dict"](ingest_summary_embed(results)), ephemeral=True)

    @discord.ui.button(label="Generate P&L", emoji="📊", style=discord.ButtonStyle.secondary, row=0)
    async def pnl_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await H["require_founder"](interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        data = await H["run_blocking"](fin_statements.pnl, "all", self.month)
        await H["run_blocking"](fin_close.set_step, self.month, "statements_generated", True)
        await interaction.followup.send(embed=H["embed_dict"](pnl_embed(data)), ephemeral=True)

    @discord.ui.button(label="Explain variance", emoji="🧠", style=discord.ButtonStyle.primary, row=0)
    async def explain_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await H["require_founder"](interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        text = await H["run_blocking"](finance_ai.explain_variance, "agency", self.month)
        await H["send_long_followup"](interaction, f"🧠 **Agency variance — {self.month}**\n\n{text}")

    @discord.ui.button(label="Lock month", emoji="🔒", style=discord.ButtonStyle.danger, row=1)
    async def lock_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await H["require_founder"](interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        data = await H["run_blocking"](fin_close.lock_month, self.month)
        await interaction.followup.send(embed=H["embed_dict"](close_embed(data)),
                                        view=FinanceCloseView(self.month), ephemeral=True)


# ── scheduled-post builders (called from alfred_bot.post_scheduled_job) ──

async def post_weekly_pnl(send_channel_embed, run_blocking):
    data = await run_blocking(fin_statements.pnl, "all", _this_month())
    await send_channel_embed("statements", pnl_embed(data))


async def post_month_close(send_channel_embed, run_blocking):
    month = _this_month()
    data = await run_blocking(fin_close.status, month)
    await send_channel_embed("month-close", close_embed(data), view=FinanceCloseView(month))


async def post_inbox_sweep(send_channel_embed, run_blocking):
    results = await run_blocking(fin_ingest.sweep_all)
    if any(r.get("added") for r in results):
        await send_channel_embed("books-inbox", ingest_summary_embed(results))
    return results


# ── registration ──

def register(bot, helpers):
    """Wire all finance slash commands onto the bot. helpers carries the shared
    alfred_bot utilities so this module stays decoupled."""
    H.update(helpers)
    require_founder = helpers["require_founder"]
    run_blocking = helpers["run_blocking"]
    send_long_followup = helpers["send_long_followup"]
    embed_dict = helpers["embed_dict"]

    @bot.tree.command(name="pnl", description="Income statement (P&L) for a venture and month.")
    @app_commands.describe(entity="Which venture", month="YYYY-MM (default: this month)")
    @app_commands.choices(entity=ENTITY_CHOICES)
    async def pnl_command(interaction, entity: app_commands.Choice[str] = None, month: str = None):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        ent = entity.value if entity else "all"
        data = await run_blocking(fin_statements.pnl, ent, month or _this_month())
        await interaction.followup.send(embed=embed_dict(pnl_embed(data)), ephemeral=True)

    @bot.tree.command(name="cashflow", description="Cash flow (in/out/net) for a venture and month.")
    @app_commands.describe(entity="Which venture", month="YYYY-MM (default: this month)")
    @app_commands.choices(entity=ENTITY_CHOICES)
    async def cashflow_command(interaction, entity: app_commands.Choice[str] = None, month: str = None):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        ent = entity.value if entity else "agency"
        data = await run_blocking(fin_statements.cashflow, ent, month or _this_month())
        await interaction.followup.send(embed=embed_dict(cashflow_embed(data)), ephemeral=True)

    @bot.tree.command(name="networth", description="Four-venture net-worth roll-up.")
    async def networth_command(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        data = await run_blocking(fin_statements.networth)
        await interaction.followup.send(embed=embed_dict(networth_embed(data)), ephemeral=True)

    @bot.tree.command(name="variance", description="Budget vs actual for a venture; deep adds a Claude narrative.")
    @app_commands.describe(entity="Agency or personal", month="YYYY-MM", deep="Add Claude narrative analysis")
    @app_commands.choices(entity=LEDGER_ENTITY_CHOICES)
    async def variance_command(interaction, entity: app_commands.Choice[str] = None,
                               month: str = None, deep: bool = False):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        ent = entity.value if entity else "agency"
        m = month or _this_month()
        data = await run_blocking(fin_variance.variance, ent, m)
        await interaction.followup.send(embed=embed_dict(variance_embed(data)), ephemeral=True)
        if deep:
            text = await run_blocking(finance_ai.explain_variance, ent, m)
            await send_long_followup(interaction, f"🧠 **{data['display']} variance — {m}**\n\n{text}")

    @bot.tree.command(name="reconcile", description="Reconcile the latest export in an inbox against the ledger.")
    @app_commands.describe(entity="Agency or personal")
    @app_commands.choices(entity=LEDGER_ENTITY_CHOICES)
    async def reconcile_command(interaction, entity: app_commands.Choice[str] = None):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        ent = entity.value if entity else "agency"

        def _run():
            inbox = Path(fcfg.inbox_dir(ent))
            files = sorted([f for f in inbox.glob("*") if f.suffix.lower() in (".csv", ".xlsx", ".xls")],
                           key=lambda f: f.stat().st_mtime, reverse=True)
            if not files:
                return None
            return fin_reconcile.reconcile_ledger_vs_file(ent, files[0])

        data = await run_blocking(_run)
        if not data:
            await interaction.followup.send(
                f"No export files in `Finance/_inbox/{ent}/` to reconcile.", ephemeral=True)
            return
        await interaction.followup.send(embed=embed_dict(reconcile_embed(data)), ephemeral=True)

    @bot.tree.command(name="close", description="Month-end close checklist with buttons.")
    @app_commands.describe(month="YYYY-MM (default: this month)")
    async def close_command(interaction, month: str = None):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        m = month or _this_month()
        data = await run_blocking(fin_close.status, m)
        await interaction.followup.send(embed=embed_dict(close_embed(data)),
                                        view=FinanceCloseView(m), ephemeral=True)

    @bot.tree.command(name="logexpense", description="Log a one-off transaction into the ledger.")
    async def logexpense_command(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.send_modal(LogExpenseModal())

    @bot.tree.command(name="ingest", description="Process dropped files in the finance inboxes now.")
    async def ingest_command(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        results = await run_blocking(fin_ingest.sweep_all)
        await interaction.followup.send(embed=embed_dict(ingest_summary_embed(results)), ephemeral=True)

    @bot.tree.command(name="budget", description="View or set a monthly budget target for a venture.")
    @app_commands.describe(entity="Agency or personal", category="Category, or 'revenue' for revenue target",
                           amount="Monthly target (omit to just view)")
    @app_commands.choices(entity=LEDGER_ENTITY_CHOICES)
    async def budget_command(interaction, entity: app_commands.Choice[str] = None,
                             category: str = None, amount: float = None):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        ent = entity.value if entity else "agency"
        if category and amount is not None:
            await run_blocking(fin_variance.set_budget, ent, category, amount)
        data = await run_blocking(fin_variance.load_budget, ent)
        cats = "\n".join(f"• {k}: {money(v)}" for k, v in data["categories"].items()) or "none set"
        e = gold_embed(
            title=f"{fcfg.entity_emoji(ent)} {fcfg.entity_display(ent)} — monthly budget",
            description=f"Revenue target: **{money(data['revenue_target'])}**\n\n{cats}",
            footer="Set with: /budget entity category amount", color=BLUE)
        await interaction.followup.send(embed=embed_dict(e), ephemeral=True)
