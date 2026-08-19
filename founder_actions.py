"""Local Founder OS actions used by the Discord bot.

These functions write to Gav's Obsidian vault first. Discord interactions call
into this module so button clicks, modals, and slash commands stay testable.
"""

import re
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from iphone_bridge import dispatch_reminder
from personal_data import parse_personal_data, record_personal_data
from chart_state import (
    append_health_record,
    build_health_chart,
    build_notes_digest,
    summarize_recent_health,
    summarize_recent_market,
    summarize_recent_money,
)


VAULT = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain")
REMINDERS = VAULT / "Reminders.md"
FOUNDER_OS_DIR = VAULT / "Private" / "Limitless Founder OS"
WORK_OS_STATE = VAULT / "Work_OS" / "rpg_state.live.json"

CAPTURES_DIR = "Captures"
FEEDBACK_DIR = "Feedback"
APPLE_DIR = "Apple Calendar"
HEALTH_FILE = "Health/Health Check-ins.md"
TRADE_FILE = "Trading/Trade Log.md"
MONEY_FILE = "Money/Money Log.md"
IDEA_FILE = "Ideas/Ideas Inbox.md"
NOTE_FILE = "Notes/Founder Notes.md"
AI_FILE = "AI/AI Training Log.md"
DAILY_FILE = "Daily/Daily Reflections.md"


def now_stamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def day_stamp():
    return datetime.now().strftime("%Y-%m-%d")


def ensure_parent(path):
    path.parent.mkdir(parents=True, exist_ok=True)


def slugify(value):
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return slug[:60] or "capture"


def trim(text, limit=2000):
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "..."


def append_markdown(path, heading, lines):
    ensure_parent(path)
    if path.exists():
        existing = path.read_text(encoding="utf-8")
    else:
        existing = f"# {path.stem}\n\n"
    body = "\n".join(lines).rstrip()
    path.write_text(f"{existing.rstrip()}\n\n## {heading}\n\n{body}\n", encoding="utf-8")
    return path


def save_to_vault(title, content, source="discord", action_type="capture"):
    title = trim(title, 90) or "Discord Capture"
    content = trim(content, 6000)
    capture_dir = FOUNDER_OS_DIR / CAPTURES_DIR
    capture_dir.mkdir(parents=True, exist_ok=True)
    path = capture_dir / f"{day_stamp()} - {slugify(title)}.md"
    index_link = "[[Codex Hub/000 - Codex Hub|Codex Hub]]"
    text = "\n".join(
        [
            "---",
            "tags: [limitless, discord, founder-os, capture]",
            f"source: {source}",
            f"action_type: {action_type}",
            f"created: {now_stamp()}",
            "---",
            "",
            f"# {title}",
            "",
            f"Linked: {index_link}",
            "",
            content,
            "",
        ]
    )
    path.write_text(text, encoding="utf-8")
    return path


def parse_due(due):
    if not due:
        return None
    due = str(due).strip()
    formats = [
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d %I:%M %p",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y %I:%M %p",
        "%m/%d %H:%M",
        "%m/%d %I:%M %p",
    ]
    for fmt in formats:
        try:
            parsed = datetime.strptime(due, fmt)
            if parsed.year == 1900:
                parsed = parsed.replace(year=datetime.now().year)
            return parsed
        except ValueError:
            continue
    return None


def ics_datetime(value):
    return value.strftime("%Y%m%dT%H%M%S")


def write_ics_event(title, start, minutes=15):
    calendar_dir = FOUNDER_OS_DIR / APPLE_DIR
    calendar_dir.mkdir(parents=True, exist_ok=True)
    uid = f"{slugify(title)}-{int(start.timestamp())}@limitless-founder-os"
    end = start + timedelta(minutes=minutes)
    path = calendar_dir / f"{start.strftime('%Y-%m-%d-%H%M')}-{slugify(title)}.ics"
    body = "\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Limitless Founder OS//Alfred//EN",
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{ics_datetime(datetime.now(UTC).replace(tzinfo=None))}Z",
            f"DTSTART:{ics_datetime(start)}",
            f"DTEND:{ics_datetime(end)}",
            f"SUMMARY:{title}",
            "DESCRIPTION:Created by Alfred from Limitless Discord Founder OS.",
            "BEGIN:VALARM",
            "TRIGGER:-PT10M",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{title}",
            "END:VALARM",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )
    path.write_text(body, encoding="utf-8")
    return path


