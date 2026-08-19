"""Shared multi-model router for the Limitless agent (Alfred + Olivia).

One brain that decides which model answers and actually calls it, spreading work
across Gav's Claude subscription (`claude` CLI) and Codex/ChatGPT subscription
(`codex` CLI), with an OpenAI-API GPT fallback. Routing rules live in
routing_rules.json so "which model for what" is configured in one place.

Public API:
    route(prompt, channel=None, forced=None) -> provider name
    ask(prompt, *, channel=None, forced=None, system=None) -> (text, provider_used)
    status() -> dict
    set_default(provider) / set_channel_default(channel, provider)

Providers: "claude" (CLI), "codex" (CLI), "gpt" (OpenAI API).
"""

import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from discord_lib import load_json, save_json

HERE = Path(__file__).parent
VAULT = r"C:\Users\ninja\Gavs Brain\Gavs Brain"
RULES_FILE = "routing_rules.json"
TIMEOUT = 240

# circuit breaker state (process-lifetime)
_fail_counts = {}
_circuit_open = set()
_lock = threading.Lock()
FAIL_THRESHOLD = 3


# ── config ──

def rules():
    data = load_json(RULES_FILE)
    return data or {"default": "claude", "auto_route": True,
                    "providers": {}, "fallback_chain": ["claude"], "keywords": {}}


def _save_rules(data):
    save_json(RULES_FILE, data)


def provider_label(name):
    return rules().get("providers", {}).get(name, {}).get("label", name.title())


def provider_enabled(name):
    return rules().get("providers", {}).get(name, {}).get("enabled", False)


def show_tag():
    return rules().get("show_provider_tag", True)


# ── routing decision ──

def route(prompt, channel=None, forced=None):
    """Decide which provider should answer. Precedence:
    forced > channel default > keyword heuristic (if auto) > global default."""
    r = rules()
    if forced and forced != "auto":
        return forced

    ch_default = (r.get("channel_defaults") or {}).get(channel)
    if ch_default and ch_default != "auto":
        return ch_default

    if r.get("auto_route", True) and (ch_default in (None, "auto")):
        hit = _keyword_match(prompt, r.get("keywords", {}))
        if hit:
            return hit

    return r.get("default", "claude")


def _keyword_match(prompt, keywords):
    text = (prompt or "").lower()
    # claude wins ties (checked first) — code/vault work is the costlier mistake
    for provider in ("claude", "codex", "gpt"):
        for kw in keywords.get(provider, []):
            if kw in text:
                return provider
    return None


# ── circuit breaker ──

def _mark_failure(name):
    with _lock:
        _fail_counts[name] = _fail_counts.get(name, 0) + 1
        if _fail_counts[name] >= FAIL_THRESHOLD:
            _circuit_open.add(name)


def _mark_success(name):
    with _lock:
        _fail_counts[name] = 0
        _circuit_open.discard(name)


def _is_open(name):
    return name in _circuit_open


# ── provider calls: return (ok, text) ──

def _resolve_cli(name):
    """Find a CLI on PATH or in the npm global dir (Windows)."""
    npm = Path(os.path.expanduser("~")) / "AppData" / "Roaming" / "npm"
    for candidate in (f"{name}.cmd", name):
        found = shutil.which(candidate) or (npm / candidate)
        if Path(found).exists() if isinstance(found, Path) else found:
            return str(found)
    return name  # bare name, rely on shell PATH


# Markers that mean the CLI returned an error message as its "answer"
# (e.g. a rate limit) rather than a real reply — treat as failure so we
# fall through to the next provider.
_ERROR_SENTINELS = ("api error", "rate limit", "execution error",
                    "overloaded", "usage limit", "quota")


def _looks_like_error(text):
    head = text.strip().lower()[:80]
    return any(s in head for s in _ERROR_SENTINELS)


