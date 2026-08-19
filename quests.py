"""Daily/weekly quest log and idempotent player XP ledger."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from brand_store import AtomicJSONStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _quest_state() -> dict[str, Any]:
    return {"schema_version": 1, "days": {}}


def _game_state() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "player_xp": 0,
        "player_level": 1,
        "olivia_level": 1,
        "kpis": {
            "leads": 0,
            "conversations": 0,
            "content_shipped": 0,
            "content_planned": 0,
            "audience_growth": 0,
            "revenue": 0,
            "pipeline": 0,
        },
        "completed_quest_ids": [],
    }


def _quest(kind: str, title: str, description: str, xp: int) -> dict[str, Any]:
    if kind not in {"main", "side"}:
        raise ValueError("quest type must be main or side")
    if not str(title).strip() or xp < 0:
        raise ValueError("quest title is required and XP cannot be negative")
    return {
        "id": f"qst_{uuid.uuid4().hex[:16]}",
        "type": kind,
        "title": str(title).strip(),
        "description": str(description).strip(),
        "xp": int(xp),
        "status": "open",
        "created_at": _now(),
        "completed_at": None,
    }


class QuestLog:
    def __init__(self, state_dir: str | Path | None = None) -> None:
        self.quests = AtomicJSONStore("quests", _quest_state, state_dir)
        self.game = AtomicJSONStore("game_state", _game_state, state_dir)

    def create_day(
        self,
        day: date | str,
        *,
        main: str | dict[str, Any],
        sides: Iterable[str | dict[str, Any]] = (),
    ) -> dict[str, Any]:
        day_key = day.isoformat() if isinstance(day, date) else str(day)
        date.fromisoformat(day_key)
        result: dict[str, Any] = {}

        def details(value: str | dict[str, Any], default_xp: int) -> tuple[str, str, int]:
            if isinstance(value, dict):
                return (
                    str(value.get("title", "")),
                    str(value.get("description", "")),
                    int(value.get("xp", default_xp)),
                )
            return str(value), "", default_xp

        def mutate(state: dict[str, Any]) -> None:
            days = state.setdefault("days", {})
            if day_key in days:
                result.update(days[day_key])
                return
            main_title, main_desc, main_xp = details(main, 50)
            rows = [_quest("main", main_title, main_desc, main_xp)]
            for side in sides:
                title, description, xp = details(side, 20)
                rows.append(_quest("side", title, description, xp))
            record = {"date": day_key, "quests": rows, "created_at": _now()}
            days[day_key] = record
            result.update(record)

        self.quests.update(mutate)
        return result

    def plan_to_quests(self, day: date | str, plan: dict[str, Any]) -> dict[str, Any]:
        main = plan.get("main") or plan.get("revenue")
        if not main:
            raise ValueError("day plan requires a main/revenue quest")
        return self.create_day(day, main=main, sides=plan.get("sides", plan.get("content", [])))

    def current(self, day: date | str | None = None) -> dict[str, Any]:
        day_key = (
            day.isoformat() if isinstance(day, date) else str(day) if day else date.today().isoformat()
        )
        return self.quests.load().get("days", {}).get(day_key, {"date": day_key, "quests": []})

    def add_quest(
        self,
        day: date | str,
        *,
        kind: str,
        title: str,
        description: str = "",
        xp: int = 20,
        source_id: str | None = None,
    ) -> dict[str, Any]:
        """Add one idempotent quest without replacing the existing day plan."""
        day_key = day.isoformat() if isinstance(day, date) else str(day)
        date.fromisoformat(day_key)
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            days = state.setdefault("days", {})
            if source_id:
                for record in days.values():
                    for existing in record.get("quests", []):
                        if existing.get("source_id") == source_id:
                            result.update(existing)
                            return
            record = days.setdefault(
                day_key,
                {"date": day_key, "quests": [], "created_at": _now()},
            )
            quest = _quest(kind, title, description, xp)
            quest["source_id"] = source_id
            record.setdefault("quests", []).append(quest)
            result.update(quest)

        self.quests.update(mutate)
        return result

    def _find(self, quest_id: str) -> dict[str, Any] | None:
        for record in self.quests.load().get("days", {}).values():
            for quest in record.get("quests", []):
                if quest.get("id") == quest_id:
                    return quest
        return None

    def complete(self, quest_id: str, kpi_delta: dict[str, float] | None = None) -> dict[str, Any]:
        result: dict[str, Any] = {}
        known_kpis = self.game.load().get("kpis", {})
        unknown_kpis = set(kpi_delta or {}) - set(known_kpis)
        if unknown_kpis:
            raise ValueError(f"unknown KPI: {sorted(unknown_kpis)[0]}")

        def mark_quest(state: dict[str, Any]) -> None:
            for record in state.setdefault("days", {}).values():
                for quest in record.get("quests", []):
                    if quest.get("id") != quest_id:
                        continue
                    applied = quest.get("status") != "done"
                    if applied:
                        quest["status"] = "done"
                        quest["completed_at"] = _now()
                    result.update({"applied": applied, "quest": quest})
                    return
            raise ValueError(f"unknown quest: {quest_id}")

        self.quests.update(mark_quest)
        quest = result["quest"]

        def award(state: dict[str, Any]) -> None:
            completed = state.setdefault("completed_quest_ids", [])
            if quest_id in completed:
                return
            completed.append(quest_id)
            state["player_xp"] = int(state.get("player_xp", 0)) + int(quest.get("xp", 0))
            state["player_level"] = 1 + state["player_xp"] // 100
            kpis = state.setdefault("kpis", {})
            for key, delta in (kpi_delta or {}).items():
                kpis[key] = float(kpis.get(key, 0)) + float(delta)

        game = self.game.update(award)
        result["game"] = game
        return result

    def skip(self, quest_id: str) -> dict[str, Any]:
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            for record in state.setdefault("days", {}).values():
                for quest in record.get("quests", []):
                    if quest.get("id") == quest_id:
                        if quest.get("status") == "done":
                            raise ValueError("completed quests cannot be skipped")
                        quest["status"] = "skipped"
                        result.update(quest)
                        return
            raise ValueError(f"unknown quest: {quest_id}")

        self.quests.update(mutate)
        return result

    def sync_olivia_level(self, trust_state: dict[str, Any], wins_contributed: int = 0) -> int:
        """Derive Olivia's own level from earned trust rungs and contributed wins."""
        rung_points = {"OBSERVE": 0, "PROPOSE": 25, "AUTONOMOUS": 60}
        meters = trust_state.get("skills", {}).values()
        trust_points = sum(rung_points.get(meter.get("level"), 0) for meter in meters)
        level = 1 + max(0, trust_points + int(wins_contributed) * 10) // 100

        def mutate(state: dict[str, Any]) -> None:
            state["olivia_level"] = level

        self.game.update(mutate)
        return level