def make_reminder(text, due=None):
    text = trim(text, 300)
    if not text:
        raise ValueError("Reminder text is required.")
    due_text = f" due {due}" if due else ""
    added = datetime.now().strftime("%m/%d %I:%M %p")
    existing = REMINDERS.read_text(encoding="utf-8") if REMINDERS.exists() else "# Reminders\n"
    if not existing.endswith("\n"):
        existing += "\n"
    REMINDERS.write_text(f"{existing}\n- [ ] {text}{due_text} (added {added})\n", encoding="utf-8")

    parsed_due = parse_due(due)
    ics_path = write_ics_event(text, parsed_due) if parsed_due else None
    bridge = dispatch_reminder(
        text,
        due=due,
        source="limitless-discord",
        extra={"ics_path": str(ics_path) if ics_path else None},
    )
    return {"text": text, "due": due, "ics_path": ics_path, "bridge": bridge}


def save_feedback(action, source, content):
    path = FOUNDER_OS_DIR / FEEDBACK_DIR / "Feedback Log.md"
    return append_markdown(
        path,
        f"{now_stamp()} - {action}",
        [
            f"- Action: {action}",
            f"- Source: {source}",
            f"- Content: {trim(content, 1000)}",
        ],
    )


def save_health_checkin(energy, sleep_hours, workout, nutrition, stress, weight="", note=""):
    next_action = "Protect sleep and hydration tomorrow."
    if int(energy) >= 7 and int(stress) <= 4:
        next_action = "Keep momentum: train, hydrate, and ship one meaningful output."
    elif int(stress) >= 7:
        next_action = "Reduce load tomorrow: walk, water, protein, and one priority only."
    path = FOUNDER_OS_DIR / HEALTH_FILE
    result = append_markdown(
        path,
        f"{now_stamp()} Health Check-In",
        [
            f"- Energy: {energy}/10",
            f"- Sleep: {sleep_hours} hours",
            f"- Stress: {stress}/10",
            f"- Weight: {weight or 'not logged'}",
            f"- Workout: {trim(workout, 400)}",
            f"- Nutrition: {trim(nutrition, 400)}",
            f"- Note: {trim(note, 600)}",
            f"- Next action: {next_action}",
        ],
    )
    # Also record structured data so the check-in shows up in the charts.
    record = {}
    for field, value in (("energy", energy), ("stress", stress),
                         ("sleep_hours", sleep_hours), ("weight", weight)):
        num = _to_number(value)
        if num is not None:
            record[field] = num
    mins = _workout_minutes(workout)
    if mins is not None:
        record["workout_minutes"] = mins
    if record:
        append_health_record(FOUNDER_OS_DIR, record)
    return result


def _to_number(value):
    try:
        num = float(str(value).strip())
        return int(num) if num.is_integer() else num
    except (TypeError, ValueError):
        return None


def _workout_minutes(text):
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes)?", str(text or ""))
    return int(float(match.group(1))) if match else None


def save_note(text, source="founder-command"):
    return append_markdown(
        FOUNDER_OS_DIR / NOTE_FILE,
        f"{now_stamp()} Note",
        [f"- Source: {source}", trim(text, 2000)],
    )


def save_idea(text, source="ideas-inbox"):
    return append_markdown(
        FOUNDER_OS_DIR / IDEA_FILE,
        f"{now_stamp()} Idea",
        [f"- Source: {source}", f"- Idea: {trim(text, 2000)}", "- Next step: Review and promote if useful."],
    )


def save_trade_log(text, source="trade-log"):
    return append_markdown(
        FOUNDER_OS_DIR / TRADE_FILE,
        f"{now_stamp()} Trade Entry",
        [f"- Source: {source}", trim(text, 2000), "- Review: Add result and lesson after close."],
    )


def save_money_log(text, source="money"):
    return append_markdown(
        FOUNDER_OS_DIR / MONEY_FILE,
        f"{now_stamp()} Money Entry",
        [f"- Source: {source}", trim(text, 2000), "- Follow-up: Decide whether this needs a reminder or task."],
    )


def save_ai_training(text, source="ai-training"):
    return append_markdown(
        FOUNDER_OS_DIR / AI_FILE,
        f"{now_stamp()} AI Rep",
        [f"- Source: {source}", trim(text, 2000), "- Output check: Did this create leverage?"],
    )


