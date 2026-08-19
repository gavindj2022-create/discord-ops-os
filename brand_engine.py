"""Core Olivia Brand OS state machine.

This module owns content-mode gates, PAUSE semantics, and durable note intake.
It deliberately does not invoke models, Discord, Telegram, or publishing APIs.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from brand_store import AtomicJSONStore, load_state, save_state
from trust_ladder import TrustLadder


FULL_ENGINE = "FULL_ENGINE"
PLAN_PROMPTS = "PLAN_PROMPTS"
AUTO_POST = "AUTO_POST"
CONTENT_MODES = (FULL_ENGINE, PLAN_PROMPTS, AUTO_POST)
CONTENT_STATUSES = ("proposed", "queued", "working", "ready", "published", "rejected")
NOTE_STATUSES = ("inbox", "planned", "working", "needs_gav", "done")

DEFAULT_PROFILE = {
    "schema_version": 1,
    "brand": "Limitless",
    "focus": "Limitless agency",
    "pillars": ["watch_me_build", "small_biz_ai_education", "results_and_numbers"],
    "offers": ["bella_receptionist", "websites", "missed_call_solution"],
    "face_on_camera": False,
    "daily_auto_post_cap": 1,
    "first_n_auto_posts_require_confirm": 3,
}


class BrandEngineError(ValueError):
    pass


class BrandPaused(BrandEngineError):
    pass


class ContentModeLocked(BrandEngineError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slug(value: str, fallback: str = "item") -> str:
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(value).strip().lower()).strip("_")
    return (cleaned or fallback)[:40]


def _content_state() -> dict[str, Any]:
    return {"schema_version": 1, "items": {}}


def _notes_state() -> dict[str, Any]:
    return {"schema_version": 1, "notes": []}


def _pause_state() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "paused": False,
        "scope": "all",
        "reason": None,
        "updated_at": None,
    }


def load_pause(state_dir: str | Path | None = None) -> dict[str, Any]:
    return load_state("pause", _pause_state, state_dir)


def set_pause(
    paused: bool,
    reason: str | None = None,
    scope: str = "all",
    state_dir: str | Path | None = None,
) -> dict[str, Any]:
    if scope not in {"all", "content"}:
        raise BrandEngineError("pause scope must be 'all' or 'content'")
    state = {
        "schema_version": 1,
        "paused": bool(paused),
        "scope": scope,
        "reason": (reason or "").strip() or None,
        "updated_at": _now(),
    }
    return save_state("pause", state, state_dir)


def is_paused(kind: str = "content", state_dir: str | Path | None = None) -> bool:
    state = load_pause(state_dir)
    if not state.get("paused"):
        return False
    return state.get("scope", "all") == "all" or kind == "content"


class BrandEngine:
    def __init__(self, state_dir: str | Path | None = None) -> None:
        self.state_dir = state_dir
        self.content = AtomicJSONStore("content_queue", _content_state, state_dir)
        self.notes = AtomicJSONStore("notes", _notes_state, state_dir)
        self.profile = AtomicJSONStore("brand_profile", lambda: dict(DEFAULT_PROFILE), state_dir)
        self.trust = TrustLadder(state_dir)

    def ensure_profile(self) -> dict[str, Any]:
        state = self.profile.load()
        merged = dict(DEFAULT_PROFILE)
        merged.update(state)
        if merged != state:
            self.profile.save(merged)
        return merged

    def pause(self, reason: str = "Founder PAUSE", scope: str = "all") -> dict[str, Any]:
        return set_pause(True, reason, scope, self.state_dir)

    def resume(self) -> dict[str, Any]:
        return set_pause(False, "Founder resumed Brand OS", "all", self.state_dir)

    def paused(self, kind: str = "content") -> bool:
        return is_paused(kind, self.state_dir)

    def create_content_item(
        self,
        topic: str,
        *,
        platform: str,
        pillar: str,
        offer: str,
        skill: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        topic = str(topic).strip()
        if not topic:
            raise BrandEngineError("content topic is required")
        platform_key = _slug(platform, "general")
        skill_key = _slug(skill or f"content_{platform_key}")
        self.trust.ensure_skill(skill_key)
        item_id = f"cnt_{uuid.uuid4().hex[:16]}"
        item = {
            "id": item_id,
            "topic": topic,
            "platform": platform_key,
            "pillar": _slug(pillar),
            "offer": _slug(offer),
            "skill": skill_key,
            "mode": None,
            "status": "proposed",
            "job_id": None,
            "metadata": dict(metadata or {}),
            "created_at": _now(),
            "updated_at": _now(),
        }

        def mutate(state: dict[str, Any]) -> None:
            state.setdefault("schema_version", 1)
            state.setdefault("items", {})[item_id] = item

        self.content.update(mutate)
        return item

    def get_content_item(self, item_id: str) -> dict[str, Any] | None:
        return self.content.load().get("items", {}).get(item_id)

    def set_content_mode(self, item_id: str, mode: str) -> dict[str, Any]:
        mode = str(mode).strip().upper()
        if mode not in CONTENT_MODES:
            raise BrandEngineError(f"unknown content mode: {mode!r}")
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            item = state.setdefault("items", {}).get(item_id)
            if not item:
                raise BrandEngineError(f"unknown content item: {item_id}")
            if mode == AUTO_POST and not self.trust.is_autonomous(item["skill"]):
                raise ContentModeLocked(
                    f"Auto-Post is locked until {item['skill']} reaches AUTONOMOUS"
                )
            item["mode"] = mode
            item["updated_at"] = _now()
            result.update(item)

        self.content.update(mutate)
        return result

    def enqueue_content(self, item_id: str, job_id: str | None = None) -> dict[str, Any]:
        """Mark an approved item ready for the external job_runner handshake."""
        if self.paused("content"):
            raise BrandPaused("Brand OS is paused; no content jobs may be enqueued")
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            item = state.setdefault("items", {}).get(item_id)
            if not item:
                raise BrandEngineError(f"unknown content item: {item_id}")
            if item.get("mode") not in CONTENT_MODES:
                raise BrandEngineError("choose a content mode before enqueueing")
            if item.get("mode") == AUTO_POST and not self.trust.is_autonomous(item["skill"]):
                raise ContentModeLocked("Auto-Post trust gate is no longer satisfied")
            item["status"] = "queued"
            item["job_id"] = job_id
            item["updated_at"] = _now()
            result.update(item)

        self.content.update(mutate)
        return result

    def mark_content_status(self, item_id: str, status: str, **fields: Any) -> dict[str, Any]:
        if status not in CONTENT_STATUSES:
            raise BrandEngineError(f"unknown content status: {status}")
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            item = state.setdefault("items", {}).get(item_id)
            if not item:
                raise BrandEngineError(f"unknown content item: {item_id}")
            item.update(fields)
            item["status"] = status
            item["updated_at"] = _now()
            result.update(item)

        self.content.update(mutate)
        return result

    # ---- /notes intake -------------------------------------------------

    def capture_note(
        self,
        text: str,
        *,
        source: str = "discord",
        channel_id: str | None = None,
        user_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist an exact note as inert data, ready for Olivia's planner."""
        text = str(text).strip()
        if not text:
            raise BrandEngineError("note text is required")
        if len(text) > 12000:
            raise BrandEngineError("note text exceeds the 12,000 character intake limit")
        note_id = f"note_{uuid.uuid4().hex[:16]}"
        stamp = _now()
        note = {
            "id": note_id,
            "text": text,
            "source": _slug(source, "discord"),
            "channel_id": str(channel_id) if channel_id else None,
            "user_id": str(user_id) if user_id else None,
            "captured_at": stamp,
            "status": "inbox",
            "plan": {"objective": None, "steps": [], "next_action": None},
            "memory": {"ready": False, "path": None, "synced_at": None},
            "notifications": {"count": 0, "last_at": None, "next_at": None},
            "job_id": None,
            "metadata": dict(metadata or {}),
            "updated_at": stamp,
        }

        def mutate(state: dict[str, Any]) -> None:
            state.setdefault("schema_version", 1)
            state.setdefault("notes", []).append(note)

        self.notes.update(mutate)
        return note

    def get_note(self, note_id: str) -> dict[str, Any] | None:
        return next(
            (note for note in self.notes.load().get("notes", []) if note.get("id") == note_id),
            None,
        )

    def set_note_plan(
        self,
        note_id: str,
        *,
        objective: str,
        steps: Iterable[str | dict[str, Any]],
        next_action: str,
        memory_path: str | None = None,
        job_id: str | None = None,
        next_nudge_at: str | None = None,
    ) -> dict[str, Any]:
        objective = str(objective).strip()
        next_action = str(next_action).strip()
        if not objective or not next_action:
            raise BrandEngineError("planned notes require an objective and next action")
        normalized_steps = []
        for step in steps:
            if isinstance(step, dict):
                title = str(step.get("title", "")).strip()
                status = step.get("status", "open")
            else:
                title, status = str(step).strip(), "open"
            if title:
                normalized_steps.append({"title": title, "status": status})
        if not normalized_steps:
            raise BrandEngineError("planned notes require at least one step")
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            note = next((n for n in state.setdefault("notes", []) if n.get("id") == note_id), None)
            if not note:
                raise BrandEngineError(f"unknown note: {note_id}")
            note["plan"] = {
                "objective": objective,
                "steps": normalized_steps,
                "next_action": next_action,
            }
            note["status"] = "planned"
            note["job_id"] = job_id
            note["memory"] = {
                "ready": bool(memory_path),
                "path": memory_path,
                "synced_at": _now() if memory_path else None,
            }
            note.setdefault("notifications", {})["next_at"] = next_nudge_at
            note["updated_at"] = _now()
            result.update(note)

        self.notes.update(mutate)
        return result

    def set_note_status(self, note_id: str, status: str) -> dict[str, Any]:
        if status not in NOTE_STATUSES:
            raise BrandEngineError(f"unknown note status: {status}")
        if status == "working" and self.paused("all"):
            raise BrandPaused("Brand OS is paused; notes cannot begin work")
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            note = next((n for n in state.setdefault("notes", []) if n.get("id") == note_id), None)
            if not note:
                raise BrandEngineError(f"unknown note: {note_id}")
            note["status"] = status
            note["updated_at"] = _now()
            result.update(note)

        self.notes.update(mutate)
        return result

    def record_note_nudge(self, note_id: str, sent_at: str | None = None) -> dict[str, Any]:
        """Record the single allowed proactive follow-up for a note."""
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            note = next((n for n in state.setdefault("notes", []) if n.get("id") == note_id), None)
            if not note:
                raise BrandEngineError(f"unknown note: {note_id}")
            notifications = note.setdefault("notifications", {})
            if int(notifications.get("count", 0)) >= 1:
                raise BrandEngineError("the one smart nudge for this note was already sent")
            notifications.update(
                {"count": 1, "last_at": sent_at or _now(), "next_at": None}
            )
            note["updated_at"] = _now()
            result.update(note)

        self.notes.update(mutate)
        return result
