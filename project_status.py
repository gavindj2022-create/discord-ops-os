"""Maintains the live status board in #dashboard.

Posts one embed and edits it in place on every run, so the channel stays a
single always-current board. Message ID persisted in dashboard_state.json.
Scheduled daily; run manually any time to refresh.
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discord_lib import (edit_webhook_message, embed, load_json, post_webhook,
                         progress_bar, save_json, syslog)

INDEX = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain\Projects\_command_center_project_index.json")

ICON = {"active": "🟢", "early": "🟡", "blocked": "🔴", "done": "✅"}


def build_embed():
    data = json.loads(INDEX.read_text(encoding="utf-8"))
    projects = sorted(data.get("projects", []),
                      key=lambda p: ({"blocked": 0, "active": 1, "early": 2}.get(p.get("status"), 3),
                                     -p.get("progress", 0)))
    lines = []
    for p in projects:
        pct = p.get("progress", 0)
        lines.append(f"{ICON.get(p.get('status'), '⚪')} **{p['name']}**\n"
                     f"`{progress_bar(pct)}` {pct}%")
    return embed(
        title="STATUS BOARD",
        description="\n\n".join(lines) or "No projects indexed.",
        footer=f"Limitless · Alfred · updated {time.strftime('%b %d, %I:%M %p')}",
    )


def main():
    hooks = load_json("webhooks.json")
    url = hooks["dashboard"]
    e = build_embed()
    state = load_json("dashboard_state.json")
    if state.get("message_id"):
        try:
            edit_webhook_message(url, state["message_id"], [e])
            print("Dashboard updated in place.")
            return
        except RuntimeError:
            pass  # message deleted — post fresh below
    msg = post_webhook(url, embeds=[e])
    save_json("dashboard_state.json", {"message_id": msg["id"]})
    print("Dashboard posted (new board message).")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        syslog(f"project_status failed: {exc}", "error")
        raise