def _call_claude(prompt, system):
    full = f"{system}\n\n{prompt}" if system else prompt
    cmd = _resolve_cli("claude")
    result = subprocess.run(
        [cmd, "-p", full, "--output-format", "text",
         "--allowedTools", "Read,Glob,Grep"],
        capture_output=True, text=True, timeout=TIMEOUT, cwd=VAULT,
        shell=True, encoding="utf-8", errors="replace",
    )
    out = (result.stdout or "").strip()
    if out and result.returncode == 0 and not _looks_like_error(out):
        return True, out
    detail = out or (result.stderr or "claude: empty output")
    return False, detail[:300]


def _call_codex(prompt, system):
    full = f"{system}\n\n{prompt}" if system else prompt
    cmd = _resolve_cli("codex")
    out_file = tempfile.NamedTemporaryFile(
        mode="r", suffix=".txt", delete=False, encoding="utf-8")
    out_file.close()
    try:
        result = subprocess.run(
            [cmd, "exec", "-s", "read-only", "--skip-git-repo-check",
             "--ignore-user-config", "--ephemeral", "--color", "never",
             "-C", VAULT, "-o", out_file.name, full],
            capture_output=True, text=True, timeout=TIMEOUT,
            shell=True, encoding="utf-8", errors="replace",
        )
        text = Path(out_file.name).read_text(encoding="utf-8", errors="replace").strip()
        if text and result.returncode == 0 and not _looks_like_error(text):
            return True, text
        detail = text or (result.stderr or "codex: empty output")
        return False, detail[:300]
    finally:
        try:
            os.unlink(out_file.name)
        except OSError:
            pass


def _openai_key():
    env = Path(VAULT) / "OLIVIA" / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("OPENAI_API_KEY"):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return os.environ.get("OPENAI_API_KEY", "")


def _call_gpt(prompt, system):
    key = _openai_key()
    if not key:
        return False, "gpt: no OPENAI_API_KEY"
    try:
        from openai import OpenAI
        client = OpenAI(api_key=key)
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        resp = client.chat.completions.create(
            model=rules().get("providers", {}).get("gpt", {}).get("model", "gpt-4o"),
            messages=messages, max_tokens=1024, temperature=0.7,
        )
        return True, resp.choices[0].message.content.strip()
    except Exception as exc:
        return False, f"gpt error: {exc}"[:300]


_CALLERS = {"claude": _call_claude, "codex": _call_codex, "gpt": _call_gpt}


# ── main entry ──

def ask(prompt, *, channel=None, forced=None, system=None):
    """Route and call. Returns (text, provider_used). Falls through the
    fallback chain on failure/open circuit. provider_used is None if all fail."""
    r = rules()
    chosen = route(prompt, channel=channel, forced=forced)

    # build ordered candidate list: chosen first, then the rest of the chain
    order = [chosen] + [p for p in r.get("fallback_chain", []) if p != chosen]
    last_err = ""
    for name in order:
        if not provider_enabled(name) or _is_open(name) or name not in _CALLERS:
            continue
        ok, text = _CALLERS[name](prompt, system)
        if ok:
            _mark_success(name)
            return text, name
        _mark_failure(name)
        last_err = text
    return f"(all models unavailable — last error: {last_err})", None


# ── status + setters ──

def status():
    r = rules()
    return {
        "default": r.get("default"),
        "auto_route": r.get("auto_route"),
        "channel_defaults": r.get("channel_defaults", {}),
        "enabled": [p for p in r.get("providers", {}) if provider_enabled(p)],
        "circuit_open": sorted(_circuit_open),
        "fail_counts": dict(_fail_counts),
    }


def set_default(provider):
    r = rules()
    r["default"] = provider
    r["auto_route"] = (provider == "auto")
    _save_rules(r)


def set_channel_default(channel, provider):
    r = rules()
    r.setdefault("channel_defaults", {})[channel] = provider
    _save_rules(r)


def reset_circuits():
    with _lock:
        _fail_counts.clear()
        _circuit_open.clear()
