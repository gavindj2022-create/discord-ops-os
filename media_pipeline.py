"""Live content pipeline board for #content-pipeline.

One always-current kanban embed (edited in place, mirroring project_status.py)
tracking every video through: Idea -> Scripted -> Generating -> Ready -> Published.

Cards are keyed by brief id so the same card follows a piece of content from the
morning brief all the way to publish. State: media_pipeline_state.json.
"""

import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discord_lib import edit_webhook_message, embed, load_json, post_webhook, save_json, syslog

STATE_FILE = "media_pipeline_state.json"

STAGES = [
    ("idea", "💡 Idea"),
    ("scripted", "✍️ Scripted"),
    ("generating", "🎬 Generating"),
    ("ready", "✅ Ready"),
    ("published", "🚀 Published"),
]
STAGE_KEYS = [key for key, _ in STAGES]
STAGE_LABEL = dict(STAGES)


# ── state ──

def load_state():
    state = load_json(STATE_FILE) or {}
    state.setdefault("cards", {})
    return state


def save_state(state):
    save_json(STATE_FILE, state)


def upsert_card(card_id, *, topic=None, stage=None, **extra):
    """Create or update a pipeline card, then re-render the board."""
    state = load_state()
    card = state["cards"].get(card_id, {"id": card_id, "created": _now()})
    if topic is not None:
        card["topic"] = topic
    if stage is not None:
        if stage not in STAGE_KEYS:
            raise ValueError(f"unknown stage: {stage}")
        card["stage"] = stage
    card.update(extra)
    card["updated"] = _now()
    card.setdefault("stage", "scripted")
    state["cards"][card_id] = card
    save_state(state)
    try:
        render(state)
    except Exception as exc:  # board refresh is best-effort
        syslog(f"media_pipeline render failed: {exc}", "warn")
    return card


def set_stage(card_id, stage):
    return upsert_card(card_id, stage=stage)


def _now():
    return datetime.now().isoformat(timespec="seconds")


# ── rendering ──

def build_embed(state=None):
    state = state or load_state()
    cards = list(state["cards"].values())
    fields = []
    for key, label in STAGES:
        in_stage = [c for c in cards if c.get("stage") == key]
        if not in_stage:
            value = "—"
        else:
            lines = []
            for c in sorted(in_stage, key=lambda x: x.get("updated", ""), reverse=True)[:8]:
                topic = (c.get("topic") or c["id"])[:60]
                link = c.get("url")
                lines.append(f"• [{topic}]({link})" if link else f"• {topic}")
            value = "\n".join(lines)
        fields.append({"name": f"{label} ({len(in_stage)})", "value": value[:1000], "inline": False})
    return embed(
        title="🎞️ CONTENT PIPELINE",
        description="Faceless video pipeline — idea to published.",
        fields=fields,
        color=0xF39C12,
        footer=f"Limitless · Media Studio · updated {time.strftime('%b %d, %I:%M %p')}",
    )


def render(state=None):
    state = state or load_state()
    url = (load_json("webhooks.json") or {}).get("content_pipeline")
    if not url:
        return None
    e = build_embed(state)
    if state.get("message_id"):
        try:
            edit_webhook_message(url, state["message_id"], [e])
            return state["message_id"]
        except RuntimeError:
            pass  # message was deleted — post a fresh board below
    msg = post_webhook(url, embeds=[e])
    if msg:
        state["message_id"] = msg["id"]
        save_state(state)
        return msg["id"]
    return None


def board_text(state=None):
    """Plain-text board for /media (ephemeral)."""
    state = state or load_state()
    cards = list(state["cards"].values())
    if not cards:
        return "Pipeline is empty. Generate a brief with `/script` to add the first card."
    out = []
    for key, label in STAGES:
        in_stage = [c for c in cards if c.get("stage") == key]
        if not in_stage:
            continue
        out.append(f"**{label}** ({len(in_stage)})")
        for c in sorted(in_stage, key=lambda x: x.get("updated", ""), reverse=True)[:8]:
            out.append(f"  • {(c.get('topic') or c['id'])[:70]}")
    return "\n".join(out)


if __name__ == "__main__":
    print(board_text())
