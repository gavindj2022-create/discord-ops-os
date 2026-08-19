"""Pure routing rules for the reversible five-lane Limitless Discord OS.

The migration keeps every legacy channel ID in ``ids.json`` so history and
restore remain intact.  While ``ids.json["minimal_os"]["enabled"]`` is true,
runtime sends resolve through the maps below to the five canonical lanes.
"""

from __future__ import annotations

from typing import Any


CANONICAL_CHANNELS = ("command", "daily", "money", "capture", "alerts")

CHANNEL_ROUTES = {
    # One place to think, chat, command, approve, and receive job results.
    "alfred": "command",
    "alpha-chat": "command",
    "build-intake": "command",
    "founder-command": "command",
    "maintenance-queue": "command",
    "olivia": "command",

    # Chronological, silent operating feed.
    "daily-brief": "daily",
    "daily-launchpad": "daily",
    "dashboard": "daily",
    "health": "daily",
    "inbox-digest": "daily",
    "media-brief": "daily",
    "organize-log": "daily",
    "outbound": "daily",
    "personal-brief": "daily",
    "project-feed": "daily",

    # Finance and markets keep a clean record.
    "books-inbox": "money",
    "market-brief": "money",
    "money": "money",
    "month-close": "money",
    "net-worth": "money",
    "statements": "money",
    "trade-log": "money",
    "watchlist": "money",

    # Raw founder intake.  The message handler decides note/idea/build safely.
    "clients": "capture",
    "daily-notes": "capture",
    "ideas-inbox": "capture",
    "leads": "capture",

    # Only high-signal events may notify from this lane.
    "alerts": "alerts",
    "mail-urgent": "alerts",
    "maintenance-emergency": "alerts",
}

WEBHOOK_ROUTES = {
    "daily_brief": "daily",
    "dashboard": "daily",
    "launchpad": "daily",
    "mail_digest": "daily",
    "media_brief": "daily",
    "organize_log": "daily",
    "outbound": "daily",
    "personal_brief": "daily",
    "project_feed": "daily",

    "books_inbox": "money",
    "market_brief": "money",
    "month_close": "money",
    "net_worth": "money",
    "statements": "money",

    "leads": "capture",

    "alerts": "alerts",
    "mail_urgent": "alerts",
    "maint_emergency": "alerts",
}

SCHEDULE_KIND_ROUTES = {
    "brand_brief": "daily",
    "brand_recap": "daily",
    "checkin": "command",
    "daily": "daily",
    "dashboard": "money",
    "econ_agenda": "money",
    "evening_resume_snapshot": "daily",
    "health": "daily",
    "market": "money",
    "media_brief": "daily",
    "month_close_kickoff": "money",
    "morning_launchpad": "daily",
    "news": "money",
    "organize_pass": "daily",
    "outbound_daily_summary": "daily",
    "personal": "daily",
    "usage_rollup": "daily",
    "weekly_pnl": "money",
}

BUILD_PREFIXES = ("build:", "forge:")
IDEA_PREFIXES = ("idea:", "alfred ", "@alfred ")


def is_enabled(ids_data: dict[str, Any] | None) -> bool:
    state = (ids_data or {}).get("minimal_os") or {}
    return bool(state.get("enabled"))


def resolve_channel_key(channel_key: str, ids_data: dict[str, Any] | None) -> str:
    """Return the active logical destination for one bot-path send."""
    key = str(channel_key or "").strip()
    if not is_enabled(ids_data):
        return key
    return CHANNEL_ROUTES.get(key, key)


def resolve_webhook_lane(webhook_key: str, ids_data: dict[str, Any] | None) -> str:
    """Return the notification-policy lane for a webhook key."""
    key = str(webhook_key or "").strip()
    if not is_enabled(ids_data):
        return key.replace("_", "-")
    return WEBHOOK_ROUTES.get(key, key.replace("_", "-"))


def schedule_destination(job: dict[str, Any], ids_data: dict[str, Any] | None) -> str:
    """Return the human-facing destination shown by ``/schedule``."""
    if not is_enabled(ids_data):
        return str(job.get("channel") or "")
    return SCHEDULE_KIND_ROUTES.get(
        str(job.get("kind") or ""),
        resolve_channel_key(str(job.get("channel") or ""), ids_data),
    )


def strip_prefix(text: str, prefixes: tuple[str, ...]) -> tuple[str, bool]:
    raw = str(text or "").strip()
    lowered = raw.lower()
    for prefix in prefixes:
        if lowered.startswith(prefix):
            return raw[len(prefix):].strip(), True
    return raw, False


def build_intake_payload(text: str, has_images: bool, minimal_enabled: bool) -> tuple[str, bool]:
    """Classify command-channel input without hijacking ordinary Alfred chat."""
    raw = str(text or "").strip()
    if not minimal_enabled:
        return raw, bool(raw or has_images)
    stripped, explicit = strip_prefix(raw, BUILD_PREFIXES)
    return stripped, bool(has_images or explicit)


def capture_mode(text: str) -> tuple[str, str]:
    """Classify a minimal-OS capture as a passive note, idea quest, or build."""
    raw = str(text or "").strip()
    stripped, is_build = strip_prefix(raw, BUILD_PREFIXES)
    if is_build:
        return "build", stripped
    stripped, is_idea = strip_prefix(raw, IDEA_PREFIXES)
    if is_idea:
        return "idea", stripped
    return "note", raw
