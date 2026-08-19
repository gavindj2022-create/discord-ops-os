"""Pure Trust Ladder domain logic (no Discord imports or network calls)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from brand_store import AtomicJSONStore


LEVELS = ("OBSERVE", "PROPOSE", "AUTONOMOUS")
VERDICT_XP = {"approve": 10, "tweak": 5, "reject": -5}
PROMOTION_XP = 100
_KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


class TrustLadderError(ValueError):
    pass


class VerdictAlreadySet(TrustLadderError):
    pass


class PromotionLocked(TrustLadderError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_state() -> dict[str, Any]:
    return {"schema_version": 1, "skills": {}}


def default_preferences() -> dict[str, Any]:
    return {"schema_version": 1, "items": {}}


def new_meter(skill: str) -> dict[str, Any]:
    return {
        "skill": skill,
        "level": "OBSERVE",
        "xp": 0,
        "lifetime_xp": 0,
        "eligible_for_promotion": False,
        "verdicts": {},
        "preferences": [],
        "history": [],
        "updated_at": _now(),
    }


def _valid_key(value: str, label: str) -> str:
    value = str(value).strip().lower()
    if not _KEY.fullmatch(value):
        raise TrustLadderError(f"invalid {label}: {value!r}")
    return value


class TrustLadder:
    """Persistent, manual-promotion trust meters for every skill."""

    def __init__(self, state_dir: str | Path | None = None) -> None:
        self.store = AtomicJSONStore("trust_meters", default_state, state_dir)
        self.preferences = AtomicJSONStore("preferences", default_preferences, state_dir)

    def snapshot(self) -> dict[str, Any]:
        return self.store.load()

    def get(self, skill: str) -> dict[str, Any]:
        skill = _valid_key(skill, "skill")
        state = self.store.load()
        return state.get("skills", {}).get(skill, new_meter(skill))

    def ensure_skill(self, skill: str) -> dict[str, Any]:
        skill = _valid_key(skill, "skill")

        def mutate(state: dict[str, Any]) -> None:
            state.setdefault("schema_version", 1)
            state.setdefault("skills", {}).setdefault(skill, new_meter(skill))

        return self.store.update(mutate)["skills"][skill]

    def record_verdict(
        self,
        skill: str,
        item_id: str,
        verdict: str,
        *,
        preference: str | None = None,
        reason: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Apply one immutable verdict and its XP exactly once per item.

        Replaying the identical verdict is an idempotent no-op. Attempting to
        change a verdict after the fact raises ``VerdictAlreadySet``.
        """
        skill = _valid_key(skill, "skill")
        item_id = _valid_key(item_id, "item id")
        verdict = str(verdict).strip().lower()
        if verdict not in VERDICT_XP:
            raise TrustLadderError(f"unknown verdict: {verdict!r}")
        if verdict == "tweak" and not (preference or "").strip():
            raise TrustLadderError("tweak verdicts require the learned preference/diff")
        if verdict == "reject" and not (reason or "").strip():
            raise TrustLadderError("reject verdicts require a saved reason")

        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            skills = state.setdefault("skills", {})
            meter = skills.setdefault(skill, new_meter(skill))
            prior = meter.setdefault("verdicts", {}).get(item_id)
            if prior:
                if prior.get("verdict") != verdict:
                    raise VerdictAlreadySet(
                        f"{skill}/{item_id} is already {prior.get('verdict')}"
                    )
                result.update({"applied": False, "event": prior, "meter": meter})
                return

            stamp = _now()
            delta = VERDICT_XP[verdict]
            event = {
                "item_id": item_id,
                "verdict": verdict,
                "xp_delta": delta,
                "preference": (preference or "").strip() or None,
                "reason": (reason or "").strip() or None,
                "metadata": dict(metadata or {}),
                "created_at": stamp,
            }
            meter["verdicts"][item_id] = event
            meter["xp"] = min(PROMOTION_XP, max(0, int(meter.get("xp", 0)) + delta))
            meter["lifetime_xp"] = max(
                0, int(meter.get("lifetime_xp", 0)) + delta
            )
            meter["eligible_for_promotion"] = (
                meter.get("level") != "AUTONOMOUS" and meter["xp"] >= PROMOTION_XP
            )
            if preference:
                meter.setdefault("preferences", []).append(
                    {
                        "item_id": item_id,
                        "text": preference.strip(),
                        "learned_at": stamp,
                    }
                )
            meter["updated_at"] = stamp
            result.update({"applied": True, "event": event, "meter": meter})

        self.store.update(mutate)
        event = result.get("event", {})
        if event.get("preference"):
            preference_id = f"{skill}:{item_id}"

            def sync_preference(state: dict[str, Any]) -> None:
                state.setdefault("schema_version", 1)
                state.setdefault("items", {}).setdefault(
                    preference_id,
                    {
                        "id": preference_id,
                        "skill": skill,
                        "item_id": item_id,
                        "text": event["preference"],
                        "active": True,
                        "learned_at": event["created_at"],
                    },
                )

            # Always reconcile, including on an idempotent retry after a crash
            # between the meter write and this open-diary projection.
            self.preferences.update(sync_preference)
        return result

    def promote(self, skill: str) -> dict[str, Any]:
        """Explicitly promote a full meter; promotion never happens implicitly."""
        skill = _valid_key(skill, "skill")
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            meter = state.setdefault("skills", {}).setdefault(skill, new_meter(skill))
            level = meter.get("level", "OBSERVE")
            if level == "AUTONOMOUS":
                raise PromotionLocked(f"{skill} is already AUTONOMOUS")
            if int(meter.get("xp", 0)) < PROMOTION_XP:
                raise PromotionLocked(f"{skill} needs {PROMOTION_XP} XP to promote")
            old_level = level
            meter["level"] = LEVELS[LEVELS.index(level) + 1]
            meter["xp"] = 0
            meter["eligible_for_promotion"] = False
            meter["updated_at"] = _now()
            meter.setdefault("history", []).append(
                {"action": "promote", "from": old_level, "to": meter["level"], "at": meter["updated_at"]}
            )
            result.update(meter)

        self.store.update(mutate)
        return result

    def demote(self, skill: str) -> dict[str, Any]:
        """Demote one rung with one action; OBSERVE is the floor."""
        skill = _valid_key(skill, "skill")
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            meter = state.setdefault("skills", {}).setdefault(skill, new_meter(skill))
            level = meter.get("level", "OBSERVE")
            old_level = level
            if level != "OBSERVE":
                meter["level"] = LEVELS[LEVELS.index(level) - 1]
            meter["xp"] = 0
            meter["eligible_for_promotion"] = False
            meter["updated_at"] = _now()
            meter.setdefault("history", []).append(
                {"action": "demote", "from": old_level, "to": meter["level"], "at": meter["updated_at"]}
            )
            result.update(meter)

        self.store.update(mutate)
        return result

    def is_autonomous(self, skill: str) -> bool:
        return self.get(skill).get("level") == "AUTONOMOUS"


def record_verdict(skill: str, item_id: str, verdict: str, **kwargs: Any) -> dict[str, Any]:
    """Convenience wrapper using the production state directory."""
    return TrustLadder().record_verdict(skill, item_id, verdict, **kwargs)
