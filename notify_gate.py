"""Central notification policy for every Discord poster.

Every caller gets one of three routes:

``LOG_ONLY``
    No Discord message. Keep the result in local state or logs only.
``DIGEST``
    A silent Discord card that can wait for the next review window.
``PUSH``
    A phone notification. Only action required within one hour that blocks one
    of today's three tasks qualifies.

Only ``#olivia`` and critical ``#alerts`` events may generate phone
notifications. The three-push daily cap for ``#olivia`` lives here, never in a
caller. The gate is pure except when callers explicitly commit a successful
push with ``record_ping`` (or ``may_ping(..., commit=True)``).
"""

from __future__ import annotations

from datetime import datetime, time
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo

try:
    from .brand_store import AtomicJSONStore
except ImportError:  # bot scripts import this module directly from their folder
    from brand_store import AtomicJSONStore


PING_CHANNELS = {"olivia", "alerts"}
ALERT_KINDS = {"emergency", "budget_red", "system_down"}
ALERT_SEVERITIES = {"critical", "emergency", "red"}
PUSH_KINDS = ALERT_KINDS | {"new_lead", "nudge", "task_blocker", "urgent_action"}
DIGEST_KINDS = {
    "brief",
    "brand_brief",
    "brand_recap",
    "checkin",
    "digest",
    "idea_nudge",
    "recap",
    "usage_rollup",
}
LOG_ONLY = "log_only"
DIGEST = "digest"
PUSH = "push"
DEFAULT_TIMEZONE = "America/Chicago"
MAX_UNPROMPTED_PINGS = 3

NON_ACTIONABLE_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\ball systems nominal\b",
        r"\bno active trade plan(?: found)?\b",
        r"\bno plan found\b",
        r"\b0\s+(?:emails?\s+)?sorted\b",
        r"\bno (?:new )?(?:findings|problems|issues)\b",
        r"\bclean sweep\b",
        r"\b(?:completed|complete|nominal|success|successful)\b",
    )
)


def _state() -> dict[str, Any]:
    return {
        "schema_version": 2,
        "quiet_hours": {
            "start": "23:00",
            "end": "09:00",
            "timezone": DEFAULT_TIMEZONE,
        },
        "days": {},
    }


def is_non_actionable_status(message: str | None) -> bool:
    """Return True for status lines that must never become Discord messages."""
    text = str(message or "").strip()
    return bool(text and any(pattern.search(text) for pattern in NON_ACTIONABLE_PATTERNS))


def classify_notification(
    kind: str = "info",
    *,
    message: str | None = None,
    human_action_required: bool | None = None,
    within_hour: bool | None = None,
    blocks_daily_three: bool | None = None,
) -> dict[str, Any]:
    """Apply the three-question notification rubric without reading state.

    Known critical kinds are explicit PUSH presets. Brief/recap kinds are
    explicit DIGEST presets. Everything else is LOG_ONLY until the caller
    supplies all three positive facts.
    """
    normalized_kind = str(kind or "info").strip().lower()
    if is_non_actionable_status(message):
        return {"route": LOG_ONLY, "reason": "non_actionable_status"}

    if normalized_kind in PUSH_KINDS:
        defaults = (True, True, True)
    elif normalized_kind in DIGEST_KINDS:
        defaults = (True, False, False)
    else:
        defaults = (False, False, False)

    action = defaults[0] if human_action_required is None else bool(human_action_required)
    urgent = defaults[1] if within_hour is None else bool(within_hour)
    blocking = defaults[2] if blocks_daily_three is None else bool(blocks_daily_three)

    if not action:
        return {"route": LOG_ONLY, "reason": "no_human_action"}
    if not urgent:
        return {"route": DIGEST, "reason": "not_within_hour"}
    if not blocking:
        return {"route": DIGEST, "reason": "not_daily_three_blocker"}
    return {"route": PUSH, "reason": "actionable_hourly_blocker"}


def _channel_key(channel: str | None, kind: str, severity: str) -> str:
    if channel:
        return str(channel).strip().lower().lstrip("#")
    if kind in ALERT_KINDS and severity in ALERT_SEVERITIES:
        return "alerts"
    return "olivia"


def _aware_now(now: datetime | None, timezone_name: str) -> datetime:
    zone = ZoneInfo(timezone_name)
    if now is None:
        return datetime.now(zone)
    if now.tzinfo is None:
        return now.replace(tzinfo=zone)
    return now.astimezone(zone)


def _parse_clock(value: str) -> time:
    try:
        hour, minute = (int(part) for part in value.split(":", 1))
        return time(hour=hour, minute=minute)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid HH:MM time: {value!r}") from exc


def _in_quiet_hours(now: datetime, start: str, end: str) -> bool:
    current = now.time().replace(tzinfo=None)
    start_time, end_time = _parse_clock(start), _parse_clock(end)
    if start_time == end_time:
        return False
    if start_time < end_time:
        return start_time <= current < end_time
    return current >= start_time or current < end_time


