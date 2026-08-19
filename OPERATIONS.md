# Limitless Discord Hub — Operations Runbook

*Maintained by Alfred. Last updated 2026-08-14 (T2 QUIET notification reset).*

## How the bot runs

The Discord OS (`alfred_bot.py`) runs 24/7 under a supervisor with **no visible window**:

```
Task Scheduler ("Alfred Discord Bot (always on)", at logon)
  └─ wscript.exe run_hidden.vbs          ← hides the window (style 0)
       └─ run_alfred_bot_forever.bat     ← supervisor: relaunches bot on crash
            └─ python alfred_bot.py      ← the bot (ALFRED_DISCORD_AUTO_POST=1)
```

- Crash → supervisor relaunches (15s delay; 60s if it crashed within 2 min of launch) and pings #alerts.
- **Never register a scheduled task that runs bare `python.exe`** — it pops a console. Always go through `run_hidden.vbs`.
- Batch-file gotcha (cost us hours 2026-07-05): **.bat files must be CRLF + ASCII.** LF-only line endings silently break `goto`/labels and `cd` lines. If a bat "runs but nothing happens," check line endings first.

## Start / stop / restart

| Action | How |
|--------|-----|
| Start (hidden, normal) | `start_alfred_bot_hidden.bat` — or `Start-ScheduledTask 'Alfred Discord Bot (always on)'` |
| Start (visible, debugging) | `start_alfred_bot.bat` / `start_founder_os_bot_auto.bat` |
| Stop (clean) | `/killalfred` in Discord (writes STOP.flag itself, then exits) |
| Stop (from shell) | Create `STOP.flag` **and kill the python process** — the flag only tells the supervisor not to relaunch; the running bot does not poll for it (verified 2026-07-06) |
| Restart (e.g. after code changes / cmd sync) | Stop as above, wait for supervisor exit in `bot_supervisor.log`, then start the scheduled task |

Note: the supervisor deletes a stale `STOP.flag` on startup, so starting always works.

## Scheduled tasks (all hidden via run_hidden.vbs)

| Task | Schedule | Wrapper | Log |
|------|----------|---------|-----|
| Alfred Discord Bot (always on) | at logon | `run_alfred_bot_forever.bat` | `bot_supervisor.log`, `alfred_bot.console.log` |
| Bella Demo Lead Monitor | every 10 min | `AGENTS\bella_agents\run_demo_monitor.bat` | `AGENTS\bella_agents\scripts\demo_monitor_state.json` |
| Hermes Telegram Gateway (always on) | at logon, **DISABLED** | `AGENTS\hermes_telegram\run_hermes_gateway_forever.bat` | `gateway_supervisor.log`, `hermes_gateway.console.log` |
| Icarus Mail Loop | every 30 min | `task_mail_loop.bat` | `ICARUS\mail_loop.task.log` |
| Limitless Discord Daily Brief | ~~8:00 AM~~ **DISABLED 2026-07-07** | `task_daily_brief.bat` | `daily_brief.task.log` |
| Limitless Discord Project Status | 9:00 AM | `task_project_status.bat` | `project_status.task.log` |
| Limitless Sales Weekly Scorecard | Mon 08:30 | `task_sales_scorecard.bat` → `sales_scorecard_post.py` | `sales_scorecard.task.log` |
| Limitless Weekly Lead Refresh | Mon 07:00, **repair owned by T5** | `AGENTS\steve_agent\sales\weekly_refresh.bat` | `AGENTS\steve_agent\sales\data\weekly_refresh.log` |
| Alfred Bot Watchdog | every 15 min | `task_watchdog.bat` → `watchdog_bot.py` | `watchdog.task.log` |
| Olivia HUD (always on) | at logon | `OLIVIA\run_olivia_hud_forever.bat` | `olivia_hud_supervisor.log`, `olivia_hud.console.log` |
| ReceiptVault Lite | every 5 min | `C:\Users\ninja\receiptvault-lite\run_receiptvault_hidden.vbs` | `C:\Users\ninja\receiptvault-lite\logs\scheduler.log` |

