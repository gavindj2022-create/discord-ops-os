"""Backend loops for the Limitless Discord Operating Hub.

Discord commands call this module; this module owns the local state, vault
writes, and embeddable summaries. It intentionally has no Discord dependency.
"""

import json
import re
import subprocess
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from discord_lib import GOLD, embed


VAULT = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain")
HERE = Path(__file__).parent
STATE_PATH = HERE / "operating_hub_state.json"
WORK_OS_STATE = VAULT / "Work_OS" / "rpg_state.live.json"
PROJECT_INDEX = VAULT / "Projects" / "_command_center_project_index.json"
REMINDERS = VAULT / "Reminders.md"
OLIVIA_STATUS = VAULT / "OLIVIA_STATUS.json"
DEPLOY_DIR = VAULT / "Work_OS" / "Agent Deployments"
FOUNDER_OS_DIR = VAULT / "Private" / "Limitless Founder OS"

XP_SHIP = 120
XP_TRIAGE = 20
XP_DEPLOYMENT = 80

PROCESS_KEYS = {
    "alfred_bot": "alfred_bot.py",
    "olivia_core": "olivia_core.py",
    "work_rpg_server": "work_rpg_server.py",
    "agent_watchtower": "agent_watchtower.py",
    "media_worker": "media_worker.py",
}


def now_stamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def day_stamp():
    return date.today().isoformat()


def slugify(value):
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", str(value or "").lower()).strip("-")
    return slug[:70] or "item"


def trim(value, limit=1600):
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "..."


def read_json(path, default=None):
    path = Path(path)
    if default is None:
        default = {}
    try:
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def default_state():
    return {
        "xp": {
            "total": 0,
            "gold": 0,
            "streak": 0,
            "last_ship_date": None,
            "events": [],
        },
        "ships": [],
        "missions": [],
        "deployments": [],
        "triage": [],
    }


def load_state(path=STATE_PATH):
    state = default_state()
    existing = read_json(path, {})
    for key, value in existing.items():
        if isinstance(value, dict) and isinstance(state.get(key), dict):
            state[key].update(value)
        else:
            state[key] = value
    return state


def save_state(state, path=STATE_PATH):
    return write_json(path, state)


def _priority_rank(value):
    return {"boss": 0, "high": 1, "medium": 2, "normal": 3, "low": 4}.get(str(value or "").lower(), 5)


def _open_tasks(work_state_path=WORK_OS_STATE, limit=3):
    state = read_json(work_state_path, {})
    tasks = [
        task for task in state.get("tasks", [])
        if task.get("status") in {"active", "blocked", "todo"} and not task.get("shipped")
    ]
    tasks.sort(key=lambda task: (_priority_rank(task.get("priority")), task.get("deadline") or "9999"))
    return tasks[:limit]


def _active_projects(work_state_path=WORK_OS_STATE, project_index_path=PROJECT_INDEX, limit=3):
    state = read_json(work_state_path, {})
    projects = state.get("projects") or read_json(project_index_path, {}).get("projects", [])
    visible = [
        project for project in projects
        if project.get("status") in {"active", "blocked", "early", "todo"}
    ]
    visible.sort(key=lambda project: (project.get("status") != "blocked", -int(project.get("progress") or 0)))
    return visible[:limit]


def _open_reminders(reminders_path=REMINDERS, limit=3):
    path = Path(reminders_path)
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    items = re.findall(r"^- \[ \] (.+)$", text, re.M)
    return [re.sub(r"\s*\(added [^)]*\)\s*$", "", item).strip() for item in items[:limit]]


def build_mission_card(
    work_state_path=WORK_OS_STATE,
    reminders_path=REMINDERS,
    project_index_path=PROJECT_INDEX,
    state_path=STATE_PATH,
):
    top_tasks = _open_tasks(work_state_path, limit=3)
    state = load_state(state_path)
    ships_today = [
        ship for ship in state.get("ships", [])
        if str(ship.get("date")) == day_stamp()
    ]
    boss = next((task for task in top_tasks if task.get("priority") == "boss"), top_tasks[0] if top_tasks else None)
    return {
        "date": day_stamp(),
        "boss": boss or {"title": "Pick one boss quest", "priority": "boss"},
        "top_tasks": top_tasks,
        "reminders": _open_reminders(reminders_path, limit=4),
        "projects": _active_projects(work_state_path, project_index_path, limit=3),
        "ships_today": ships_today,
        "xp": state.get("xp", {}),
    }


