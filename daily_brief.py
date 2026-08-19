"""Posts the morning brief embed to #daily-brief. Scheduled for 8:00 AM daily.

Pulls from the same sources as Olivia's brief:
  - schedule blocks (OLIVIA/olivia_schedule.py SCHEDULE_EVENTS)
  - open reminders (Reminders.md)
  - active projects (Projects/_command_center_project_index.json)
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discord_lib import embed, load_json, post_webhook, progress_bar, syslog

VAULT = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain")

FALLBACK_SCHEDULE = [
    ("08:00", "Morning Brief"), ("09:25", "NY Open"), ("11:00", "Trading Wrap-up"),
    ("11:30", "Gym"), ("13:00", "Nutrition"), ("13:30", "Pool Rounds"),
    ("14:30", "Daily Learning"), ("17:00", "AI Check-in"), ("19:00", "EOD + Health"),
]


def get_schedule():
    try:
        sys.path.insert(0, str(VAULT / "OLIVIA"))
        from olivia_schedule import SCHEDULE_EVENTS
        return [(e["time"], e["label"]) for e in SCHEDULE_EVENTS]
    except Exception:
        return FALLBACK_SCHEDULE


def get_reminders(limit=5):
    path = VAULT / "Reminders.md"
    if not path.exists():
        return []
    items = re.findall(r"^- \[ \] (.+)$", path.read_text(encoding="utf-8"), re.M)
    # strip "(added ...)" suffixes for a cleaner read
    return [re.sub(r"\s*\(added [^)]*\)\s*$", "", i).strip() for i in items[:limit]]


def get_projects(limit=5):
    path = VAULT / "Projects" / "_command_center_project_index.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    active = [p for p in data.get("projects", []) if p.get("status") in ("active", "early", "blocked")]
    active.sort(key=lambda p: p.get("progress", 0), reverse=True)
    return active[:limit]


def main():
    fields = []

    schedule = get_schedule()
    fields.append({
        "name": "─ today",
        "value": "\n".join(f"`{t}`  {label}" for t, label in schedule) or "—",
        "inline": False,
    })

    projects = get_projects()
    if projects:
        icon = {"active": "🟢", "early": "🟡", "blocked": "🔴"}
        fields.append({
            "name": "─ projects in motion",
            "value": "\n".join(
                f"{icon.get(p['status'], '⚪')} **{p['name']}** · {p.get('progress', 0)}%"
                for p in projects),
            "inline": False,
        })

    reminders = get_reminders()
    if reminders:
        fields.append({
            "name": "─ open reminders",
            "value": "\n".join(f"· {r}" for r in reminders),
            "inline": False,
        })

    e = embed(
        title=date.today().strftime("%A, %B %-d" if sys.platform != "win32" else "%A, %B %#d"),
        description="Morning brief.\n​",
        fields=fields,
        timestamp=True,
    )

    hooks = load_json("webhooks.json")
    post_webhook(hooks["daily_brief"], embeds=[e])
    print("Daily brief posted.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        syslog(f"daily_brief failed: {exc}", "error")
        raise