def _evaluate(
    kind: str,
    severity: str,
    channel: str | None,
    now: datetime | None,
    event_id: str | None,
    state: dict[str, Any],
    message: str | None = None,
    human_action_required: bool | None = None,
    within_hour: bool | None = None,
    blocks_daily_three: bool | None = None,
) -> dict[str, Any]:
    kind = str(kind or "info").strip().lower()
    severity = str(severity or "info").strip().lower()
    lane = _channel_key(channel, kind, severity)
    quiet = state.get("quiet_hours", {})
    timezone_name = quiet.get("timezone", DEFAULT_TIMEZONE)
    local_now = _aware_now(now, timezone_name)
    date_key = local_now.date().isoformat()
    day = state.setdefault("days", {}).setdefault(
        date_key, {"push_count": 0, "unprompted_count": 0, "event_ids": []}
    )

    rubric = classify_notification(
        kind,
        message=message,
        human_action_required=human_action_required,
        within_hour=within_hour,
        blocks_daily_three=blocks_daily_three,
    )

    reason = rubric["reason"]
    allowed = rubric["route"] == PUSH
    is_alert = lane == "alerts"
    if not allowed:
        pass
    elif lane not in PING_CHANNELS:
        allowed, reason = False, "channel_not_notification_lane"
    elif is_alert and not (kind in ALERT_KINDS and severity in ALERT_SEVERITIES):
        allowed, reason = False, "alerts_reserved_for_critical_events"
    elif lane == "olivia" and kind in ALERT_KINDS:
        allowed, reason = False, "critical_event_must_use_alerts"
    elif event_id and event_id in day.get("event_ids", []):
        allowed, reason = False, "duplicate_event"
    elif not is_alert and _in_quiet_hours(
        local_now, quiet.get("start", "23:00"), quiet.get("end", "09:00")
    ):
        allowed, reason = False, "quiet_hours"
    elif (
        not is_alert
        and int(day.get("push_count", day.get("unprompted_count", 0)))
        >= MAX_UNPROMPTED_PINGS
    ):
        allowed, reason = False, "daily_cap"

    return {
        "allowed": allowed,
        "reason": reason,
        "channel": lane,
        "kind": kind,
        "severity": severity,
        "date": date_key,
        "route": rubric["route"],
        "delivery": rubric["route"],
        "should_post": rubric["route"] != LOG_ONLY,
        "counts_toward_cap": not is_alert and rubric["route"] == PUSH,
        "event_id": event_id,
    }


def may_ping(
    kind: str,
    severity: str = "info",
    channel: str | None = None,
    now: datetime | None = None,
    *,
    event_id: str | None = None,
    message: str | None = None,
    human_action_required: bool | None = None,
    within_hour: bool | None = None,
    blocks_daily_three: bool | None = None,
    commit: bool = False,
    state_dir: str | Path | None = None,
) -> bool:
    """Return whether a mention/push is allowed.

    Calls are read-only by default. Use ``commit=True`` only after a successful
    send, or call ``record_ping`` separately, to prevent failed sends and
    webhook preflights from consuming the three-ping allowance.
    """
    store = AtomicJSONStore("notification_state", _state, state_dir)
    if not commit:
        return bool(_evaluate(
            kind, severity, channel, now, event_id, store.load(),
            message, human_action_required, within_hour, blocks_daily_three,
        )["allowed"])
    recorded = record_ping(
        kind,
        severity,
        channel,
        now,
        event_id=event_id,
        message=message,
        human_action_required=human_action_required,
        within_hour=within_hour,
        blocks_daily_three=blocks_daily_three,
        state_dir=state_dir,
    )
    return bool(recorded["allowed"])


def route_notification(
    kind: str,
    severity: str = "info",
    channel: str | None = None,
    now: datetime | None = None,
    *,
    event_id: str | None = None,
    message: str | None = None,
    human_action_required: bool | None = None,
    within_hour: bool | None = None,
    blocks_daily_three: bool | None = None,
    state_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Return a detailed, non-mutating routing decision for logging/tests."""
    store = AtomicJSONStore("notification_state", _state, state_dir)
    return _evaluate(
        kind, severity, channel, now, event_id, store.load(),
        message, human_action_required, within_hour, blocks_daily_three,
    )


def record_ping(
    kind: str,
    severity: str = "info",
    channel: str | None = None,
    now: datetime | None = None,
    *,
    event_id: str | None = None,
    message: str | None = None,
    human_action_required: bool | None = None,
    within_hour: bool | None = None,
    blocks_daily_three: bool | None = None,
    state_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Atomically consume allowance for one successfully delivered ping."""
    store = AtomicJSONStore("notification_state", _state, state_dir)
    result: dict[str, Any] = {}

    def mutate(state: dict[str, Any]) -> None:
        state["schema_version"] = 2
        decision = _evaluate(
            kind, severity, channel, now, event_id, state,
            message, human_action_required, within_hour, blocks_daily_three,
        )
        result.update(decision)
        if not decision["allowed"]:
            return
        day = state["days"][decision["date"]]
        if decision["counts_toward_cap"]:
            count = int(day.get("push_count", day.get("unprompted_count", 0))) + 1
            day["push_count"] = count
            day["unprompted_count"] = count
        if event_id:
            day.setdefault("event_ids", []).append(event_id)
        # Bound state while keeping enough history to inspect recent behavior.
        for old_day in sorted(state.get("days", {}))[:-14]:
            state["days"].pop(old_day, None)

    store.update(mutate)
    return result


def set_quiet_hours(
    start: str,
    end: str,
    timezone_name: str = DEFAULT_TIMEZONE,
    *,
    state_dir: str | Path | None = None,
) -> dict[str, Any]:
    _parse_clock(start)
    _parse_clock(end)
    ZoneInfo(timezone_name)
    store = AtomicJSONStore("notification_state", _state, state_dir)

    def mutate(state: dict[str, Any]) -> None:
        state["quiet_hours"] = {
            "start": start,
            "end": end,
            "timezone": timezone_name,
        }

    return store.update(mutate)


def sanitize_content(content: str | None, allow_mentions: bool = False) -> str | None:
    """Neutralize every Discord @ mention when a notification is not allowed."""
    if content is None or allow_mentions:
        return content
    return str(content).replace("@", "@\u200b")
