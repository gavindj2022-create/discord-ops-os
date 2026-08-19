"""Founder OS schedule definitions and due-job logic."""

import json
import os
import uuid
from datetime import datetime, time, timedelta
from pathlib import Path

from minimal_os_routes import schedule_destination


HERE = Path(__file__).parent
STATE_PATH = HERE / "founder_scheduler_state.json"

DAILY_DIGESTS = [
    {
        "id": "pre_market_digest",
        "time": "08:25",
        "channel": "daily",
        "kind": "personal",
        "title": "Pre-market command digest",
        "catch_up_minutes": 30,
        "includes": [
            "morning_launchpad",
            "brand_brief",
            "media_brief",
            "econ_agenda",
            "dashboard_morning",
            "morning_brief",
            "market_open_brief",
        ],
    },
    {
        "id": "midday_digest",
        "time": "13:00",
        "channel": "daily",
        "kind": "checkin",
        "title": "Midday decision digest",
        "catch_up_minutes": 30,
        "includes": [
            "world_signal_brief",
            "midday_check",
            "organize_pass",
        ],
    },
    {
        "id": "evening_digest",
        "time": "20:30",
        "channel": "daily",
        "kind": "daily",
        "title": "Evening closeout digest",
        "catch_up_minutes": 30,
        "includes": [
            "dashboard_close",
            "daily_outbound_summary",
            "health_check",
            "evening_resume_snapshot",
            "brand_recap",
            "usage_rollup",
            "eod_review",
        ],
    },
]

# Money controls stay independent. Silencing a spend or close decision can cost
# money, so these do not get folded into the routine daily digests.
SCHEDULE = DAILY_DIGESTS + [
    {
        "id": "weekly_pnl",
        "time": "08:15",
        "weekday": 0,  # Monday
        "channel": "statements",
        "kind": "weekly_pnl",
        "title": "Weekly P&L snapshot",
        "catch_up_minutes": 60,
    },
    {
        "id": "month_close_kickoff",
        "time": "09:00",
        "day_of_month": 1,
        "channel": "month-close",
        "kind": "month_close_kickoff",
        "title": "Month-end close kickoff",
        "catch_up_minutes": 60,
    },
]


def parse_hhmm(value):
    hour, minute = [int(part) for part in value.split(":", 1)]
    return time(hour=hour, minute=minute)


def load_state(path=STATE_PATH):
    if not path.exists():
        return {"last_run": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"last_run": {}}


def save_state(state, path=STATE_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def due_jobs(now=None, last_run=None, schedule=None):
    now = now or datetime.now()
    last_run = last_run if last_run is not None else {}
    schedule = schedule or SCHEDULE
    today = now.date().isoformat()
    due = []
    for job in schedule:
        scheduled = parse_hhmm(job["time"])
        if now.time() < scheduled:
            continue
        scheduled_at = datetime.combine(now.date(), scheduled)
        catch_up = job.get("catch_up_minutes", 120)
        if catch_up is not None and now > scheduled_at + timedelta(minutes=int(catch_up)):
            continue
        # Optional cadence filters: weekday (0=Mon..6=Sun) and day_of_month.
        if "weekday" in job and now.weekday() != job["weekday"]:
            continue
        if "day_of_month" in job and now.day != job["day_of_month"]:
            continue
        if last_run.get(job["id"]) == today:
            continue
        due.append(dict(job))
    return due


def mark_run(state, job_id, now=None):
    now = now or datetime.now()
    state.setdefault("last_run", {})[job_id] = now.date().isoformat()
    return state


def is_market_hours(now=None):
    """Weekday US cash-session window (local clock) for intraday alert checks."""
    now = now or datetime.now()
    if now.weekday() >= 5:  # Sat/Sun
        return False
    return time(9, 30) <= now.time() <= time(16, 0)


def schedule_summary():
    try:
        ids_data = json.loads((HERE / "ids.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ids_data = {}
    lines = [
        f"- {job['time']} {job['title']} -> #{schedule_destination(job, ids_data)}"
        for job in SCHEDULE
    ]
    market_lane = schedule_destination(
        {"channel": "watchlist", "kind": "market"}, ids_data)
    lines.append(f"- 09:30-16:00 (weekdays) Portfolio price alerts -> #{market_lane}")
    lines.append(f"- Live (all day) Fed/high-impact events -> #{market_lane}")
    return "\n".join(lines)
