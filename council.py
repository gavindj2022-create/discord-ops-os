"""The Council — registry of Gav's HEAD agents, controllable from Discord.

Per Gav: only the head agents get a seat (sub-agents are tools those heads command,
not separate tabs), and the group is branded "⚖️ The Council." Each seat declares
its domain, where its live status lives, and the actions Alfred can drive with FULL
two-way control (start/stop long-running agents + one-shot jobs). The actual running
is done in council_adapters.py (subprocess, mirroring model_router's pattern).

Seats:
  🧠 Alfred  — Chair. This bot + the multi-model brain (model_router).
  🎙️ OLIVIA  — Voice & automation (OLIVIA/olivia_core.py).
  📧 ICARUS  — Email intelligence; commands its Email/Comms/Job/Lead/Analytics
               sub-agents via the Head Agent orchestrator.
  📊 STEVE   — Data & analytics (STR pipeline).
  📞 BELLA   — Voice receptionist deployments.
  🎧 SOFIA   — Pending seat (client receptionist; no backend wired yet).

argv lists are relative to the vault root; council_adapters prepends sys.executable
and runs with cwd = vault root.
"""

import sys
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

VAULT = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain")

# action kinds:
#   start   — launch the agent's long-running process (tracked PID)
#   stop    — terminate the tracked process
#   oneshot — run argv to completion, stream output back
#   status  — show live status (status_path json / callable)
#   logs    — tail the agent's run log
#   note    — informational only (pending seats)

COUNCIL = [
    {
        "key": "alfred",
        "name": "Alfred",
        "emoji": "🧠",
        "chair": True,
        "domain": "Chair · Strategic brain (this bot + multi-model router)",
        "status_callable": "alfred_status",
        "actions": [
            {"key": "status", "label": "Brain Status", "emoji": "📊", "kind": "status"},
            {"key": "reset_circuits", "label": "Reset Model Failover", "emoji": "♻️", "kind": "callable", "callable": "alfred_reset"},
        ],
    },
    {
        "key": "olivia",
        "name": "OLIVIA",
        "emoji": "🎙️",
        "domain": "Voice & automation assistant",
        "status_path": "OLIVIA_STATUS.json",
        "start_argv": ["OLIVIA/olivia_core.py"],
        "actions": [
            {"key": "status", "label": "Status", "emoji": "📊", "kind": "status"},
            {"key": "start", "label": "Start", "emoji": "▶️", "kind": "start"},
            {"key": "stop", "label": "Stop", "emoji": "⏹️", "kind": "stop"},
            {"key": "logs", "label": "Logs", "emoji": "📜", "kind": "logs"},
        ],
    },
    {
        "key": "icarus",
        "name": "ICARUS",
        "emoji": "📧",
        "domain": "Email intelligence · commands Email/Comms/Job/Lead/Analytics",
        "start_argv": ["AGENTS/head_agent/orchestrator.py"],
        "actions": [
            {"key": "start", "label": "Start", "emoji": "▶️", "kind": "start"},
            {"key": "stop", "label": "Stop", "emoji": "⏹️", "kind": "stop"},
            {"key": "email", "label": "Check Inbox Now", "emoji": "📨", "kind": "oneshot",
             "argv": ["AGENTS/head_agent/orchestrator.py", "--email-check"]},
            {"key": "jobs", "label": "Job Scan", "emoji": "💼", "kind": "oneshot",
             "argv": ["AGENTS/head_agent/orchestrator.py", "--job-scan"]},
            {"key": "leads", "label": "Lead Scan", "emoji": "🧲", "kind": "oneshot",
             "argv": ["AGENTS/head_agent/orchestrator.py", "--lead-scan"]},
            {"key": "logs", "label": "Logs", "emoji": "📜", "kind": "logs"},
        ],
    },
    {
        "key": "steve",
        "name": "STEVE",
        "emoji": "📊",
        "domain": "Data & analytics · STR booking pipeline",
        "start_argv": ["AGENTS/steve_agent/drive_watcher.py", "--watch"],
        "actions": [
            {"key": "run", "label": "Run Pipeline Now", "emoji": "⚙️", "kind": "oneshot",
             "argv": ["AGENTS/steve_agent/drive_watcher.py"]},
            {"key": "start", "label": "Start Watch", "emoji": "▶️", "kind": "start"},
            {"key": "stop", "label": "Stop", "emoji": "⏹️", "kind": "stop"},
            {"key": "logs", "label": "Logs", "emoji": "📜", "kind": "logs"},
        ],
    },
    {
        "key": "bella",
        "name": "BELLA",
        "emoji": "📞",
        "domain": "Voice receptionist deployments",
        "actions": [
            {"key": "status", "label": "Deployment Status", "emoji": "📊", "kind": "oneshot",
             "argv": ["AGENTS/bella_agents/orchestrator.py", "--status"]},
            {"key": "alan", "label": "Alan/Retell Status", "emoji": "☎️", "kind": "oneshot",
             "argv": ["AGENTS/bella_agents/orchestrator.py", "--alan-status"]},
            {"key": "logs", "label": "Logs", "emoji": "📜", "kind": "logs"},
        ],
    },
    {
        "key": "organizer",
        "name": "BACKBONE",
        "emoji": "🗂️",
        "domain": "Life Organizer · files, vault, schedule, fleet self-heal",
        "start_argv": ["AGENTS/organizer_agent/loop.py", "--interval", "30"],
        "actions": [
            {"key": "organize", "label": "Organize Now", "emoji": "🧹", "kind": "oneshot",
             "argv": ["AGENTS/organizer_agent/worker.py"]},
            {"key": "launchpad", "label": "Build Launchpad", "emoji": "🚀", "kind": "oneshot",
             "argv": ["AGENTS/organizer_agent/scheduler.py"]},
            {"key": "status", "label": "Scan / Status", "emoji": "📊", "kind": "oneshot",
             "argv": ["AGENTS/organizer_agent/sensors.py"]},
            {"key": "start", "label": "Start Watch", "emoji": "▶️", "kind": "start"},
            {"key": "stop", "label": "Stop", "emoji": "⏹️", "kind": "stop"},
            {"key": "logs", "label": "Logs", "emoji": "📜", "kind": "logs"},
        ],
    },
    {
        "key": "sofia",
        "name": "SOFIA",
        "emoji": "🎧",
        "pending": True,
        "domain": "Client voice receptionist · pending setup (phone # + n8n)",
        "actions": [
            {"key": "note", "label": "Setup Steps", "emoji": "🛠️", "kind": "note",
             "note": "SOFIA is built in Retell AI (system prompt done). Pending: buy a "
                     "phone number, wire n8n Cloud, first deployment. No backend to drive yet."},
        ],
    },
]

ORDER = [a["key"] for a in COUNCIL]
_BY_KEY = {a["key"]: a for a in COUNCIL}


def agents():
    return COUNCIL


def get(key):
    return _BY_KEY.get(key)


def choices():
    """(name, key) pairs for slash-command autocompletion."""
    return [(f"{a['emoji']} {a['name']}", a["key"]) for a in COUNCIL]
