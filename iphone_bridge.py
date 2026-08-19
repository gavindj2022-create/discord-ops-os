"""n8n/iPhone bridge payloads for Founder OS.

Direct Apple Reminders access from Windows is not reliable. The clean bridge is:
Alfred -> n8n webhook -> iPhone push/Shortcut -> Apple Reminders/Calendar.
If the webhook is not configured yet, payloads are queued locally.
"""

import json
import os
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path


VAULT = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain")
QUEUE_DIR = VAULT / "Private" / "Limitless Founder OS" / "iPhone Bridge"
QUEUE_FILE = QUEUE_DIR / "queue.jsonl"
CONFIG_FILE = Path(__file__).parent / "iphone_bridge_config.json"


def read_config():
    if not CONFIG_FILE.exists():
        return {}
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def bridge_url():
    return os.environ.get("N8N_IPHONE_BRIDGE_WEBHOOK") or read_config().get("webhook_url")


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def build_payload(event, title, message, due=None, source="discord", priority="normal", extra=None):
    return {
        "event": event,
        "title": title,
        "message": message,
        "due": due,
        "source": source,
        "priority": priority,
        "createdAt": now_iso(),
        "channels": {
            "iphonePush": True,
            "appleReminder": event in {"reminder", "health_check", "daily_review"},
            "appleCalendar": bool(due),
            "discordCallback": True,
        },
        "extra": extra or {},
    }


def queue_payload(payload):
    QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    with QUEUE_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return {"ok": True, "status": "queued", "path": str(QUEUE_FILE)}


def post_payload(payload, url=None, timeout=20):
    url = url or bridge_url()
    if not url:
        return queue_payload(payload)
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", errors="replace")
            return {
                "ok": 200 <= response.status < 300,
                "status": "sent",
                "http_status": response.status,
                "response": text[:500],
            }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        queued = queue_payload(payload)
        queued["ok"] = False
        queued["error"] = str(exc)
        return queued


def dispatch_reminder(text, due=None, source="discord", extra=None):
    payload = build_payload(
        event="reminder",
        title=text,
        message=text,
        due=due,
        source=source,
        priority="high" if due else "normal",
        extra=extra,
    )
    return post_payload(payload)


def dispatch_status(title, message, source="alfred", priority="normal"):
    payload = build_payload(
        event="status",
        title=title,
        message=message,
        source=source,
        priority=priority,
    )
    return post_payload(payload)
