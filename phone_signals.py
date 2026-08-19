"""Validate and persist local iPhone Shortcut signals."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from brand_store import AtomicJSONStore


SIGNAL_TYPES = {"wake", "sleep", "arrive", "leave", "health", "screen_time"}


def _state() -> dict[str, Any]:
    return {"schema_version": 1, "latest": {}, "events": []}


def _stamp(value: str | None) -> str:
    if not value:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


class PhoneSignals:
    def __init__(self, state_dir: str | Path | None = None) -> None:
        self.store = AtomicJSONStore("phone_signals", _state, state_dir)

    def ingest(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Ingest an already-authenticated webhook-channel payload as data."""
        signal_type = str(payload.get("type", "")).strip().lower()
        if signal_type not in SIGNAL_TYPES:
            raise ValueError(f"unsupported phone signal: {signal_type!r}")
        occurred_at = _stamp(payload.get("occurred_at") or payload.get("timestamp"))
        data = payload.get("data", {})
        if not isinstance(data, dict):
            raise ValueError("phone signal data must be an object")
        canonical = json.dumps(
            {"type": signal_type, "occurred_at": occurred_at, "data": data},
            sort_keys=True,
            separators=(",", ":"),
        )
        event_id = str(payload.get("id") or hashlib.sha256(canonical.encode()).hexdigest()[:20])
        event = {
            "id": event_id,
            "type": signal_type,
            "occurred_at": occurred_at,
            "data": data,
            "received_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            prior = next((e for e in state.setdefault("events", []) if e.get("id") == event_id), None)
            if prior:
                result.update({"applied": False, "event": prior})
                return
            state["events"].append(event)
            state["events"] = state["events"][-500:]
            state.setdefault("latest", {})[signal_type] = event
            result.update({"applied": True, "event": event})

        self.store.update(mutate)
        return result

    def latest(self, signal_type: str | None = None) -> dict[str, Any]:
        latest = self.store.load().get("latest", {})
        return latest.get(signal_type, {}) if signal_type else latest

    def wake_datetimes(self, limit: int = 14) -> list[datetime]:
        events = [
            event
            for event in self.store.load().get("events", [])
            if event.get("type") == "wake"
        ][-limit:]
        return [datetime.fromisoformat(event["occurred_at"]) for event in events]
