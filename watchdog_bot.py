"""Alfred Bot Watchdog — 15-minute liveness guard that RESTARTS a dead bot.

Complements loop_health.py (which alerts on a stale heartbeat 3x/day but does not
restart). This one runs every 15 min and, if the bot's heartbeat is missing or
older than DEAD_AFTER_MIN, kicks the "Alfred Discord Bot (always on)" scheduled
task and pings #alerts with a red embed.

The supervisor (run_alfred_bot_forever.bat) normally relaunches a crashed bot on
its own; this watchdog is the backstop for the case where the whole supervisor
chain is gone (logout, task stopped, machine hiccup) — starting the scheduled
task rebuilds the entire chain.

Never raises. Exit code always 0.

Usage: python watchdog_bot.py
"""

import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

HEARTBEAT_PATH = HERE / "bot_heartbeat.json"
STATE_PATH = HERE / "watchdog_state.json"
LOG_PATH = HERE / "watchdog.task.log"
TASK_NAME = "Alfred Discord Bot (always on)"

DEAD_AFTER_MIN = 2.0        # heartbeat older than this = bot down
RESTART_COOLDOWN_MIN = 8.0  # don't re-kick within this window of the last restart


def _log(msg: str) -> None:
    try:
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n")
    except OSError:
        pass


def _state() -> dict:
    if not STATE_PATH.exists():
        return {}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_state(data: dict) -> None:
    try:
        STATE_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


def heartbeat_age_min():
    """Minutes since the bot last wrote its heartbeat; None if missing/unreadable."""
    if not HEARTBEAT_PATH.exists():
        return None
    try:
        data = json.loads(HEARTBEAT_PATH.read_text(encoding="utf-8"))
        beat = datetime.fromisoformat(data["last_beat"])
        return (datetime.now() - beat).total_seconds() / 60
    except (OSError, ValueError, KeyError):
        return None


def _minutes_since(iso: str):
    try:
        return (datetime.now() - datetime.fromisoformat(iso)).total_seconds() / 60
    except (ValueError, TypeError):
        return None


def restart_bot() -> bool:
    """Kick the always-on scheduled task. Returns True on a clean launch."""
    try:
        result = subprocess.run(
            ["schtasks", "/run", "/tn", TASK_NAME],
            capture_output=True, text=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
        ok = result.returncode == 0
        _log(f"schtasks /run -> rc={result.returncode} "
             f"{(result.stdout or '').strip()} {(result.stderr or '').strip()}")
        return ok
    except Exception as exc:  # noqa: BLE001
        _log(f"restart failed: {exc}")
        return False


def alert(msg: str, level: str = "error") -> None:
    try:
        from loop_notify import notify
        notify(msg, "alerts", level, "Watchdog")
    except Exception as exc:  # noqa: BLE001
        _log(f"alert skipped: {exc}")


def main():
    age = heartbeat_age_min()
    state = _state()

    alive = age is not None and age <= DEAD_AFTER_MIN
    if alive:
        _log(f"ok — heartbeat {age:.1f} min")
        state["last_ok"] = datetime.now().isoformat(timespec="seconds")
        _save_state(state)
        print(json.dumps({"status": "ok", "heartbeat_age_min": round(age, 1)}))
        return

    detail = "missing" if age is None else f"stale ({age:.1f} min)"

    # Cooldown: if we just restarted, give the supervisor time to come up.
    since_restart = _minutes_since(state.get("last_restart", ""))
    if since_restart is not None and since_restart < RESTART_COOLDOWN_MIN:
        _log(f"down ({detail}) but restarted {since_restart:.1f} min ago — waiting")
        print(json.dumps({"status": "down_cooldown", "heartbeat": detail}))
        return

    _log(f"DOWN — heartbeat {detail} — restarting scheduled task")
    launched = restart_bot()
    state["last_restart"] = datetime.now().isoformat(timespec="seconds")
    state["last_restart_launched"] = launched
    _save_state(state)

    if launched:
        alert(f"Alfred Discord bot heartbeat {detail} — watchdog restarted "
              f"'{TASK_NAME}'. It should be back within ~1 min.", "error")
    else:
        alert(f"Alfred Discord bot heartbeat {detail} AND the watchdog could not "
              f"start '{TASK_NAME}'. Manual check needed.", "error")

    print(json.dumps({"status": "restarted", "launched": launched, "heartbeat": detail}))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 — a watchdog must never crash
        _log(f"watchdog crashed: {exc}")
        print(json.dumps({"status": "error", "error": str(exc)}))
