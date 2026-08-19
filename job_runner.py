"""Limitless Discord OS — async mission/job dispatcher.

The bridge between phone -> PC -> every AI agent. A "job" is one unit of work
handed to a provider (Claude CLI, Codex CLI, Codex Cloud, or a local Ollama
model). Jobs are JSON-backed (jobs_queue.json) so a job survives a bot restart
and /jobs can always report the last N.

Design mirrors action_queue.py: pure, importable, file-backed queue functions
(fully unit-testable, no network), plus an `execute()` that actually shells out
to the provider as a HIDDEN subprocess OFF the event loop. The Discord posting
+ concurrency draining lives in bridge_commands.py, which drives this on the
bot's event loop via run_blocking — so nothing here needs the Discord client.

Job schema:
    {
      "job_id": "j1a2b3c4",
      "title": "Promote Limitless site to PROD",
      "provider": "claude" | "codex" | "codex_cloud" | "local",
      "prompt": "...",
      "model": "claude-opus-4-8" | "claude-sonnet-5" | "gpt-5-codex" | "llama3" ...,
      "allowed_tools": ["Read", "Glob", "Grep", ...],   # claude only
      "max_turns": 40,                                    # claude only
      "writes": false,                                    # claude: acceptEdits
      "cwd": "C:/Users/ninja/limitless-website" | null,
      "channel": "founder-command",                       # where to report
      "source": "missiondeck" | "dispatch" | "note",
      "status": "queued"|"running"|"ok"|"failed",
      "created": iso, "started": iso, "finished": iso,
      "result_summary": "...", "log_path": "...", "returncode": int,
      "cloud_task_id": "...",                              # codex_cloud only
    }

Concurrency rule (spec): at most ONE heavy job per provider runs at a time; the
rest stay "queued" and are drained when the running one finishes.
"""

import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).parent
QUEUE_FILE = HERE / "jobs_queue.json"
LOG_DIR = HERE / "logs" / "jobs"
VAULT = r"C:\Users\ninja\Gavs Brain\Gavs Brain"

# Windows: run every child subprocess with no console window (the bot itself is
# windowless via wscript, but cmd/npm children can still flash a console).
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

RUNNING = ("running",)
OPEN = ("queued", "running")

# Default models — NEVER default to a Fable/premium model (Gav's token budget).
DEFAULT_SWEEP_MODEL = "claude-sonnet-5"
DEFAULT_BUILD_MODEL = "claude-opus-4-8"

# Per-provider wall-clock ceilings (seconds).
TIMEOUTS = {
    "claude": 60 * 30,
    "codex": 60 * 30,
    "local": 60 * 10,
    "codex_cloud_submit": 60 * 3,
    "codex_cloud_poll": 60 * 2,
}
CLOUD_POLL_EVERY = 60 * 5      # poll codex cloud status every ~5 min
CLOUD_POLL_MAX = 60 * 60 * 2   # give up after 2h

OLLAMA_URL = "http://127.0.0.1:11434/api/tags"

_lock = threading.Lock()


# ── queue persistence ──

