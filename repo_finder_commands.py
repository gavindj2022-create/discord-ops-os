#!/usr/bin/env python3
"""RepoFinder — Discord surface. Phone-first control over the repo-vetting agent.

Commands (all founder-gated):
    /findrepo <topic>   — search + vet on demand; posts the top verdict card with
                          🔒 Clone / 📌 Save / ✖ Dismiss buttons, lists alternatives.
    /repowatch <topic>  — add/remove a standing watchlist topic (steers the sweep).
    /repolib            — show the last vetted repos + the vault index path.

Design: the actual work lives in the `repo_finder` package. Imports are lazy +
defensive so a problem in repo_finder can never take down the live bot — if it
fails to load, the commands simply aren't added and the rest of the bot is fine.
Buttons run immediately (non-persistent view); the vault note + card persist
regardless of the view's lifetime.
"""

import sys
from pathlib import Path

import discord
from discord import app_commands

# repo_finder lives one level up (AGENTS/repo_finder). Add the vault root so the
# package imports cleanly as AGENTS.repo_finder.*
_VAULT_ROOT = Path(__file__).resolve().parents[2]
if str(_VAULT_ROOT) not in sys.path:
    sys.path.insert(0, str(_VAULT_ROOT))

H = {}


def _load_repo_finder():
    """Import the package lazily. Returns the modules or None on failure."""
    try:
        from AGENTS.repo_finder import worker, vault, clone, discovery
        from AGENTS.repo_finder import repo_finder_config as cfg
        return {"worker": worker, "vault": vault, "clone": clone,
                "discovery": discovery, "cfg": cfg}
    except Exception as exc:  # noqa: BLE001 — never break bot startup
        print(f"[repo-finder] command load skipped: {exc}")
        return None


def _result_embed(result: dict):
    """Build a summary embed from a worker.run_pass result."""
    n = result["new_repos"]
    topics = ", ".join(result.get("topics", [])) or "—"
    title = f"🔎 RepoFinder — {n} new repo(s)"
    if n == 0:
        desc = (f"No new candidates for **{topics}** — everything found is already "
                f"in your Repo Library (or the search came up empty).")
    else:
        lines = []
        for v in result["verdicts"][:6]:
            lines.append(f"{v['emoji']} **`{v['full_name']}`**\n"
                         f"　{v['one_liner'][:90]}")
        lines.append(f"\n📚 Saved to your vault → `_Repo Library.md`")
        desc = "\n".join(lines)
    color = 0xE8B923  # GenTIC gold
    if result["verdicts"]:
        top = result["verdicts"][0]["emoji"]
        color = {"🟢": 0x27C93F, "🟡": 0xE8B923, "🔴": 0xE0413E}.get(top, color)
    return discord.Embed(title=title, description=desc[:4000], color=color)


