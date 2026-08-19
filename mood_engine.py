"""Context-driven Olivia mood selection and presentation copy."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from brand_store import AtomicJSONStore


SHARP = "sharp"
HYPE = "hype"
CALM = "calm"
COACH = "coach"
MOODS = (SHARP, HYPE, CALM, COACH)

COPY = {
    SHARP: {
        "label": "Sharp right-hand",
        "color": 0x6C63FF,
        "brief_openers": ["Here is the move.", "Signal is clean. Let’s execute."],
        "nudge": "One move unlocks the rest: {action}",
    },
    HYPE: {
        "label": "Hype partner",
        "color": 0xF6C344,
        "brief_openers": ["Momentum is real. Let’s stack another win.", "We’re cooking—keep the streak alive."],
        "nudge": "You’ve got momentum. Next win: {action}",
    },
    CALM: {
        "label": "Calm operator",
        "color": 0x4DB6AC,
        "brief_openers": ["Heavy day. I trimmed this to what matters.", "Low noise today—one clean move at a time."],
        "nudge": "No rush. When you have the window: {action}",
    },
    COACH: {
        "label": "Coach",
        "color": 0xFF8A65,
        "brief_openers": ["Reset, don’t spiral. Win the next block.", "The miss is data. Here’s the recovery move."],
        "nudge": "Let’s close the loop: {action}",
    },
}


def _state() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "current": SHARP,
        "reason": "default",
        "changed_at": None,
        "history": [],
    }


class MoodEngine:
    def __init__(self, state_dir: str | Path | None = None) -> None:
        self.store = AtomicJSONStore("mood_state", _state, state_dir)

    def choose(
        self,
        *,
        win_streak: int = 0,
        slipped_blocks: int = 0,
        heavy_day: bool = False,
        sleep_hours: float | None = None,
    ) -> dict[str, Any]:
        if heavy_day or (sleep_hours is not None and sleep_hours < 5.5):
            mood, reason = CALM, "heavy_or_low_sleep_day"
        elif slipped_blocks >= 2:
            mood, reason = COACH, "slipped_blocks"
        elif win_streak >= 3:
            mood, reason = HYPE, "win_streak"
        else:
            mood, reason = SHARP, "default"

        def mutate(state: dict[str, Any]) -> None:
            if state.get("current") != mood:
                stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
                state.setdefault("history", []).append(
                    {"from": state.get("current"), "to": mood, "reason": reason, "at": stamp}
                )
                state["history"] = state["history"][-30:]
                state["changed_at"] = stamp
            state["current"] = mood
            state["reason"] = reason

        state = self.store.update(mutate)
        return self.presentation(state["current"])

    def presentation(self, mood: str | None = None, weekday: int | None = None) -> dict[str, Any]:
        mood = mood or self.store.load().get("current", SHARP)
        if mood not in MOODS:
            mood = SHARP
        pack = COPY[mood]
        day = datetime.now().weekday() if weekday is None else weekday
        return {
            "mood": mood,
            "label": pack["label"],
            "color": pack["color"],
            "brief_opener": pack["brief_openers"][day % len(pack["brief_openers"])],
            "nudge_template": pack["nudge"],
        }