This table lists all 11 Alfred-owned tasks from the 2026-08-13 read-only task snapshot. T2 documents them here but does not alter Task Scheduler state.

History: until 2026-07-05 these ran bare `python.exe` (console popups every 30 min); Daily Brief + Project Status had malformed commands and never actually ran. All four rebuilt and verified 2026-07-05. **Daily Brief disabled 2026-07-07**: it duplicated the bot's 8:00 `morning_brief` and posted into the archived 🗄-daily-brief channel. Re-enable with `Enable-ScheduledTask 'Limitless Discord Daily Brief'` if ever needed.

## Notifications

`python loop_notify.py "message" <channel> <level>` is the low-level sender. `notify_gate.py` is the policy authority for every push:

1. No human decision or action means `LOG_ONLY`, with no Discord message.
2. Action that can wait beyond one hour means `DIGEST`, delivered silently.
3. Action within one hour that blocks one of today's three tasks means `PUSH`.

`#olivia` keeps quiet hours from 23:00 through 09:00 CT and a hard maximum of three pushes per day. Success notices, nominal checks, zero-sort mail passes, clean sweeps, and missing-plan notices are always `LOG_ONLY`. Critical `#alerts` events remain deduplicated and can bypass quiet hours.

Routine bot messages, webhook cards, and webhook file uploads carry Discord's
native `SUPPRESS_NOTIFICATIONS` flag. They do not produce phone banners even
when a user has `#daily` or `#money` set to **All Messages**. Only a
notification-policy-approved critical event in `#alerts` omits the silent flag
and may use `@here`.

## Five-lane Minimal Discord OS (2026-07-27)

The founder-facing surface is one category, `⚡ limitless os`, with five working
channels. The archive remains reversible; role-gated human areas and client
channels remain in place.

| Lane | Contract |
|---|---|
| `#command` | Alfred chat, slash commands, approvals, Mission Deck, background-job results. Ordinary text is chat; an image or `build:` / `forge:` starts the Forge. |
| `#daily` | Silent chronological feed: brand/media/morning briefs, launchpad, dashboard/project/outbound summaries, health, mail digest, organize pass, EOD review, usage rollup. |
| `#money` | Market/econ briefs, dashboards, watchlist, trade signals/logs, finance inboxes, P&L, month close, net worth. |
| `#capture` | Passive mobile inbox for notes, leads, and client context. `idea:` starts Idea-to-Quest; `build:` / `forge:` starts the Forge. |
| `#alerts` | Critical-only notification lane: watchdog/agent down, urgent mail, maintenance emergencies, budget circuit breakers. |

Preserved plumbing: `#logs`, `#private-logs`, and `#olivia-signals`. The iPhone
telemetry channel keeps the same channel/webhook IDs; only its parent category
changes to system. Dev Team, Sales Team, Course, `#clients`, `#project-feed`,
and `#outbound` are never moved by this migration.

Runtime routing is centralized in `minimal_os_routes.py`. Legacy keys and IDs
stay in `ids.json`; `ids.json["minimal_os"]["enabled"]` turns the five-lane
resolver on. This is what makes a Discord restore also restore runtime behavior
without rolling code backward.

```powershell
# Read-only live plan
python build_minimal_os.py

# Apply (writes public manifest + secret routing backup first)
python build_minimal_os.py --apply

# Verify live channels and every canonical/legacy webhook destination
python build_minimal_os.py --check

# Restore latest, or pass an exact manifest under backups/
python build_minimal_os.py --restore
python build_minimal_os.py --restore backups/minimal_os_YYYYMMDD-HHMMSS.json
```

Public restore manifests contain channel/category metadata but no webhook
tokens. Secret-bearing `ids.json` / `webhooks.json` snapshots live under
`passwords and keys/_secrets/limitless_discord_backups/`.

## Files in this folder

