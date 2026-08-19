"""Alfred loop notifier — send a Discord message from any loop or on failure.

Usage:
    python loop_notify.py "message" [channel_key] [level] [source]

channel_key  -> key in webhooks.json (default: "logs"); falls back to "logs".
level        -> info | ok | warn | error  (changes color + icon/title).
                info=blue, ok=green, warn=amber, error=red.
source       -> optional label for the embed's Source field (default "Alfred").

Posts a color-coded embed (timestamp + source field) via webhook — no bot token
needed. The 3-arg CLI contract (msg, channel, level) is unchanged for every
existing caller. Never raises, so a failed notify can never crash the caller.
Exit code is always 0.
"""

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

# (color, icon, title). info=blue, ok=green, warn=amber, error=red.
LEVELS = {
    "info": (0x2F80ED, "·", "Alfred"),
    "ok": (0x27AE60, "✅", "Alfred · OK"),
    "warn": (0xE7C069, "⚠", "Alfred · Warning"),
    "error": (0xED4245, "✖", "Alfred · ALERT"),
}


def notify(msg, channel="logs", level="info", source="Alfred"):
    """Importable notifier (used by loop_health.py). Never raises.

    Posts a color-coded embed with a timestamp and a Source field. Backwards
    compatible: existing 3-arg callers get the default source."""
    try:
        from discord_lib import load_json, post_webhook, embed
    except Exception as exc:  # pragma: no cover
        print(f"notify import failed: {exc}")
        return False
    color, icon, title = LEVELS.get(level, LEVELS["info"])
    hooks = load_json("webhooks.json")
    url = hooks.get(channel) or hooks.get("logs")
    if not url:
        print("no webhook url available")
        return False
    try:
        critical = channel == "alerts" and level == "error"
        kind = "system_down" if critical else None
        severity = "critical" if critical else level
        event_id = (
            hashlib.sha256(f"{source}:{msg}".encode("utf-8")).hexdigest()[:20]
            if critical else None
        )
        post_webhook(
            url,
            content="@here" if critical else None,
            embeds=[embed(title=f"{icon} {title}", description=msg, color=color,
                          fields=[{"name": "Source", "value": source, "inline": True}],
                          timestamp=True)],
            wait=False,
            notification_kind=kind,
            severity=severity,
            event_id=event_id,
        )
        print(f"sent to #{channel} [{level}]")
        return True
    except Exception as exc:
        print(f"notify failed: {exc}")
        return False


def main():
    msg = sys.argv[1] if len(sys.argv) > 1 else "(no message)"
    channel = sys.argv[2] if len(sys.argv) > 2 else "logs"
    level = sys.argv[3] if len(sys.argv) > 3 else "info"
    source = sys.argv[4] if len(sys.argv) > 4 else "Alfred"
    notify(msg, channel, level, source)


if __name__ == "__main__":
    main()
