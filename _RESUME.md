# Limitless Discord Hub — Resume / Handoff

**Open this in a new terminal to pick up exactly where we left off.**
Say: *"Alfred, read AGENTS/limitless_discord/_RESUME.md and continue."*

Code dir: `C:\Users\ninja\Gavs Brain\Gavs Brain\AGENTS\limitless_discord\`
Server: **Limitless** (discord.gg/JvU2xe7m) · Guild ID in `ids.json`
Status (2026-08-11): **five-lane Minimal OS LIVE**, 87 slash commands, 320/320 tests pass. Routine bot/webhook posts are hard-silent; only critical `#alerts` may push.

> **2026-07-27 — founder surface collapsed and verified.** The live working
> category is `⚡ limitless os`: `#command`, `#daily`, `#money`, `#capture`,
> `#alerts`. Twenty-nine merged-away founder channels are preserved in archive;
> Dev/Sales/Course/client surfaces and logs were not moved. Runtime routing is
> centralized in `minimal_os_routes.py`. Dry run/apply/check/restore live in
> `build_minimal_os.py`. Exact restore manifest:
> `backups/minimal_os_20260727-104432.json`. Full handoff:
> `Projects/Limitless Discord Hub/Limitless Discord OS - Five-Lane Migration 2026-07-27.md`.

> **2026-06-17 — 💰 Finance OS built (Claude Finance plugin → Discord).** New
> `AGENTS/finance_agent/` package + finance layer wired into the bot. 9 new slash
> commands (`/pnl /cashflow /networth /variance /reconcile /close /logexpense
> /budget /ingest`), a 💰 finance category (4 channels), close-card buttons, a
> log-expense modal, weekly-P&L + month-close scheduled posts, and a 5-min inbox
> auto-sweep. Covers all 4 ventures: agency + personal (local JSON ledgers from
> dropped CSV/Excel), STR (reads Steve's master Sheet), trading (portfolio.json).
> Hybrid: deep `/variance ... deep:true` routes to Claude via `model_router`.
> Engine 10/10 tests pass; `alfred_bot` imports clean with all 53 commands.
>
> **GO-LIVE (2 manual steps):**
> 1. `python build_finance_section.py --apply`  (creates the 💰 finance channels +
>    webhooks, writes ids.json — run build_personal_section first if Founder role missing)
> 2. Restart bot with `ALFRED_DISCORD_AUTO_POST=1` to sync the 9 new commands.
>
> Drop exports into `Finance/_inbox/agency/` or `Finance/_inbox/personal/`. STR
> live P&L needs Steve's Google auth; trading P&L needs live Yahoo (both degrade
> gracefully). Optional: set budgets with `/budget`. Tests:
> `python -m pytest AGENTS/finance_agent/test_finance.py -q`.

---

## What's built

### 1. The server + Operating Hub
Live Discord is now an emoji-led **Alfred/Olivia Operating Hub**:
`🚀 start here`, `🧠 alfred command`, `📥 capture`, `💼 work`, `📈 money + markets`, `🧬 personal os`, `🎬 media studio`, `⚙️ system`, and `🗄 archive`.
Every OS channel has a pinned guide card. Low-signal/duplicate rooms were archived, not deleted: `🗄-daily-brief`, `🗄-general`, `🗄-wins`, `🗄-ideas`.
Roles: Founder / Team / Bot / Client.

### 1b. Operating loops backend (`operating_loops.py`)
- `/mission` shows/posts the daily Mission Control card, logs shipped work, and saves shutdown reviews.
- `/watchtower` checks live local Alfred/Olivia/agent helper process state and can post a private status card.
- `/deploy` creates an agent deployment prompt under `Work_OS/Agent Deployments/` and records the queue.
- `/xp` shows the XP/gold/streak layer or manually awards XP.
- `/triage` routes raw captures into task, reminder, note, idea, or archive vault files with XP.

### 2. Alfred bot (`alfred_bot.py`) — multi-model brain
- Routes through **`model_router.py`** (config `routing_rules.json`): **Claude CLI** (Claude plan), **Codex CLI** (ChatGPT/Codex plan), **GPT API** fallback.
- Auto-routes by context: code/vault→Claude, writing/brainstorm→Codex. Auto-failover on rate-limit (verified live).
- Answers in founder channels, `🤖-alfred`, new `🎙️-olivia`, **DMs from Gav, and @mentions** → Apple Watch path (native Discord voice-reply).
- `/model` switches/views the model; replies carry a subtle `via <model>` tag.

### 3. Live portfolio + market brief (`portfolio.py` + `portfolio.json`)
- Live Yahoo quotes (no API key). Bold tickers/prices, color markers, per-holding value, **total + day P/L**, per-mover news.
- Holdings editable in `portfolio.json`. ⚠ **VU** has no Yahoo symbol — shows "unavailable" (need real ticker).

### 4. Health + notes charts (`chart_state.py`)
- `/chart` = block-bar charts (sleep/mood/energy/stress/workout/weight) with dated rows + sparkline trend.
- `/notes` = recent notes with dates. Health check-in button now feeds the charts.

### 5. Olivia got Codex too (`OLIVIA/olivia_core.py`)
- `query_codex()` added; codex in `route_to_ai()` + fallback chain. Voice/Telegram writing → Codex plan.

### 6. Limitless Forms lead alerts (staged)
- `OneDrive/Desktop/Limitless Forms/src/index.js` posts to #leads on submit. Needs Worker secret `DISCORD_LEADS_WEBHOOK` at forms go-live.

---

## Run / operate

```bash
# Restart the bot (auto-post founder briefs ON):
start_founder_os_bot_auto.bat          # or: ALFRED_DISCORD_AUTO_POST=1 python alfred_bot.py

# Tests:
python -m pytest -q                    # 84 pass

# Codex CLI (installed, logged in via ChatGPT):
codex exec -s read-only --ignore-user-config --ephemeral -o out.txt "prompt"
```
Config files (local only): `config.json` (bot token), `ids.json`, `webhooks.json`, `routing_rules.json`, `portfolio.json`.
Bot process: one `python alfred_bot.py`. Restarting needs auto-mode approval.

## Slash commands (34)
brief · status · market · **portfolio** · news · ask · vault · **model** · reminder · note · **notes** · idea · trade · money · health · done · dump · **chart** · signals · ipo · clients · buttons · schedule · **mission** · **watchtower** · **deploy** · **xp** · **triage** · media · script · generate · publish · media-stats · alert

---

## Open / next
1. **VU ticker** — confirm the real symbol (no Yahoo "VU"); then wire in.
2. **Portfolio alerts** — ping when a holding moves >X% or hits a price (not built).
3. **Auto-post market brief** during market hours (not scheduled yet).
4. Phase 2b: hands-free "Hey Siri, ask Alfred" — needs public endpoint (Cloudflare Tunnel / n8n).
5. Team `#ask-alfred` (business folders only, never personal data).
6. GenTIC OS mirror boards (`gentic_sync.py`, backend port 7777).
7. iPhone/n8n bridge built but **paused** per Gav.

Full runbook: `Projects/Limitless Discord Hub/Hub.md`. Memory: `project_limitless_discord.md`.
