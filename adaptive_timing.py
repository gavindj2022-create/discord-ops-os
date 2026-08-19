"""Adaptive Brand Brief timing with bounded EMA shifts."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from brand_store import AtomicJSONStore


TIMEZONE = "America/Chicago"
WINDOW_START = 7 * 60 + 30
WINDOW_END = 11 * 60
DEFAULT_TARGET = 9 * 60
MAX_DAILY_SHIFT = 15
EMA_ALPHA = 0.25


def _state() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "timezone": TIMEZONE,
        "target_minutes": DEFAULT_TARGET,
        "wake_ema_minutes": None,
        "engagement_ema_minutes": None,
        "wake_events": [],
        "engagement_events": [],
        "target_history": {},
        "last_posted_date": None,
        "last_posted_at": None,
    }


def _minutes(value: datetime) -> int:
    return value.hour * 60 + value.minute


def _clamp(value: int) -> int:
    return max(WINDOW_START, min(WINDOW_END, int(value)))


def _ema(prior: float | None, value: int) -> float:
    return float(value) if prior is None else EMA_ALPHA * value + (1 - EMA_ALPHA) * prior


def _local(value: datetime | None, timezone_name: str) -> datetime:
    zone = ZoneInfo(timezone_name)
    if value is None:
        return datetime.now(zone)
    return value.replace(tzinfo=zone) if value.tzinfo is None else value.astimezone(zone)


class AdaptiveTiming:
    def __init__(self, state_dir: str | Path | None = None) -> None:
        self.store = AtomicJSONStore("brief_timing", _state, state_dir)

    def snapshot(self) -> dict[str, Any]:
        return self.store.load()

    def record_wake(self, occurred_at: datetime) -> dict[str, Any]:
        def mutate(state: dict[str, Any]) -> None:
            local = _local(occurred_at, state.get("timezone", TIMEZONE))
            minute = _minutes(local)
            state["wake_ema_minutes"] = _ema(state.get("wake_ema_minutes"), minute)
            state.setdefault("wake_events", []).append(local.isoformat(timespec="minutes"))
            state["wake_events"] = state["wake_events"][-30:]

        return self.store.update(mutate)

    def record_engagement(self, occurred_at: datetime) -> dict[str, Any]:
        def mutate(state: dict[str, Any]) -> None:
            local = _local(occurred_at, state.get("timezone", TIMEZONE))
            minute = _minutes(local)
            state["engagement_ema_minutes"] = _ema(
                state.get("engagement_ema_minutes"), minute
            )
            state.setdefault("engagement_events", []).append(local.isoformat(timespec="minutes"))
            state["engagement_events"] = state["engagement_events"][-30:]

        return self.store.update(mutate)

    def refresh_target(self, for_date: date | None = None) -> time:
        """Choose today's target once, moving at most 15 minutes from yesterday."""
        date_key = (for_date or date.today()).isoformat()
        result: dict[str, int] = {}

        def mutate(state: dict[str, Any]) -> None:
            history = state.setdefault("target_history", {})
            if date_key in history:
                result["minutes"] = int(history[date_key])
                return
            candidates = [
                value
                for value in (
                    state.get("wake_ema_minutes"),
                    state.get("engagement_ema_minutes"),
                )
                if value is not None
            ]
            # Wake time gets a 15-minute settle buffer; engagement is observed
            # directly. With only wake telemetry, this still behaves sensibly.
            if state.get("wake_ema_minutes") is not None:
                candidates[0] = float(state["wake_ema_minutes"]) + 15
            desired = round(sum(candidates) / len(candidates)) if candidates else DEFAULT_TARGET
            previous = int(state.get("target_minutes", DEFAULT_TARGET))
            bounded = max(previous - MAX_DAILY_SHIFT, min(previous + MAX_DAILY_SHIFT, desired))
            target = _clamp(bounded)
            state["target_minutes"] = target
            history[date_key] = target
            for old_day in sorted(history)[:-45]:
                history.pop(old_day, None)
            result["minutes"] = target

        self.store.update(mutate)
        minute = result["minutes"]
        return time(minute // 60, minute % 60)

    def target_datetime(self, now: datetime | None = None) -> datetime:
        state = self.store.load()
        local = _local(now, state.get("timezone", TIMEZONE))
        target = self.refresh_target(local.date())
        return local.replace(hour=target.hour, minute=target.minute, second=0, microsecond=0)

    def is_due(self, now: datetime | None = None) -> bool:
        state = self.store.load()
        local = _local(now, state.get("timezone", TIMEZONE))
        if state.get("last_posted_date") == local.date().isoformat():
            return False
        return local >= self.target_datetime(local)

    def mark_posted(self, posted_at: datetime | None = None) -> dict[str, Any]:
        def mutate(state: dict[str, Any]) -> None:
            local = _local(posted_at, state.get("timezone", TIMEZONE))
            state["last_posted_date"] = local.date().isoformat()
            state["last_posted_at"] = local.isoformat(timespec="seconds")

        return self.store.update(mutate)