| File | Purpose |
|------|---------|
| `alfred_bot.py` | The Discord OS: 87 slash cmds (Founder OS, Council, Market Brief Pro, Finance OS…) |
| `run_alfred_bot_forever.bat` | Always-on supervisor (original pre-CRLF-fix copy: `.bak`) |
| `run_hidden.vbs` | Reusable no-window launcher for any command |
| `start_alfred_bot_hidden.bat` | Manual hidden start |
| `start_alfred_bot.bat` / `start_founder_os_bot*.bat` | Visible starts for debugging |
| `task_*.bat` | Scheduled-task wrappers (cd + log redirect) |
| `daily_brief.py` / `project_status.py` | 8am brief + 9am dashboard posters |
| `loop_notify.py` | Channel notification CLI |
| `minimal_os_routes.py` | Pure five-lane bot/webhook/scheduler routing contract |
| `build_minimal_os.py` | Live-derived, idempotent, reversible Minimal OS migration + checker |
| `start_media_worker.bat` | Media generation worker (Claude CLI) |

## Team hub (added 2026-07-06)

Role-gated areas for future hires, built by `build_team_section.py` (dry-run default, `--apply` to change Discord — same pattern as the finance/backbone builders).

**Roles:** `@Dev Team` (100000000000004444) · `@Sales Team` (100000000000005555). The old empty `@Team` role is deprecated — use the two specific roles.

**Categories** (hidden from @everyone; visible to Founder + the matching team role):
- 💻 dev team — #dev-onboarding, #dev-handbook (both read-only for the team), #dev-standup, #dev-work, #dev-help
- 📞 sales team — #sales-onboarding, #sales-handbook (read-only), #sales-pipeline, #sales-wins, #sales-help

**Command scope gate:** every slash command's `scope` in `discord_structure.APPLICATION_COMMANDS` is now enforced at runtime by a single `bot.tree.interaction_check` in `alfred_bot.py` (unknown commands = founder-only; non-founders get an ephemeral denial; blocks are syslogged). Founder-scope commands are additionally hidden from non-admin members in the Discord UI via `default_member_permissions`. New team commands should declare `"scope": "dev"`, `"sales"`, or `"team"`.

**Visibility audit / lockdown:** `python audit_permissions.py` prints a who-can-see-what table for every channel; `--apply` locks the `LOCKDOWN_CHANNELS` list founder-only (current overwrites are backed up to `permissions_backup_*.json` first; `--restore <file>` undoes it). #alerts was locked founder-only 2026-07-06; only #welcome and #announcements remain visible to non-founders.

