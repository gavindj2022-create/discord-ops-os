"""Runtime for The Council — full two-way control of the head agents.

Drives each seat's real backend via subprocess (same approach as model_router):
  • start/stop long-running agents as detached processes, tracking PIDs in
    council_state.json so they survive the bot and can be stopped later;
  • run one-shot jobs (ICARUS inbox check, STEVE pipeline, BELLA status) to
    completion and stream the output back to Discord;
  • read each agent's live status (its STATUS json or an in-process callable)
    and tail its run log.

Nothing in the agent repos is modified — we only invoke their existing entry points.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import council
import model_router
from discord_lib import embed

HERE = Path(__file__).parent
VAULT = council.VAULT
STATE_FILE = HERE / "council_state.json"
LOGS_DIR = HERE / "council_logs"
LOGS_DIR.mkdir(exist_ok=True)
ONESHOT_TIMEOUT = 180

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# ── process state ──

def _state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"pids": {}}


def _save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _pid_alive(pid):
    if not pid:
        return False
    try:
        if os.name == "nt":
            out = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True, text=True, timeout=10,
            ).stdout
            return str(pid) in out
        os.kill(pid, 0)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def running(agent):
    return _pid_alive(_state().get("pids", {}).get(agent["key"]))


def _log_path(key):
    return LOGS_DIR / f"{key}.log"


# ── start / stop ──

def start(agent):
    if "start_argv" not in agent:
        return False, f"{agent['name']} has no startable process."
    if running(agent):
        return True, f"{agent['emoji']} {agent['name']} is already running (pid {_state()['pids'][agent['key']]})."
    argv = [sys.executable, *agent["start_argv"]]
    log = open(_log_path(agent["key"]), "a", encoding="utf-8")
    log.write(f"\n--- start {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
    log.flush()
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        proc = subprocess.Popen(argv, cwd=str(VAULT), stdout=log, stderr=log,
                                stdin=subprocess.DEVNULL, creationflags=flags)
    else:
        proc = subprocess.Popen(argv, cwd=str(VAULT), stdout=log, stderr=log,
                                stdin=subprocess.DEVNULL, start_new_session=True)
    state = _state()
    state.setdefault("pids", {})[agent["key"]] = proc.pid
    _save_state(state)
    return True, f"{agent['emoji']} Started **{agent['name']}** (pid {proc.pid}). Logs → 📜."


def stop(agent):
    state = _state()
    pid = state.get("pids", {}).get(agent["key"])
    if not pid or not _pid_alive(pid):
        return False, f"{agent['name']} isn't running."
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, timeout=15)
        else:
            os.kill(pid, 15)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Couldn't stop {agent['name']}: {exc}"
    state["pids"].pop(agent["key"], None)
    _save_state(state)
    return True, f"⏹️ Stopped **{agent['name']}**."


# ── one-shot jobs ──

def run_oneshot(argv, timeout=ONESHOT_TIMEOUT):
    try:
        result = subprocess.run(
            [sys.executable, *argv], cwd=str(VAULT),
            capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
        out = (result.stdout or "").strip()
        err = (result.stderr or "").strip()
        body = out or err or "(no output)"
        ok = result.returncode == 0
        return ok, body[-1500:]
    except subprocess.TimeoutExpired:
        return False, f"Timed out after {timeout}s (it may still be running)."
    except Exception as exc:
        return False, f"Failed to launch: {exc}"


# ── status + logs ──

def _status_from_json(path):
    full = VAULT / path
    try:
        data = json.loads(full.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    lines = []
    # An old status file means the agent hasn't reported in — say so honestly
    # instead of presenting week-old fields as live (OLIVIA_STATUS.json sat
    # untouched since 5/11 while the seat looked healthy).
    try:
        age = time.time() - full.stat().st_mtime
        if age > 30 * 60:
            stale_since = time.strftime("%Y-%m-%d %H:%M", time.localtime(full.stat().st_mtime))
            lines.append(f"⚠️ **Status STALE** — last updated {stale_since}; fields below are historical:")
    except OSError:
        pass
    for key, val in data.items():
        if isinstance(val, (str, int, float)) and str(val).strip():
            lines.append(f"• **{key}**: {str(val)[:80]}")
        if len(lines) >= 5:
            break
    return "\n".join(lines) or None


CALLABLES = {
    "alfred_status": lambda: _format_router_status(model_router.status()),
    "alfred_reset": lambda: (model_router.reset_circuits() or "♻️ Model failover circuits reset."),
}


def _format_router_status(st):
    enabled = ", ".join(st.get("enabled", [])) or "none"
    opens = ", ".join(st.get("circuit_open", [])) or "none"
    return (f"• **Default model**: {st.get('default')}\n"
            f"• **Auto-route**: {st.get('auto_route')}\n"
            f"• **Enabled**: {enabled}\n"
            f"• **Failover open**: {opens}")


def read_status(agent):
    if agent.get("chair"):
        run_dot = "🟢 running (this bot)"
    else:
        run_dot = "🟢 running" if running(agent) else ("🟡 pending" if agent.get("pending") else "⚪ stopped")
    parts = [f"**State:** {run_dot}"]
    if agent.get("status_callable"):
        try:
            parts.append(CALLABLES[agent["status_callable"]]())
        except Exception as exc:
            parts.append(f"(status error: {exc})")
    elif agent.get("status_path"):
        summary = _status_from_json(agent["status_path"])
        parts.append(summary or "_no live status file yet_")
    return "\n".join(parts)


def tail_log(agent, n=20):
    path = _log_path(agent["key"])
    if not path.exists():
        return "_No log yet — start the agent or run a job first._"
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "```\n" + "\n".join(lines[-n:])[-1800:] + "\n```"


# ── dispatch ──

def do_action(agent_key, action):
    """Run one button action. Returns (title, body) for a Discord reply."""
    agent = council.get(agent_key)
    if not agent:
        return "Unknown agent", "That seat isn't on the Council."
    kind = action["kind"]
    label = f"{agent['emoji']} {agent['name']} · {action['label']}"
    if kind == "status":
        return label, read_status(agent)
    if kind == "start":
        return label, start(agent)[1]
    if kind == "stop":
        return label, stop(agent)[1]
    if kind == "logs":
        return label, tail_log(agent)
    if kind == "note":
        return label, action.get("note", "—")
    if kind == "callable":
        try:
            return label, CALLABLES[action["callable"]]()
        except Exception as exc:
            return label, f"Error: {exc}"
    if kind == "oneshot":
        ok, out = run_oneshot(action["argv"])
        head = "✅ done" if ok else "⚠️ finished with errors"
        return label, f"{head}\n```\n{out}\n```"
    return label, "Unsupported action."


# ── embeds ──

GOLD = 0xD4AF37


def agent_card_embed(agent):
    return embed(
        title=f"{agent['emoji']} {agent['name']} · The Council",
        description=f"**Domain:** {agent['domain']}\n\n{read_status(agent)}",
        color=GOLD,
        footer="Limitless · The Council · full two-way control",
        timestamp=True,
    )


def council_hub_embed():
    lines = []
    for a in council.agents():
        if a.get("chair"):
            dot = "🟢"
        elif a.get("pending"):
            dot = "🟡"
        elif "start_argv" in a:
            dot = "🟢" if running(a) else "⚪"
        else:
            dot = "🔵"
        chair = " · *chair*" if a.get("chair") else ""
        lines.append(f"{dot} {a['emoji']} **{a['name']}**{chair} — {a['domain']}")
    return embed(
        title="⚖️ THE COUNCIL",
        description="\n".join(lines) + "\n\n🟢 running · ⚪ stopped · 🔵 on-demand · 🟡 pending\nTap a seat to open its controls.",
        color=GOLD,
        footer="Limitless · The Council",
        timestamp=True,
    )


if __name__ == "__main__":
    print(council_hub_embed()["description"])
    print("\n--- Alfred status ---")
    print(read_status(council.get("alfred")))
    print("\n--- OLIVIA status ---")
    print(read_status(council.get("olivia")))
