"""Security loop scanner — cheap, zero-LLM secret/risk sweep of recent work.

Scans files modified in the last N hours across the vault + known repo dirs,
reusing alfred_security.Redactor's secret patterns, and flags risky code
patterns. Writes security_scan_report.json. Review findings post one silent
digest; criticals post one deduplicated #alerts push. Clean sweeps stay local.

Usage: python security_scan.py [hours]   (default 24)

Designed to be run by the `security-loop` scheduled task. Never raises.
"""

import hashlib
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

HOURS = int(sys.argv[1]) if len(sys.argv) > 1 else 24
NOW = time.time()
CUTOFF = NOW - HOURS * 3600

# Roots to sweep. Missing paths are skipped silently.
ROOTS = [
    Path("C:/Users/ninja/Gavs Brain/Gavs Brain/AGENTS"),
    Path("C:/Users/ninja/Gavs Brain/Gavs Brain/OLIVIA"),
    Path("C:/Users/ninja/Gavs Brain/Gavs Brain/ICARUS"),
    Path("C:/Users/ninja/Gavs Brain/Gavs Brain/Projects"),
    Path("C:/Users/ninja/limitless-website"),
    Path("C:/Users/ninja/receiptvault-lite"),
]

SKIP_DIRS = {".git", ".deps", "node_modules", "__pycache__", ".pytest_cache",
             ".next", "dist", "build", "venv", ".venv", "locales", "resources"}
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".mov", ".pdf",
            ".zip", ".exe", ".dll", ".bin", ".dat", ".pak", ".ico", ".woff",
            ".woff2", ".ttf", ".pyc"}
# Files where having a webhook/key is expected local config (don't alarm on these).
CONFIG_ALLOWLIST = {"webhooks.json", "config.json", "ids.json", ".env", ".env.local",
                    ".env.example", "olivia_memory.md"}
MAX_FILES = 4000
MAX_BYTES = 400_000

SECRET_PATTERNS = [
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("discord_webhook", re.compile(r"https://(?:canary\.|ptb\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+")),
    ("discord_bot_token", re.compile(r"\b[MNO][A-Za-z\d]{23,}\.[\w-]{6}\.[\w-]{27,}")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("bearer", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{20,}")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("hardcoded_pw", re.compile(r"(?i)\bpassword\s*[:=]\s*[\"'][^\"']{4,}[\"']")),
]
RISK_PATTERNS = [
    ("eval_exec", re.compile(r"\b(eval|exec)\s*\(")),
    ("open_cors", re.compile(r"Access-Control-Allow-Origin[\"'\s:]+\*")),
    ("shell_injection", re.compile(r"shell\s*=\s*True")),
    ("debug_on", re.compile(r"(?i)\bdebug\s*=\s*True")),
]


def in_git_repo(path):
    for parent in [path] + list(path.parents):
        if (parent / ".git").exists():
            return True
    return False


def iter_files():
    seen = 0
    for root in ROOTS:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if seen >= MAX_FILES:
                return
            if p.is_dir():
                continue
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            if p.suffix.lower() in SKIP_EXT:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_mtime < CUTOFF or st.st_size > MAX_BYTES:
                continue
            seen += 1
            yield p


def scan():
    findings = []
    scanned = 0
    for p in iter_files():
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        scanned += 1
        allowlisted = p.name in CONFIG_ALLOWLIST
        git = in_git_repo(p)
        for kind, pat in SECRET_PATTERNS:
            if pat.search(text):
                # A live secret inside a git-tracked repo is the critical case.
                critical = git and not allowlisted
                findings.append({
                    "file": str(p), "kind": kind, "type": "secret",
                    "git_tracked_repo": git, "allowlisted_config": allowlisted,
                    "severity": "critical" if critical else "review",
                })
        if not allowlisted:
            for kind, pat in RISK_PATTERNS:
                if pat.search(text):
                    findings.append({
                        "file": str(p), "kind": kind, "type": "risk",
                        "git_tracked_repo": git, "severity": "review",
                    })
    return scanned, findings


def main():
    scanned, findings = scan()
    crit = [f for f in findings if f["severity"] == "critical"]
    review = [f for f in findings if f["severity"] == "review"]
    report = {
        "ran_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "window_hours": HOURS,
        "files_scanned": scanned,
        "critical_count": len(crit),
        "review_count": len(review),
        "findings": findings,
    }
    out = Path(__file__).parent / "security_scan_report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    try:
        from discord_lib import load_json, post_webhook, embed
        from notify_gate import DIGEST, classify_notification, route_notification
        hooks = load_json("webhooks.json") if findings else {}
        priv = hooks.get("private_logs") or hooks.get("logs")
        if crit:
            desc = "**CRITICAL: live secret in a tracked repo:**\n" + "\n".join(
                f"• `{Path(f['file']).name}`: {f['kind']}" for f in crit[:8]
            )
            message = (
                f"SECURITY ALERT: {len(crit)} live secret(s) in tracked repo(s). "
                "Open security_scan_report.json and rotate them now."
            )
            signature = "|".join(
                sorted(f"{finding['file']}:{finding['kind']}" for finding in crit)
            )
            event_id = "security:" + hashlib.sha256(
                signature.encode("utf-8")
            ).hexdigest()[:20]
            alert_url = hooks.get("alerts")
            if alert_url:
                decision = route_notification(
                    "emergency",
                    "critical",
                    "alerts",
                    event_id=event_id,
                    message=message,
                    human_action_required=True,
                    within_hour=True,
                    blocks_daily_three=True,
                )
                if decision["allowed"]:
                    post_webhook(
                        alert_url,
                        content="@here",
                        embeds=[embed(
                            title="🛡️ Security finding", description=desc,
                            color=0xED4245, timestamp=True,
                            footer=f"window {HOURS}h · {scanned} files")],
                        wait=False,
                        notification_kind="emergency",
                        severity="critical",
                        event_id=event_id,
                    )
            elif hooks.get("logs"):
                post_webhook(hooks["logs"], embeds=[embed(
                    title="🛡️ Security finding", description=desc,
                    color=0xED4245, timestamp=True,
                    footer=f"window {HOURS}h · {scanned} files")], wait=False)
        elif review and priv:
            desc = f"{len(review)} item(s) need review.\n" + "\n".join(
                f"• `{Path(f['file']).name}`: {f['kind']}" for f in review[:6]
            )
            decision = classify_notification(
                "security_digest",
                message=desc,
                human_action_required=True,
                within_hour=False,
                blocks_daily_three=False,
            )
            if decision["route"] == DIGEST:
                post_webhook(priv, embeds=[embed(
                    title="🛡️ Security findings", description=desc,
                    color=0xE7C069, timestamp=True,
                    footer=f"window {HOURS}h · {scanned} files")], wait=False)
    except Exception as exc:
        print(f"discord report skipped: {exc}")

    print(json.dumps({"files_scanned": scanned, "critical": len(crit),
                      "review": len(review)}))


if __name__ == "__main__":
    main()