def mission_text(card=None, **kwargs):
    card = card or build_mission_card(**kwargs)
    boss = card.get("boss") or {}
    lines = [
        f"🎯 Mission Control - {card['date']}",
        "",
        f"Boss quest: {boss.get('title', 'Pick one boss quest')}",
        "",
        "Top 3:",
    ]
    for index, task in enumerate(card.get("top_tasks", []), start=1):
        lines.append(f"{index}. {task.get('title', 'Untitled')} ({task.get('priority', 'normal')})")
    if not card.get("top_tasks"):
        lines.append("1. Choose the first meaningful output.")
    lines.append("")
    lines.append("Reminders:")
    for item in card.get("reminders", []) or ["No open reminders found."]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append(f"Shipped today: {len(card.get('ships_today', []))}")
    xp = card.get("xp", {})
    lines.append(f"XP: {xp.get('total', 0)} | Gold: {xp.get('gold', 0)} | Streak: {xp.get('streak', 0)}")
    return "\n".join(lines)


def mission_embed(card=None, **kwargs):
    card = card or build_mission_card(**kwargs)
    boss = card.get("boss") or {}
    top = card.get("top_tasks", [])
    reminders = card.get("reminders", [])
    projects = card.get("projects", [])
    xp = card.get("xp", {})
    return embed(
        title="🎯 DAILY MISSION CONTROL",
        description=f"**Boss quest:** {boss.get('title', 'Pick one boss quest')}",
        fields=[
            {
                "name": "Top 3",
                "value": "\n".join(
                    f"{i}. {task.get('title', 'Untitled')} ({task.get('priority', 'normal')})"
                    for i, task in enumerate(top, start=1)
                ) or "Choose the first meaningful output.",
                "inline": False,
            },
            {
                "name": "Reminders",
                "value": "\n".join(f"- {item}" for item in reminders) or "No open reminders found.",
                "inline": False,
            },
            {
                "name": "Active Projects",
                "value": "\n".join(
                    f"- {project.get('name', 'Unnamed')}: {project.get('status', 'unknown')}, {project.get('progress', 0)}%"
                    for project in projects
                ) or "No active projects found.",
                "inline": False,
            },
            {
                "name": "Score",
                "value": f"XP {xp.get('total', 0)} · Gold {xp.get('gold', 0)} · Streak {xp.get('streak', 0)} · Shipped today {len(card.get('ships_today', []))}",
                "inline": False,
            },
        ],
        color=GOLD,
        footer=f"Limitless OS · Mission · {card['date']}",
        timestamp=True,
    )


def _append_markdown(path, title, lines):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.exists() else f"# {path.stem}\n"
    body = "\n".join(lines).rstrip()
    path.write_text(f"{existing.rstrip()}\n\n## {title}\n\n{body}\n", encoding="utf-8")
    return path


def award_xp(label, amount, kind="manual", state_path=STATE_PATH):
    amount = int(amount)
    state = load_state(state_path)
    event = {
        "id": f"xp-{int(time.time())}-{slugify(label)[:18]}",
        "label": trim(label, 160),
        "amount": amount,
        "kind": kind,
        "date": day_stamp(),
        "created": now_stamp(),
    }
    state["xp"]["total"] = int(state["xp"].get("total", 0)) + amount
    state["xp"]["gold"] = int(state["xp"].get("gold", 0)) + max(0, amount // 10)
    state["xp"].setdefault("events", []).append(event)
    state["xp"]["events"] = state["xp"]["events"][-100:]
    save_state(state, state_path)
    return event


def _advance_ship_streak(xp_state):
    today = day_stamp()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    last = xp_state.get("last_ship_date")
    if last == today:
        return xp_state.get("streak", 0) or 1
    if last == yesterday:
        return int(xp_state.get("streak", 0)) + 1
    return 1


def record_ship(title, state_path=STATE_PATH, vault_dir=VAULT, source="discord"):
    title = trim(title, 220)
    if not title:
        raise ValueError("Ship title is required.")
    state = load_state(state_path)
    ship = {
        "id": f"ship-{int(time.time())}-{slugify(title)[:18]}",
        "title": title,
        "source": source,
        "date": day_stamp(),
        "created": now_stamp(),
        "xp": XP_SHIP,
    }
    state.setdefault("ships", []).append(ship)
    state["xp"]["total"] = int(state["xp"].get("total", 0)) + XP_SHIP
    state["xp"]["gold"] = int(state["xp"].get("gold", 0)) + 12
    state["xp"]["streak"] = _advance_ship_streak(state["xp"])
    state["xp"]["last_ship_date"] = day_stamp()
    state["xp"].setdefault("events", []).append({
        "id": ship["id"],
        "label": title,
        "amount": XP_SHIP,
        "kind": "ship",
        "date": day_stamp(),
        "created": now_stamp(),
    })
    save_state(state, state_path)
    log_path = Path(vault_dir) / "Private" / "Limitless Founder OS" / "Ship Log.md"
    _append_markdown(
        log_path,
        f"{now_stamp()} Ship",
        [f"- Title: {title}", f"- Source: {source}", f"- XP: {XP_SHIP}"],
    )
    return ship


def record_shutdown_review(text, state_path=STATE_PATH, vault_dir=VAULT, source="discord"):
    text = trim(text, 2400)
    if not text:
        raise ValueError("Review text is required.")
    state = load_state(state_path)
    review = {
        "id": f"review-{int(time.time())}",
        "text": text,
        "source": source,
        "date": day_stamp(),
        "created": now_stamp(),
    }
    state.setdefault("missions", []).append(review)
    save_state(state, state_path)
    path = Path(vault_dir) / "Private" / "Limitless Founder OS" / "Mission Reviews.md"
    _append_markdown(path, f"{now_stamp()} Shutdown Review", [text])
    return review


def process_lines_from_windows():
    try:
        output = subprocess.check_output(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_Process | Select-Object -ExpandProperty CommandLine",
            ],
            text=True,
            timeout=10,
            stderr=subprocess.DEVNULL,
        )
        return [line.strip() for line in output.splitlines() if line.strip()]
    except Exception:
        return []


