"""Maintenance loop — cheap, zero-LLM health check of the loop system + builds.

Checks:
  - Olivia HUD reachable (http://127.0.0.1:5555)
  - Scheduled-task definitions present (C:/Users/ninja/.claude/scheduled-tasks)
  - Expected loop output landed in today's Daily Note (Morning Brief / Wind-Down)
  - Recent build activity (files changed in the vault + repos in last 24h)
  - Security sweep (shells out to security_scan.py) + freshness tripwire on its
    report, so a silently-failing scheduled trigger surfaces within hours instead
    of weeks (folded in 2026-07-14 after security-loop's scheduler trigger went
    silently no-op for 18 days with no error reaching Discord).
Writes loop_health.json. Healthy runs stay local. Problems produce one silent
digest, while a dead bot produces one deduplicated critical #alerts push. Never
raises.

Usage: python loop_health.py
"""

import hashlib
import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

VAULT = Path("C:/Users/ninja/Gavs Brain/Gavs Brain")
TASKS_DIR = Path("C:/Users/ninja/.claude/scheduled-tasks")
EXPECTED_TASKS = [
    "morning-command-brief", "discord-finance-cadence", "evening-wind-down",
    "weekly-business-synthesis", "limitless-reply-sweep", "lead-triage",
    "maintenance-loop", "market-levels-watch", "security-loop",
]
REPO_ROOTS = [VAULT / "AGENTS", VAULT / "OLIVIA",
              Path("C:/Users/ninja/limitless-website")]
SKIP_DIRS = {".git", ".deps", "node_modules", "__pycache__", ".pytest_cache",
             ".next", "dist", "build", "locales", "resources"}


def http_ok(url, timeout=4):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 400
    except Exception:
        return False


def daily_note_sections():
    today = datetime.now().strftime("%Y-%m-%d")
    note = VAULT / "Daily Notes" / f"{today}.md"
    if not note.exists():
        return {"exists": False, "morning_brief": False, "wind_down": False}
    text = note.read_text(encoding="utf-8", errors="ignore").lower()
    return {
        "exists": True,
        "morning_brief": "morning brief" in text,
        "wind_down": "wind-down" in text or "wind down" in text,
    }


def recent_activity(hours=24):
    cutoff = time.time() - hours * 3600
    count = 0
    for root in REPO_ROOTS:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if p.is_dir() or any(part in SKIP_DIRS for part in p.parts):
                continue
            try:
                if p.stat().st_mtime >= cutoff:
                    count += 1
                    if count > 999:
                        return count
            except OSError:
                continue
    return count


def bot_heartbeat_age_min():
    """Minutes since alfred_bot.py last wrote bot_heartbeat.json (60s cadence).
    Returns None when the file is missing/unreadable."""
    hb = Path(__file__).parent / "bot_heartbeat.json"
    if not hb.exists():
        return None
    try:
        data = json.loads(hb.read_text(encoding="utf-8"))
        beat = datetime.fromisoformat(data["last_beat"])
        return (datetime.now() - beat).total_seconds() / 60
    except (OSError, ValueError, KeyError):
        return None


def tasks_present():
    if not TASKS_DIR.exists():
        return {"dir_exists": False, "present": [], "missing": EXPECTED_TASKS}
    present = [d.name for d in TASKS_DIR.iterdir() if d.is_dir()]
    missing = [t for t in EXPECTED_TASKS if t not in present]
    return {"dir_exists": True, "present": present, "missing": missing}