**Hire-day checklist:**
1. Invite the hire (server invite → they land in #welcome).
2. Assign `@Dev Team` or `@Sales Team` manually (deliberate choice: no self-assign).
3. Verify from their account: they see only #welcome, #announcements, and their team category — no founder channels, no other team's category.
4. Point them at #dev-onboarding / #sales-onboarding (pinned handbook + first-week checklist).
5. Any founder command they try should return "restricted (founder-only)".

**Community Onboarding (optional, manual in Discord UI):** Server Settings → Enable Community (rules = #welcome, updates = #announcements) → Onboarding → default channels = #welcome + #announcements. If you add a "What's your role?" question, map it to channel visibility only — keep role granting manual.

## Market OS (added 2026-07-07)

The market layer around #market-brief / ☀️-personal-brief:

| Piece | File | What it does |
|-------|------|--------------|
| Signals engine | `trade_signals.py` + `signals_config.json` | Mean reversion (SPY/QQQ 15m z-score+RSI), momentum breakout (BTC 1h Donchian+volume), trend following (gold/oil daily EMA20/50+ADX). **Hard 1% stop on every card**; volatility-adjusted sizing. Per-bar dedupe in `signals_state.json` = no spam. Fresh signals post silently to `#money`; inspect them on demand without a phone push. |
| Patterns | `patterns.py` | Golden/death cross, 52-week extremes, Bollinger squeeze, RSI extremes, trend structure, volume spikes, gaps — every hit carries a plain-English meaning line. |
| Dashboard | `market_dashboard.py` | One-page dark HTML dashboard (gauges, tracker, signals, patterns, boom/crash, portfolio, news, clickable links). Saved to vault `Dashboard/Market Dashboard.html` + posted to #market-brief (embed + HTML attachment) at 07:50 and 16:20 via the bot scheduler. Manual: `python market_dashboard.py --post`. |
| News sources | `news_sources.json` | Toggleable feeds (flip `enabled`): core RSS + Reddit (WSB/stocks), trader watch (Kobeissi, Unusual Whales), Substacks (Kyla Scanlon, Doomberg, Pomp…). Reddit/Substack Atom feeds supported. |
| Setups page | `market_pages.setups_embed` | New ⚡ page 2/9 in `/marketbrief`: main tracker state, live signals, patterns, risk rules, glossary. |
| Minimal hub | `build_minimal_hub.py` | Archives low-signal channels into 🗄 archive (reversible; backup JSON + `--restore`). Applied 2026-07-07: forms, websites, resources, media-ideas, organize-log, mail-log. |

**Notification scheme:** routine news, dashboards, briefs, trade signals, and operational cards are hard-silent at the Discord message level. `@here` is reserved for critical `#alerts` events such as agent/system down, maintenance emergencies, and budget circuit breakers.

### Dashboard link options

Every dashboard drop in #market-brief carries a clickable **🔗 OPEN THE DASHBOARD** link. Three tiers:

1. **Now (default):** the link is the Discord CDN attachment URL — tapping saves the HTML and opens it. Works anywhere; refreshed with each drop (07:50/16:20).
2. **Permanent anywhere-link (opt-in, ~1 min):** set `"publish": true` in `dashboard_publish.json`, then run `python market_dashboard.py --post` once interactively (approve the `gh` call). The dashboard publishes to a **secret GitHub gist** (unguessable URL, updated in place) and every link becomes a stable `gistpreview.github.io` URL that renders instantly in the browser — pin one message and you're done. Trade-off: the HTML (incl. portfolio values) lives at an unlisted external URL.
3. **Home-Wi-Fi instant link (opt-in, ~1 min):** `serve_dashboard.py` + `task_dashboard_server.bat` are ready — register with:
   `schtasks /create /f /tn "Alfred Dashboard Server (always on)" /sc onlogon /tr "wscript.exe \"<folder>\run_hidden.vbs\" \"<folder>\task_dashboard_server.bat\""` then `schtasks /run /tn "Alfred Dashboard Server (always on)"`. Gives `http://<pc-ip>:8787/` (LAN-only, always-current, nothing leaves the machine). Alfred was permission-blocked from registering this — Gav's call.

Options 2+3 can coexist; the embed prefers the gist link when enabled.

## Sales Team OS (added 2026-07-14)

Steve's sales brain surfaced as bot commands for the 1-3 human reps (phone-first).
All logic stays in `AGENTS/steve_agent/sales/` (imported read-only); the bot layer
is thin wrappers in `sales_commands.py`.

| Piece | File | What it does |
|-------|------|--------------|
| Sales commands | `sales_commands.py` | 8 slash cmds scoped `"sales"` (usable by @Sales Team + founder): `/precall` (60-sec pre-dial pack), `/logcall` (choices from `rep_tracker.OUTCOMES`), `/scorecard`, `/coach`, `/bookdemo` (offer choices), `/leads` (attaches newest call sheets), `/playbook <niche>` (fuzzy-matches + attaches). Registered via `sales_commands.register(bot, helpers)` at import. |
| No-slash coach | `alfred_bot.on_message` + `sales_coach_channel_ids()` | **@mention Alfred in any sales channel** (sales/-leads/-help/-pipeline/-wins) → routes the text straight to `sales_commands.coach_text()` (pure playbook lookup, no AI/`claude -p` call). Built so reps never type slashes mid-call — just paste what the prospect said. Founder + @Sales Team only. |
| Weekly scorecard | `sales_scorecard_post.py` + `task_sales_scorecard.bat` | Mon 08:30 posts `rep_tracker.render_scorecard()` to #sales (task above). |
| Channels + pins | `build_team_section.py --apply` · `pin_sales_docs.py` | #sales + #sales-leads live under 📞 sales team. `pin_sales_docs.py` (re-run after QUILL regenerates the handbook) posts + pins Rep Handbook.html + Onboarding Checklist.md with the call-rhythm cheat. |

Command tree is at **87** (Discord cap is 100/guild). Note new totals here when adding commands; if you approach the cap, flag it — don't prune existing commands.

## Pending go-live items (need Gav)

1. **Finance OS cmd sync (Phase 9):** run `build_finance_section.py --apply`, then restart the bot (re-approve auto-post) — syncs the 9 finance cmds + `/japan /debate /fed /calendar`.
2. **Backbone go-live:** run `build_maintenance_section.py --apply` + bot restart.
3. **Market OS go-live (2026-07-07):** restart the bot — activates the signals engine tick, the ⚡ Setups page, the boom/crash-upgraded personal brief, and the 07:50/16:20 dashboard refresh. One restart covers items 1–3.

These change Discord command registration / need a restart — deliberately left for Gav to trigger.

**Update 2026-07-14:** WIRE's authorized sales restart already happened, so the **command registration for Finance/Market/Sales is now synced (77 cmds live)**. What still remains per item: Finance OS item 1 still needs `build_finance_section.py --apply` to create the 💰 channels (commands work but have no home category yet); Backbone item 2 still needs `build_maintenance_section.py --apply`; Market OS item 3's signals tick is now active from this restart. No further restart needed for those command sets.

**Update 2026-07-16 (Hermes):** Both remaining builders APPLIED — `build_finance_section.py --apply` created the 💰 finance category (#books-inbox / #statements / #month-close / #net-worth); `build_maintenance_section.py --apply` completed the 🛠️ backbone section (created #organize-log; the rest already existed). Bot was restarted once (PID 14088) → **command tree synced to 82** and the Bridge & Mission Deck went live. All three legacy pending items are now closed.

## Bridge & Mission Deck (added 2026-07-16, Hermes)

The phone → PC → all-AI-agents middleman. Turns a phone tap into a real AI job
(Claude, Codex, Codex Cloud, or local Ollama) that runs on the PC and reports back.

| Piece | File | What it does |
|-------|------|--------------|
| Job dispatcher | `job_runner.py` + `jobs_queue.json` | JSON-backed job queue (mirrors `action_queue.py`). Runs jobs as HIDDEN subprocesses OFF the event loop (`CREATE_NO_WINDOW`). One heavy job per provider at a time; the rest stay `queued` and drain when it finishes. Per-job logs in `logs/jobs/`. **claude jobs use `--model <name> --output-format text --allowedTools <list>` (+ `--permission-mode acceptEdits` when `writes:true`); this CLI has NO `--max-turns` flag — `max_turns` is metadata only.** Default models: sonnet for sweeps, opus for builds — **never a Fable model** (token budget). |
| Bridge commands | `bridge_commands.py` | 4 founder-scope slash cmds: `/missiondeck` (post the deck), `/dispatch <provider> <prompt> [model]` (free-form job), `/jobs` (running + last 10), `/capture <text>` (quick note to the phone-notes inbox; prefix `alfred ` to also fire a job). Plus the persistent Mission Deck buttons. |
| Mission Deck | `missions.json` | The one-tap missions (id/emoji/label/provider/model/prompt/allowed_tools/max_turns/needs_confirm). **Edit this file to add/remove missions — the bot re-reads it on every `/missiondeck` and on each button press.** `needs_confirm:true` inserts a second confirmation button before running. |
| Deck buttons | `MissionButton` (DynamicItem, `mssn:<verb>:<mid>`) | Persistent across restarts (same pattern as `BackboneButton`). Handler-level whitelist: only the founder (Gav) can fire a mission. |
| Notes inbox | `alfred_bot.on_message` (`#capture`) | Every plain message is appended to vault `Inbox/📥 Phone Notes.md` and 📥-reacted without auto-execution. Prefix `idea:` to plan/start bounded work or `build:` / `forge:` to start the Forge. |
| Pro alerts | `loop_notify.py` | Now takes an optional 4th arg `source` and an `ok` level (info=blue, ok=green, warn=amber, error=red), embed with timestamp + Source field. **The 3-arg CLI contract is unchanged** for every existing caller. |
| Watchdog | `watchdog_bot.py` + `task_watchdog.bat` + task "Alfred Bot Watchdog" (15 min) | If `bot_heartbeat.json` is missing or >2 min stale, kicks the "Alfred Discord Bot (always on)" task and pings #alerts (red embed). 8-min restart cooldown avoids storms. Complements `loop_health.py` (which only alerts, 3x/day). |

**Add a mission:** edit `missions.json` (no code, no restart) → run `/missiondeck` to repost the deck. Keep claude `max_turns ≤ 60` and never set a Fable model.

**Re-post the deck without a slash cmd** (e.g. from a build): create `MISSION_DECK_POST.flag` in this folder, then restart the bot — `on_ready` posts it once to #command and consumes the flag.

**Providers:** `claude` (CLI), `codex` (`codex exec`), `codex_cloud` (`codex cloud exec` → background-polls `codex cloud status` every ~5 min), `local` (`ollama run` — posts a friendly "start the Ollama app" message if the server at 127.0.0.1:11434 is down). Tests: `python -m pytest test_bridge.py` (18/18 — queue mechanics + missions.json validation).

## Olivia Brand OS Phase 1 (live 2026-07-16)

This section supersedes older notification notes elsewhere in this runbook.

| Piece | Live contract |
|---|---|
| Notification router | `notify_gate.py` is the only mention gate. In the active Minimal OS, only `#alerts` receives Discord mentions and it is critical-only; every command/daily/money/capture post is mention-sanitized. |
| Idea-to-Quest | Existing `/notes` accepts optional text. In `#capture`, only an explicit `idea:` prefix follows the durable `ideas.json` → local plan → bounded worker path; ordinary capture stays passive. |
| Active memory | Olivia combines legacy `OLIVIA/olivia_memory.md` with bot-owned `brand_os/ideas.json`; the two 24/7 processes never rewrite the same memory file. |
| Trust + content | `brand_engine.py`, `trust_ladder.py`, and persistent `brand_buttons.py`. Content modes are Full Engine / Plan + Prompts / Auto-Post; Auto-Post stays locked until manual AUTONOMOUS promotion. Draft results enter existing `media_pipeline.py`. |
| PAUSE | Discord button and HUD POST queue into `hud_commands.json`; the bot is the only `pause.json` writer. Jobs re-check PAUSE before claim, after claim, and in `job_runner.execute`; resume drains only PAUSE-held jobs. |
| Scheduler | Adaptive brand brief (07:30 sentinel, in-handler 07:30-11:00 EMA gate), 20:00 recap, 20:05 usage rollup. Deferred jobs are not marked complete; failures get three bounded retries. |
| HUD | `OLIVIA/brand_hud.html` at `http://127.0.0.1:5555/brand`; all `/api/brand/*` routes are read-only except POST `/api/brand/pause`, which only queues a bot command. Desktop launcher: `OLIVIA/Open Olivia Brand OS.bat`. |
| iPhone | Private `#olivia-signals` webhook; bot validates both channel and exact webhook ID before `PhoneSignals.ingest`. Setup guide: `Projects/Olivia Brand OS/iPhone Shortcuts Setup.md`. |
| Telegram | Daily brief and recap mirror through `telegram_transport.py` using Olivia's existing local token; no Discord buttons are mirrored. |
| Channel audit | `channel_audit.py` saves a read-only proposal. Archive action is founder-button-only and writes exact restore metadata before reversible moves. |

**Models:** Sonnet for briefs/plans/sweeps; Opus for content drafting. Fable is an operating protocol, never a runtime model.

**Verification:** `python -m pytest -q` -> 320 passed on 2026-08-11. Live Minimal OS verification is `python build_minimal_os.py --check`.

**Rollback:** restore touched files from `Projects/Olivia Brand OS/_baseline/20260716-212638/`. Discord channel audit moves have a `brand_os/channel_audit_backup_*.json` restore ledger. No audit candidate is moved before founder approval.