def build_watchtower_status(process_lines=None, olivia_status_path=OLIVIA_STATUS):
    lines = process_lines if process_lines is not None else process_lines_from_windows()
    joined = "\n".join(lines).lower()
    processes = {
        key: needle.lower() in joined
        for key, needle in PROCESS_KEYS.items()
    }
    olivia = read_json(olivia_status_path, {})
    return {
        "created": now_stamp(),
        "processes": processes,
        "olivia": {
            "system": olivia.get("system", "unknown"),
            "last_update": olivia.get("last_update_human") or olivia.get("last_query") or "unknown",
            "active_projects": olivia.get("active_projects", []),
        },
    }


def watchtower_text(status=None, **kwargs):
    status = status or build_watchtower_status(**kwargs)
    lines = ["🛰 Agent Watchtower", ""]
    for key, running in status["processes"].items():
        lines.append(f"- {'🟢' if running else '🔴'} {key}")
    olivia = status.get("olivia", {})
    lines.extend(["", f"Olivia: {olivia.get('system', 'unknown')}"])
    lines.append(f"Last: {olivia.get('last_update', 'unknown')}")
    active = olivia.get("active_projects") or []
    if active:
        names = [item.get("name", str(item)) if isinstance(item, dict) else str(item) for item in active[:4]]
        lines.append("Active: " + ", ".join(names))
    return "\n".join(lines)


def watchtower_embed(status=None, **kwargs):
    status = status or build_watchtower_status(**kwargs)
    process_lines = [
        f"{'🟢' if running else '🔴'} `{key}`"
        for key, running in status["processes"].items()
    ]
    olivia = status.get("olivia", {})
    active = olivia.get("active_projects") or []
    active_names = [item.get("name", str(item)) if isinstance(item, dict) else str(item) for item in active[:5]]
    return embed(
        title="🛰 AGENT WATCHTOWER",
        description="Live local OS/process status for Alfred, Olivia, agents, and key helpers.",
        fields=[
            {"name": "Processes", "value": "\n".join(process_lines), "inline": False},
            {
                "name": "Olivia",
                "value": f"{olivia.get('system', 'unknown')} · {olivia.get('last_update', 'unknown')}",
                "inline": False,
            },
            {
                "name": "Active Projects",
                "value": ", ".join(active_names) if active_names else "none",
                "inline": False,
            },
        ],
        color=0x72A7FF,
        footer="Limitless OS · Watchtower",
        timestamp=True,
    )


def _find_project(project_name, project_index_path=PROJECT_INDEX):
    target = str(project_name or "").strip().casefold()
    projects = read_json(project_index_path, {}).get("projects", [])
    for project in projects:
        name = str(project.get("name", ""))
        if name.casefold() == target or target in name.casefold():
            return project
    return {"name": project_name, "status": "unknown", "progress": 0, "notes": "Project not found in index."}