def save_daily_reflection(text, source="daily-notes"):
    return append_markdown(
        FOUNDER_OS_DIR / DAILY_FILE,
        f"{now_stamp()} Daily Reflection",
        [f"- Source: {source}", trim(text, 2500), "- Tomorrow: Pick one boss priority."],
    )


def _matches_query(value, query):
    value = str(value or "").casefold()
    query = str(query or "").strip().casefold()
    return bool(query and (query == value or query in value))


def _mark_work_os_task_done(query):
    if not WORK_OS_STATE.exists():
        return None
    try:
        state = json.loads(WORK_OS_STATE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    for task in state.get("tasks", []):
        if _matches_query(task.get("id"), query) or _matches_query(task.get("title"), query):
            task["status"] = "done"
            task["shipped"] = True
            task["completedAt"] = now_stamp()
            WORK_OS_STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")
            return {
                "matched": True,
                "type": "task",
                "id": task.get("id"),
                "title": task.get("title", query),
            }
    return None


def _mark_reminder_done(query):
    if not REMINDERS.exists():
        return None
    lines = REMINDERS.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if not line.startswith("- [ ] "):
            continue
        if _matches_query(line, query):
            lines[index] = line.replace("- [ ] ", "- [x] ", 1)
            REMINDERS.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
            return {"matched": True, "type": "reminder", "title": line[6:].strip()}
    return None


def mark_founder_item_done(query):
    """Mark a Work OS task or reminder done from a Discord button/modal."""
    query = trim(query, 200)
    if not query:
        raise ValueError("Task, project, or reminder text is required.")
    result = _mark_work_os_task_done(query) or _mark_reminder_done(query)
    if result:
        append_markdown(
            FOUNDER_OS_DIR / "Done Log.md",
            f"{now_stamp()} Done",
            [
                f"- Type: {result['type']}",
                f"- Item: {result.get('title') or query}",
                f"- Query: {query}",
            ],
        )
        return result
    return {"matched": False, "type": "unknown", "title": query}


def _has_parsed_data(parsed):
    return any(bool(parsed.get(key)) for key in ("health", "trade", "money", "note"))


def founder_chart_summary(base_dir=None):
    """Compact one-line summaries (used inline after a data dump)."""
    base_dir = base_dir or FOUNDER_OS_DIR
    return "\n".join(
        [
            summarize_recent_health(base_dir),
            summarize_recent_market(base_dir),
            summarize_recent_money(base_dir),
        ]
    )


def founder_health_visual(base_dir=None):
    """Full block-bar health charts + notes digest for /chart and the feed."""
    base_dir = base_dir or FOUNDER_OS_DIR
    return (
        "📊 **Health — recent trend**\n"
        + build_health_chart(base_dir)
        + "\n\n💰 "
        + summarize_recent_money(base_dir)
        + "\n📈 "
        + summarize_recent_market(base_dir)
    )


def founder_notes_visual(base_dir=None):
    base_dir = base_dir or FOUNDER_OS_DIR
    return "🗒️ **Recent notes**\n" + build_notes_digest(base_dir)


def record_founder_data_dump(text, source="alpha-chat"):
    parsed = parse_personal_data(text)
    if not _has_parsed_data(parsed):
        return {"matched": False, "parsed": parsed, "written": {}, "summary": "No chartable founder data found."}
    written = record_personal_data(parsed, FOUNDER_OS_DIR)
    append_markdown(
        FOUNDER_OS_DIR / "Data Dumps.md",
        f"{now_stamp()} Data Dump",
        [
            f"- Source: {source}",
            f"- Raw: {trim(text, 1500)}",
            f"- Categories: {', '.join(written.keys())}",
        ],
    )
    return {
        "matched": True,
        "parsed": parsed,
        "written": written,
        "summary": founder_chart_summary(FOUNDER_OS_DIR),
    }


def button_help_text():
    return "\n".join(
        [
            "Save to Vault: writes the message into `Private/Limitless Founder OS/Captures` in your Obsidian vault.",
            "Make Reminder: appends to `Reminders.md`; if you add a due time, Alfred also creates an `.ics` calendar event file.",
            "More Like This / Less Like This: saves preference feedback so Alfred can tune future briefs.",
            "Ask Follow-Up: opens a private question flow against Alfred.",
            "Health Check-In: opens a short end-of-day form and saves the result into the Founder OS health log.",
            "Done: marks a matching Work OS task or reminder complete from Discord.",
        ]
    )