def _load() -> list:
    if not QUEUE_FILE.exists():
        return []
    try:
        return json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def _save(jobs: list) -> None:
    QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = QUEUE_FILE.with_name(f".{QUEUE_FILE.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(jobs, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, QUEUE_FILE)
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ── queue API (pure, testable) ──

def enqueue(title: str, provider: str, prompt: str, *, model: str = None,
            allowed_tools: list = None, max_turns: int = 40, writes: bool = False,
            cwd: str = None, channel: str = "founder-command",
            source: str = "dispatch", mission_id: str = None) -> dict:
    provider = (provider or "claude").lower()
    if provider not in ("claude", "codex", "codex_cloud", "local"):
        raise ValueError(f"unknown provider: {provider}")
    if not model:
        model = DEFAULT_SWEEP_MODEL if provider == "claude" else None
    job = {
        "job_id": "j" + uuid.uuid4().hex[:8],
        "title": title,
        "provider": provider,
        "prompt": prompt,
        "model": model,
        "allowed_tools": allowed_tools or ["Read", "Glob", "Grep"],
        "max_turns": int(max_turns),
        "writes": bool(writes),
        "cwd": cwd,
        "channel": channel,
        "source": source,
        "mission_id": mission_id,
        "status": "queued",
        "created": _now(),
        "started": None,
        "finished": None,
        "result_summary": None,
        "log_path": None,
        "returncode": None,
        "cloud_task_id": None,
    }
    with _lock:
        jobs = _load()
        jobs.append(job)
        _save(jobs)
    return job


def get(job_id: str) -> dict | None:
    for j in _load():
        if j["job_id"] == job_id:
            return j
    return None


def list_all() -> list:
    return _load()


def list_recent(n: int = 10) -> list:
    return _load()[-n:][::-1]


def list_running() -> list:
    return [j for j in _load() if j["status"] == "running"]


def list_queued(provider: str = None) -> list:
    out = [j for j in _load() if j["status"] == "queued"]
    if provider:
        out = [j for j in out if j["provider"] == provider]
    return out


def update(job_id: str, **fields) -> dict | None:
    with _lock:
        jobs = _load()
        for j in jobs:
            if j["job_id"] == job_id:
                j.update(fields)
                _save(jobs)
                return j
    return None


def provider_busy(provider: str) -> bool:
    return any(j["provider"] == provider and j["status"] == "running" for j in _load())


def claim_if_free(job_id: str) -> bool:
    """Atomically flip a queued job to running IFF its provider has no running
    job. Returns True if claimed (caller should now execute), False if it must
    stay queued behind a busy provider."""
    with _lock:
        jobs = _load()
        target = next((j for j in jobs if j["job_id"] == job_id), None)
        if not target or target["status"] != "queued":
            return False
        if any(j["provider"] == target["provider"] and j["status"] == "running"
               for j in jobs):
            return False
        target["status"] = "running"
        target["started"] = _now()
        _save(jobs)
        return True


def next_queued_id(provider: str) -> str | None:
    for j in _load():
        if j["provider"] == provider and j["status"] == "queued":
            return j["job_id"]
    return None


def prune(keep: int = 60) -> int:
    with _lock:
        jobs = _load()
        terminal = [j for j in jobs if j["status"] in ("ok", "failed")]
        if len(terminal) <= keep:
            return 0
        drop = set(id(j) for j in terminal[:-keep])
        kept = [j for j in jobs if id(j) not in drop]
        removed = len(jobs) - len(kept)
        _save(kept)
        return removed


# ── command construction (pure, testable) ──

def _resolve_cli(name: str) -> str:
    """Find a CLI on PATH or in the npm global dir (Windows)."""
    import shutil
    npm = Path(os.path.expanduser("~")) / "AppData" / "Roaming" / "npm"
    for candidate in (f"{name}.cmd", name):
        found = shutil.which(candidate)
        if found:
            return found
        cand = npm / candidate
        if cand.exists():
            return str(cand)
    return name


def build_command(job: dict) -> list:
    """Build the argv for a job's provider. Pure — no execution. codex_cloud
    returns the SUBMIT command (status polling is built separately)."""
    provider = job["provider"]
    prompt = job["prompt"]
    if provider == "claude":
        # NB: this claude CLI has no --max-turns flag; job['max_turns'] is kept
        # on the record for reporting only. Budget is bounded by --max-budget-usd.
        cmd = [_resolve_cli("claude"), "-p", prompt, "--output-format", "text"]
        if job.get("model"):
            cmd += ["--model", job["model"]]
        tools = job.get("allowed_tools") or ["Read", "Glob", "Grep"]
        cmd += ["--allowedTools", ",".join(tools)]
        if job.get("writes"):
            cmd += ["--permission-mode", "acceptEdits"]
        return cmd
    if provider == "codex":
        cwd = job.get("cwd") or VAULT
        sandbox = "workspace-write" if job.get("writes") else "read-only"
        return [_resolve_cli("codex"), "exec", "-s", sandbox,
                "--skip-git-repo-check", "--color", "never", "-C", cwd, prompt]
    if provider == "codex_cloud":
        return [_resolve_cli("codex"), "cloud", "exec", prompt]
    if provider == "local":
        model = job.get("model") or "llama3"
        return [_resolve_cli("ollama"), "run", model, prompt]
    raise ValueError(f"unknown provider: {provider}")


def summarize(text: str, limit: int = 900) -> str:
    text = (text or "").strip()
    if not text:
        return "(no output)"
    return text[-limit:] if len(text) > limit else text


# ── execution (subprocess, OFF the event loop) ──

def _log_path(job: dict) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return LOG_DIR / f"{stamp}__{job['job_id']}.log"


def _write_log(path: Path, job: dict, stdout: str, stderr: str, rc) -> None:
    try:
        path.write_text(
            f"# Job {job['job_id']} — {job['title']}\n"
            f"# provider={job['provider']} model={job.get('model')} "
            f"cwd={job.get('cwd')} rc={rc}\n"
            f"# prompt:\n{job['prompt']}\n\n"
            f"# ── stdout ──\n{stdout}\n\n# ── stderr ──\n{stderr}\n",
            encoding="utf-8", errors="replace")
    except OSError:
        pass


def _ollama_up() -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(OLLAMA_URL, timeout=3) as r:
            return 200 <= r.status < 400
    except Exception:
        return False


def _run_subprocess(cmd, cwd, timeout):
    return subprocess.run(
        cmd, capture_output=True, text=True, timeout=timeout,
        cwd=cwd, shell=True, encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )


_CLOUD_TASK_RE = None


def _parse_cloud_task_id(text: str) -> str | None:
    import re
    global _CLOUD_TASK_RE
    if _CLOUD_TASK_RE is None:
        _CLOUD_TASK_RE = re.compile(r"\b(task[_-][0-9a-zA-Z]{6,}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b")
    m = _CLOUD_TASK_RE.search(text or "")
    return m.group(1) if m else None


def _execute_codex_cloud(job: dict) -> dict:
    """Submit to Codex Cloud, then background-poll status until done."""
    submit = _run_subprocess(build_command(job), job.get("cwd") or VAULT,
                             TIMEOUTS["codex_cloud_submit"])
    out = (submit.stdout or "") + "\n" + (submit.stderr or "")
    task_id = _parse_cloud_task_id(out)
    if submit.returncode != 0 and not task_id:
        return {"ok": False, "stdout": submit.stdout or "", "stderr": submit.stderr or "",
                "rc": submit.returncode, "task_id": None}
    if task_id:
        update(job["job_id"], cloud_task_id=task_id)
    if not task_id:
        # Nothing to poll — return whatever the submit produced.
        return {"ok": submit.returncode == 0, "stdout": submit.stdout or "",
                "stderr": submit.stderr or "", "rc": submit.returncode, "task_id": None}
    waited = 0
    last = ""
    while waited < CLOUD_POLL_MAX:
        time.sleep(CLOUD_POLL_EVERY)
        waited += CLOUD_POLL_EVERY
        status = _run_subprocess(
            [_resolve_cli("codex"), "cloud", "status", task_id],
            job.get("cwd") or VAULT, TIMEOUTS["codex_cloud_poll"])
        last = (status.stdout or "") + (status.stderr or "")
        low = last.lower()
        if any(k in low for k in ("completed", "succeeded", "done", "finished")):
            return {"ok": True, "stdout": last, "stderr": "", "rc": 0, "task_id": task_id}
        if any(k in low for k in ("failed", "error", "cancelled", "canceled")):
            return {"ok": False, "stdout": last, "stderr": "", "rc": 1, "task_id": task_id}
    return {"ok": False, "stdout": last, "stderr": "poll timeout", "rc": 124, "task_id": task_id}


def execute(job_id: str) -> dict:
    """Run a claimed job to completion (blocking). Marks it ok/failed, writes a
    per-job log, and returns the final job record. Never raises."""
    job = get(job_id)
    if not job:
        return {"job_id": job_id, "status": "failed", "result_summary": "job vanished"}
    if job.get("source") in {"olivia_idea", "brand", "brand_brief"}:
        try:
            from brand_engine import is_paused
            if is_paused("all"):
                return update(
                    job_id,
                    status="queued",
                    started=None,
                    pause_blocked=True,
                    result_summary="Olivia PAUSE is active; job remains queued.",
                )
        except ImportError:
            pass
    provider = job["provider"]
    log_path = _log_path(job)
    update(job_id, log_path=str(log_path))
    try:
        if provider == "local" and not _ollama_up():
            msg = ("Ollama server not running — start the Ollama app (or run "
                   "`ollama serve`) and re-run this job.")
            _write_log(log_path, job, "", msg, None)
            return update(job_id, status="failed", finished=_now(),
                          result_summary=msg, returncode=None)

        if provider == "codex_cloud":
            res = _execute_codex_cloud(job)
        else:
            cmd = build_command(job)
            cwd = job.get("cwd") or VAULT
            timeout = TIMEOUTS.get(provider, 60 * 20)
            proc = _run_subprocess(cmd, cwd, timeout)
            res = {"ok": proc.returncode == 0, "stdout": proc.stdout or "",
                   "stderr": proc.stderr or "", "rc": proc.returncode, "task_id": None}

        _write_log(log_path, job, res["stdout"], res["stderr"], res["rc"])
        summary = summarize(res["stdout"] or res["stderr"])
        status = "ok" if res["ok"] else "failed"
        return update(job_id, status=status, finished=_now(),
                      result_summary=summary, returncode=res["rc"])
    except subprocess.TimeoutExpired:
        _write_log(log_path, job, "", "timed out", 124)
        return update(job_id, status="failed", finished=_now(),
                      result_summary="timed out", returncode=124)
    except Exception as exc:  # noqa: BLE001 — a job must never crash the bot
        _write_log(log_path, job, "", f"{exc}", -1)
        return update(job_id, status="failed", finished=_now(),
                      result_summary=f"runner error: {exc}"[:900], returncode=-1)
