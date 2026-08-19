"""Cross-process ingress queue for the local Olivia HUD.

The HUD may enqueue an emergency PAUSE request, but only the Discord bot
consumes it and writes authoritative Brand OS state.
"""

from datetime import datetime, timezone
from pathlib import Path
import uuid

from brand_store import AtomicJSONStore


def _state():
    return {"schema_version": 1, "commands": []}


class BrandCommandQueue:
    def __init__(self, state_dir: str | Path | None = None):
        self.store = AtomicJSONStore("hud_commands", _state, state_dir)

    def enqueue_pause(self, paused: bool, source: str = "brand_hud") -> dict:
        command = {
            "id": f"hud_{uuid.uuid4().hex[:16]}",
            "type": "pause",
            "paused": bool(paused),
            "source": str(source)[:80],
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "processed_at": None,
        }

        def mutate(state):
            state.setdefault("schema_version", 1)
            state.setdefault("commands", []).append(command)
            state["commands"] = state["commands"][-100:]

        self.store.update(mutate)
        return command

    def pending(self, limit: int = 20) -> list[dict]:
        rows = [row for row in self.store.load().get("commands", [])
                if not row.get("processed_at")]
        return rows[:max(0, int(limit))]

    def mark_processed(self, command_id: str) -> dict | None:
        result = {}

        def mutate(state):
            for row in state.setdefault("commands", []):
                if row.get("id") == command_id:
                    if not row.get("processed_at"):
                        row["processed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    result.update(row)
                    return

        self.store.update(mutate)
        return result or None