class RepoCardView(discord.ui.View):
    """🔒 Clone / 📌 Save / ✖ Dismiss for the top vetted repo (non-persistent)."""

    def __init__(self, full_name: str, key: str, is_founder, run_blocking, rf):
        super().__init__(timeout=900)
        self.full_name = full_name
        self.key = key
        self._is_founder = is_founder
        self._run_blocking = run_blocking
        self._rf = rf

    async def _guard(self, interaction) -> bool:
        if self._is_founder and not self._is_founder(interaction.user):
            await interaction.response.send_message("Founder only.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Clone (quarantine)", emoji="🔒",
                       style=discord.ButtonStyle.primary)
    async def clone_btn(self, interaction, button):
        if not await self._guard(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            path = await self._run_blocking(
                self._rf["clone"].quarantine_clone, self.full_name)
            await interaction.followup.send(
                f"🔒 Cloned `{self.full_name}` into quarantine (no install scripts run):\n"
                f"`{path}`", ephemeral=True)
        except Exception as exc:  # noqa: BLE001
            await interaction.followup.send(f"Clone failed: {exc}", ephemeral=True)

    @discord.ui.button(label="Saved ✓", emoji="📌", style=discord.ButtonStyle.secondary)
    async def save_btn(self, interaction, button):
        if not await self._guard(interaction):
            return
        await interaction.response.send_message(
            f"📌 `{self.full_name}` is already in your Repo Library "
            f"(`repos/{self.key}.md` + card). Nothing else to do.", ephemeral=True)

    @discord.ui.button(label="Dismiss", emoji="✖", style=discord.ButtonStyle.danger)
    async def dismiss_btn(self, interaction, button):
        if not await self._guard(interaction):
            return
        try:
            await interaction.message.delete()
        except Exception:  # noqa: BLE001
            await interaction.response.send_message("Dismissed.", ephemeral=True)


def register(bot, helpers):
    H.update(helpers)
    require_founder = helpers["require_founder"]
    run_blocking = helpers["run_blocking"]
    is_founder = helpers.get("is_founder")

    rf = _load_repo_finder()
    if rf is None:
        print("[repo-finder] commands NOT registered (package unavailable).")
        return

    @bot.tree.command(name="findrepo",
                      description="Find + safety-vet GitHub repos for a topic, with a visual card.")
    @app_commands.describe(topic="What kind of repo/tool you're looking for")
    async def findrepo_cmd(interaction, topic: str):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(thinking=True)
        result = await run_blocking(
            lambda: rf["worker"].run_pass(topics=[topic], include_trending=False))
        embed = _result_embed(result)
        view = None
        if result["verdicts"]:
            top = result["verdicts"][0]
            view = RepoCardView(top["full_name"], top["key"], is_founder,
                                run_blocking, rf)
        await interaction.followup.send(embed=embed, view=view)

    @bot.tree.command(name="repowatch",
                      description="Add or remove a standing RepoFinder watchlist topic.")
    @app_commands.describe(topic="Topic to watch", action="add or remove")
    @app_commands.choices(action=[
        app_commands.Choice(name="add", value="add"),
        app_commands.Choice(name="remove", value="remove"),
    ])
    async def repowatch_cmd(interaction, topic: str, action: str = "add"):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        msg = await run_blocking(_edit_watchlist, rf, topic, action)
        await interaction.followup.send(msg, ephemeral=True)

    @bot.tree.command(name="repolib",
                      description="Show your recently vetted repos + the vault library path.")
    async def repolib_cmd(interaction):
        if not await require_founder(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        embed = await run_blocking(_library_embed, rf)
        await interaction.followup.send(embed=embed, ephemeral=True)

    print("[repo-finder] commands registered: /findrepo /repowatch /repolib")


def _edit_watchlist(rf, topic: str, action: str) -> str:
    """Add/remove a bullet in _Watchlist.md. Returns a status line."""
    path = rf["cfg"].watchlist_path()
    topic = topic.strip()
    if not path.exists():
        rf["cfg"].ensure_dirs()
        path.write_text("# Watchlist\n\nRepoFinder sweeps these topics.\n\n",
                        encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    norm = topic.lower()
    existing = [i for i, ln in enumerate(lines)
                if ln.strip().lstrip("-* ").strip().lower() == norm]
    if action == "remove":
        if not existing:
            return f"`{topic}` wasn't on the watchlist."
        for i in reversed(existing):
            lines.pop(i)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return f"🗑️ Removed **{topic}** from the watchlist."
    if existing:
        return f"**{topic}** is already on the watchlist."
    lines.append(f"- {topic}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"✅ Added **{topic}** to the watchlist. It'll be swept twice daily."


def _library_embed(rf):
    ledger = rf["vault"].load_ledger()
    repos = list(ledger.get("repos", {}).values())
    repos.sort(key=lambda r: r.get("vetted_at") or "", reverse=True)
    counts = {"🟢": 0, "🟡": 0, "🔴": 0}
    for r in repos:
        counts[r.get("emoji", "🟡")] = counts.get(r.get("emoji", "🟡"), 0) + 1
    lines = [f"**{len(repos)}** vetted · 🟢 {counts['🟢']} · 🟡 {counts['🟡']} · 🔴 {counts['🔴']}\n"]
    for r in repos[:12]:
        lines.append(f"{r.get('emoji','🟡')} `{r['full_name']}` — {r.get('one_liner','')[:60]}")
    lines.append(f"\n📚 Full index: `{rf['cfg'].index_path()}`")
    return discord.Embed(title="📚 Repo Library",
                         description="\n".join(lines)[:4000], color=0xE8B923)
