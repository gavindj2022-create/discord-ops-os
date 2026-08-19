"""Deterministic Brand Brief and recap builders (maximum three decisions)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from brand_engine import AUTO_POST, BrandEngine
from mood_engine import MoodEngine
from quests import QuestLog
from usage_ledger import UsageLedger


MAX_DECISIONS = 3


class BrandBrief:
    def __init__(self, state_dir: str | Path | None = None) -> None:
        self.engine = BrandEngine(state_dir)
        self.quests = QuestLog(state_dir)
        self.moods = MoodEngine(state_dir)
        self.usage = UsageLedger(state_dir)

    def _decisions(self) -> list[dict[str, Any]]:
        decisions: list[dict[str, Any]] = []
        notes = self.engine.notes.load().get("notes", [])
        for note in notes:
            if note.get("status") != "needs_gav":
                continue
            decisions.append(
                {
                    "kind": "note",
                    "id": note["id"],
                    "title": (note.get("plan", {}).get("objective") or note.get("text", "Note"))[:90],
                    "summary": note.get("plan", {}).get("next_action") or "Olivia needs your call.",
                }
            )
        items = self.engine.content.load().get("items", {})
        for item in sorted(items.values(), key=lambda row: row.get("created_at", "")):
            if item.get("status") != "proposed":
                continue
            autonomous = self.engine.trust.is_autonomous(item["skill"])
            decisions.append(
                {
                    "kind": "content_mode",
                    "id": item["id"],
                    "title": item.get("topic", "Content proposal")[:90],
                    "summary": f"{item.get('platform')} · {item.get('pillar')} · {item.get('offer')}",
                    "buttons": [
                        {"label": "Full Engine", "custom_id": f"cmode:full:{item['id']}"},
                        {"label": "Plan + Prompts", "custom_id": f"cmode:prompts:{item['id']}"},
                        {
                            "label": "Auto-Post" if autonomous else "Auto-Post 🔒",
                            "custom_id": f"cmode:auto:{item['id']}",
                            "disabled": not autonomous,
                        },
                    ],
                }
            )
        return decisions[:MAX_DECISIONS]

    def build_daily(self, day: date | None = None) -> dict[str, Any]:
        day = day or date.today()
        mood = self.moods.presentation(weekday=day.weekday())
        quests = self.quests.current(day)
        decisions = self._decisions()
        active = next(
            (quest for quest in quests.get("quests", []) if quest.get("status") == "open"),
            None,
        )
        return {
            "type": "brand_brief",
            "date": day.isoformat(),
            "title": "OLIVIA · DAILY SIGNAL",
            "opener": mood["brief_opener"],
            "mood": mood,
            "paused": self.engine.paused("all"),
            "active_quest": active,
            "decisions": decisions,
            "decision_count": len(decisions),
            "footer": "Limitless · Olivia Brand OS",
        }

    def build_recap(self, day: date | None = None) -> dict[str, Any]:
        day = day or date.today()
        quests = self.quests.current(day).get("quests", [])
        content = self.engine.content.load().get("items", {}).values()
        day_key = day.isoformat()
        return {
            "type": "brand_recap",
            "date": day_key,
            "title": "OLIVIA · DAY RECAP",
            "quests_done": sum(q.get("status") == "done" for q in quests),
            "quests_total": len(quests),
            "content_shipped": sum(
                row.get("status") in {"ready", "published"}
                and str(row.get("updated_at", "")).startswith(day_key)
                for row in content
            ),
            "usage": self.usage.rollup(days=1, through=day),
            "footer": "Limitless · Olivia Brand OS",
        }


def brief_embed(brief: dict[str, Any]) -> dict[str, Any]:
    """Convert a brief payload to a discord.py-compatible embed dictionary."""
    fields = []
    quest = brief.get("active_quest")
    if quest:
        fields.append(
            {
                "name": f"⚔ MAIN QUEST · +{quest.get('xp', 0)} XP",
                "value": quest.get("title", "—"),
                "inline": False,
            }
        )
    for index, decision in enumerate(brief.get("decisions", [])[:MAX_DECISIONS], 1):
        fields.append(
            {
                "name": f"{index}. {decision.get('title', 'Decision')}",
                "value": decision.get("summary", "Choose below."),
                "inline": False,
            }
        )
    if not brief.get("decisions"):
        fields.append({"name": "Signal", "value": "No decisions waiting.", "inline": False})
    return {
        "title": brief.get("title", "OLIVIA · DAILY SIGNAL"),
        "description": brief.get("opener"),
        "color": brief.get("mood", {}).get("color", 0x6C63FF),
        "fields": fields,
        "footer": {"text": brief.get("footer", "Limitless · Olivia Brand OS")},
    }