def create_agent_deployment(
    project,
    role,
    brief="",
    project_index_path=PROJECT_INDEX,
    deploy_dir=DEPLOY_DIR,
    state_path=STATE_PATH,
):
    if not project:
        raise ValueError("Project is required.")
    if not role:
        raise ValueError("Role is required.")
    project_info = _find_project(project, project_index_path)
    deployment_id = f"deploy-{datetime.now().strftime('%Y%m%d%H%M%S')}-{slugify(project)[:16]}"
    deploy_dir = Path(deploy_dir)
    deploy_dir.mkdir(parents=True, exist_ok=True)
    path = deploy_dir / f"{deployment_id}.md"
    prompt = "\n".join(
        [
            "# Agent Deployment Prompt",
            "",
            f"Deployment ID: `{deployment_id}`",
            f"Project: {project_info.get('name', project)}",
            f"Role: {role}",
            f"Status: {project_info.get('status', 'unknown')}",
            f"Progress: {project_info.get('progress', 0)}%",
            "",
            "## Gav's Brief",
            "",
            trim(brief, 2000) or "Use the project files and current status to choose the next highest-value action.",
            "",
            "## Project Context",
            "",
            trim(project_info.get("notes") or project_info.get("pitch") or project_info.get("next") or "No project notes found.", 1600),
            "",
            "## Operating Rules",
            "",
            "- Read relevant project files first.",
            "- Make the smallest useful finished improvement.",
            "- Done means shipped, sent, posted, published, or clearly staged for Gav.",
            "- Report changed files and verification.",
        ]
    )
    path.write_text(prompt + "\n", encoding="utf-8")
    state = load_state(state_path)
    record = {
        "id": deployment_id,
        "project": project_info.get("name", project),
        "role": role,
        "brief": brief,
        "path": str(path),
        "status": "queued",
        "created": now_stamp(),
    }
    state.setdefault("deployments", []).append(record)
    save_state(state, state_path)
    award_xp(f"Queued agent: {project_info.get('name', project)} / {role}", XP_DEPLOYMENT, "deployment", state_path)
    return record


def deployment_queue_text(state_path=STATE_PATH, limit=6):
    state = load_state(state_path)
    deployments = list(reversed(state.get("deployments", [])))[:limit]
    if not deployments:
        return "No agent deployments queued yet."
    lines = ["📦 Agent Deployment Queue"]
    for item in deployments:
        lines.append(f"- `{item['id']}` {item['project']} · {item['role']} · {item['status']}")
    return "\n".join(lines)


def triage_capture(source, text, action, state_path=STATE_PATH, vault_dir=VAULT):
    action = str(action or "").strip().lower()
    if action not in {"task", "reminder", "note", "idea", "archive"}:
        raise ValueError("Action must be task, reminder, note, idea, or archive.")
    text = trim(text, 2400)
    if not text:
        raise ValueError("Triage text is required.")
    base = Path(vault_dir) / "Private" / "Limitless Founder OS"
    target_files = {
        "task": base / "Triage Tasks.md",
        "reminder": base / "Triage Reminders.md",
        "note": base / "Notes" / "Founder Notes.md",
        "idea": base / "Ideas" / "Ideas Inbox.md",
        "archive": base / "Archive" / "Archived Captures.md",
    }
    path = target_files[action]
    _append_markdown(
        path,
        f"{now_stamp()} {action.title()}",
        [f"- Source: {source}", f"- Text: {text}"],
    )
    state = load_state(state_path)
    record = {
        "id": f"triage-{int(time.time())}-{slugify(text)[:18]}",
        "source": source,
        "text": text,
        "action": action,
        "path": str(path),
        "created": now_stamp(),
    }
    state.setdefault("triage", []).append(record)
    save_state(state, state_path)
    award_xp(f"Triage: {action}", XP_TRIAGE, "triage", state_path)
    return record


def xp_summary_text(state_path=STATE_PATH):
    state = load_state(state_path)
    xp = state.get("xp", {})
    events = list(reversed(xp.get("events", [])))[:5]
    lines = [
        "🏆 XP / Streak",
        f"Total XP: {xp.get('total', 0)}",
        f"Gold: {xp.get('gold', 0)}",
        f"Ship streak: {xp.get('streak', 0)}",
        "",
        "Recent:",
    ]
    for event in events:
        lines.append(f"- +{event.get('amount', 0)} {event.get('label', 'event')}")
    if not events:
        lines.append("- No XP events yet.")
    return "\n".join(lines)