def run_security_scan():
    """Shell out to security_scan.py (it writes its own report and posts findings
    only, with no clean-sweep message), then check the report's
    freshness. Returns (problems, summary) to fold into this loop's own
    problems list / JSON output.

    The freshness check is the tripwire: if the scheduled trigger that calls
    this script silently no-ops, or the subprocess call below throws/hangs,
    security_scan_report.json goes stale and that surfaces here within hours
    (this loop runs 3x/day) instead of weeks.
    """
    script = Path(__file__).parent / "security_scan.py"
    report_path = Path(__file__).parent / "security_scan_report.json"
    problems = []
    run_error = None

    try:
        result = subprocess.run(
            [sys.executable, str(script), "24"],
            cwd=str(script.parent),
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            run_error = f"exited {result.returncode}: {result.stderr.strip()[:200]}"
    except Exception as exc:
        run_error = f"failed to launch: {exc}"

    if run_error:
        problems.append(f"security scan errored ({run_error})")

    summary = {"ran_ok": run_error is None, "report_found": False}
    if report_path.exists():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            ran_at = datetime.strptime(report["ran_at"], "%Y-%m-%d %H:%M:%S")
            age_h = (datetime.now() - ran_at).total_seconds() / 3600
            summary.update({
                "report_found": True,
                "ran_at": report["ran_at"],
                "age_hours": round(age_h, 1),
                "files_scanned": report.get("files_scanned"),
                "critical_count": report.get("critical_count", 0),
                "review_count": report.get("review_count", 0),
            })
            # 26h headroom over the old daily cadence — now runs 3x/day so it'll
            # normally be <8h stale; anything past 26h means a silent failure.
            if age_h > 26:
                problems.append(
                    f"security scan stale ({age_h:.0f}h) — last successful scan may have failed silently")
            if report.get("critical_count", 0) > 0:
                problems.append(
                    f"security: {report['critical_count']} critical secret(s) found — see security_scan_report.json")
        except Exception as exc:
            problems.append(f"security scan report unreadable ({exc})")
    else:
        problems.append("security scan report missing — security_scan_report.json not found")

    return problems, summary


def main():
    now = datetime.now()
    hud = http_ok("http://127.0.0.1:5555")
    note = daily_note_sections()
    tasks = tasks_present()
    activity = recent_activity()

    hb_age = bot_heartbeat_age_min()
    sec_problems, security = run_security_scan()

    problems = []
    if not hud:
        problems.append("Olivia HUD (127.0.0.1:5555) unreachable")
    if hb_age is None:
        problems.append("Alfred Discord bot heartbeat missing (bot_heartbeat.json)")
    elif hb_age > 5:
        problems.append(f"Alfred Discord bot heartbeat stale ({hb_age:.0f} min) — bot likely down")
    if tasks["dir_exists"] and tasks["missing"]:
        problems.append("missing scheduled tasks: " + ", ".join(tasks["missing"]))
    # Time-aware output checks
    if now.hour >= 8 and note["exists"] and not note["morning_brief"]:
        problems.append("Morning Brief did not land in today's Daily Note")
    if now.hour >= 21 and not note["wind_down"]:
        problems.append("Wind-Down did not land in today's Daily Note")
    problems.extend(sec_problems)

    health = {
        "ran_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "hud_up": hud,
        "bot_heartbeat_age_min": None if hb_age is None else round(hb_age, 1),
        "daily_note": note,
        "tasks": tasks,
        "files_changed_24h": activity,
        "security": security,
        "problems": problems,
        "status": "ok" if not problems else "attention",
    }
    out = Path(__file__).parent / "loop_health.json"
    out.write_text(json.dumps(health, indent=2), encoding="utf-8")

    try:
        from discord_lib import load_json, post_webhook, embed
        from notify_gate import DIGEST, classify_notification
        digest_problems = [
            problem for problem in problems
            if not problem.startswith("Alfred Discord bot heartbeat")
        ]
        if digest_problems:
            hooks = load_json("webhooks.json")
            feed = hooks.get("project_feed") or hooks.get("logs")
            desc = "⚠ Needs attention:\n" + "\n".join(
                f"• {problem}" for problem in digest_problems
            )
            decision = classify_notification(
                "maintenance_digest",
                message=desc,
                human_action_required=True,
                within_hour=False,
                blocks_daily_three=False,
            )
            if feed and decision["route"] == DIGEST:
                post_webhook(feed, embeds=[embed(
                    title="🩺 Loop maintenance check", description=desc,
                    color=0xE7C069, timestamp=True)], wait=False)
    except Exception as exc:
        print(f"discord report skipped: {exc}")

    # Dead-bot escalation goes to #alerts (phone ping), not just #logs.
    if hb_age is None or hb_age > 5:
        try:
            from loop_notify import notify
            from notify_gate import route_notification
            message = (
                "Alfred Discord bot is down. Check bot_supervisor.log and the "
                "'Alfred Discord Bot (always on)' task."
            )
            event_id = hashlib.sha256(
                f"Alfred:{message}".encode("utf-8")
            ).hexdigest()[:20]
            decision = route_notification(
                "system_down",
                "critical",
                "alerts",
                event_id=event_id,
                message=message,
                human_action_required=True,
                within_hour=True,
                blocks_daily_three=True,
            )
            if decision["allowed"]:
                notify(message, "alerts", "error")
        except Exception as exc:
            print(f"alerts escalation skipped: {exc}")

    print(json.dumps({"status": health["status"], "problems": problems}))


if __name__ == "__main__":
    main()
