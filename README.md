# Discord Ops OS

A Discord server turned into the control plane for a small business — **87 slash commands** over a live operations backend, a scheduled job fleet, and a watchdog that restarts what dies.

Built and operated by [Gavin Johnson](https://github.com/gavindj2022-create). This ran 24/7 as the day-to-day operating surface for a multi-venture business.

---

## Why Discord

Every alternative meant another dashboard nobody opened. Discord was already on the phone, already had push notifications, already had channels and roles, and already worked offline-to-online.

So the business runs where the notifications already are: a bot posts the morning brief, buttons act on it, and slash commands do the rest.

---

## What it does

**Operating hub** — `build_operating_hub.py`, `build_minimal_os.py`, and the `build_*_section.py` modules generate and maintain the server itself: channels, roles, pinned dashboards, and section layouts, all reproducibly from code rather than by hand.

**Command surface** — 87 slash commands across finance, sales, media, mail, brand, and maintenance. `definitions.py` is the registry; the `*_commands.py` modules implement them.

**Scheduled job fleet** — `job_runner.py` plus a set of loops that produce a daily brief, run market and finance sweeps, and check system health on a schedule.

**Watchdog and self-heal** — `watchdog`-side modules detect a dead job or a stalled bot and restart it, then report what happened rather than failing silently.

**Council orchestration** — `council.py` and `council_adapters.py` dispatch work to a set of specialist AI subagents, routing each task by how much reasoning and how much blast radius it carries.

**Finance** — `build_finance_section.py` and related modules surface bookkeeping across several business entities as commands: P&L, cashflow, net worth, and month-close.

---

## Design decisions worth noting

**The server is generated, not configured.** Rebuilding the whole workspace is a script run, so the layout is version-controlled and reviewable instead of living in one person's memory of which channel they made.

**Exit codes are load-bearing.** An early version launched jobs through a fire-and-forget wrapper, so the scheduler reported success while the child process died. Two jobs sat dead for three weeks behind a green checkmark. The launcher now propagates real exit status, and the watchdog treats a silent job as a failure rather than as health.

**Notifications are ranked, not broadcast.** Everything routes to a channel by severity, and alerts fire last, after the work is done — a bot that pings for everything gets muted, and a muted bot is worse than no bot.

**Commands are declarative.** `definitions.py` holds the command registry separately from the implementations, so adding a command is a data change plus a handler, not a scattered edit.

---

## Running it

```bash
pip install -r requirements.txt
cp .env.example .env       # bot token, guild id, service credentials
python alfred_bot.py
```

Tests:

```bash
python -m pytest
```

All credentials, IDs, and hostnames load from the environment.

---

## Notes on this repository

This is the **bot and job source**, extracted from a larger private operations vault. Logs, backups, message snapshots, runtime state, vendored dependencies, and all business and client data are deliberately excluded. Identifiers, hostnames, client names, and email addresses in examples and tests have been replaced with placeholders.

## Stack

Python · discord.py · Google Workspace APIs (Gmail, Calendar, Drive, Sheets) · n8n · Windows Task Scheduler
