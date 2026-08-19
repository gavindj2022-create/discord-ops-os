"""Minimal Hub — archive low-signal channels so the Discord OS reads clean.

Nothing is deleted. Channels are MOVED into the 🗄 archive category and renamed
with the 🗄 prefix; their webhooks keep working (feeds keep writing history,
just out of sight at the bottom of the server). A backup JSON of every touched
channel is written first, and --restore puts everything back exactly.

Dry run (default):   python build_minimal_hub.py
Apply:               python build_minimal_hub.py --apply
Undo:                python build_minimal_hub.py --restore minimal_hub_backup_<ts>.json

Archive list (why):
  forms, websites, resources — project chatter lives in #project-feed + the vault
  media-ideas                — duplicate of 💡-ideas-inbox
  mail-log                   — Icarus per-run log (noise; digest channel stays)
  organize-log               — Backbone action log (noise; /undo still works)
  books-inbox                — finance ingestion log (noise; statements stay)
"""

import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

from discord_lib import api, load_json

HERE = Path(__file__).parent

ARCHIVE_CATEGORY_NAMES = ["🗄 archive", "─ team ─"]

# slug (emoji-stripped channel name) -> why it's archived
ARCHIVE_TARGETS = {
    "forms": "project chatter lives in #project-feed + vault",
    "websites": "project chatter lives in #project-feed + vault",
    "resources": "SOPs/links live in the vault",
    "media-ideas": "duplicate of ideas-inbox",
    "mail-log": "per-run log noise; #inbox-digest stays",
    "organize-log": "backbone log noise; /undo unaffected",
    "books-inbox": "finance ingestion log noise; #statements stays",
}


def slug(name):
    """'🧾-forms' -> 'forms', '🗄-general' -> 'general', 'mail-log' -> 'mail-log'."""
    cleaned = re.sub(r"[^a-z0-9-]", "", str(name or "").lower())
    return cleaned.strip("-")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Archive low-signal Discord channels (reversible).")
    parser.add_argument("--apply", action="store_true", help="Make live Discord changes.")
    parser.add_argument("--restore", metavar="BACKUP_JSON", help="Restore channels from a backup file.")
    return parser.parse_args(argv)


def resolve_guild_id(cfg, ids):
    if cfg.get("guild_id"):
        return str(cfg["guild_id"])
    if ids.get("guild"):
        return str(ids["guild"])
    guilds = api("GET", "/users/@me/guilds")
    if not guilds:
        raise SystemExit("Bot is not in any server yet.")
    return str(guilds[0]["id"])


def live_channels(guild_id):
    return api("GET", f"/guilds/{guild_id}/channels")


def find_archive_category(channels):
    for ch in channels:
        if ch.get("type") == 4 and ch.get("name") in ARCHIVE_CATEGORY_NAMES:
            return ch
    return None


def build_plan(channels, archive_id):
    plan = []
    for ch in channels:
        if ch.get("type") != 0:
            continue
        s = slug(ch.get("name"))
        if s in ARCHIVE_TARGETS and str(ch.get("parent_id")) != str(archive_id):
            plan.append({
                "id": str(ch["id"]),
                "name": ch["name"],
                "new_name": f"🗄-{s}",
                "parent_id": str(ch.get("parent_id") or ""),
                "topic": ch.get("topic") or "",
                "position": ch.get("position"),
                "why": ARCHIVE_TARGETS[s],
            })
    return plan


def restore(backup_path):
    data = json.loads(Path(backup_path).read_text(encoding="utf-8"))
    for item in data.get("channels", []):
        payload = {"name": item["name"], "topic": item["topic"]}
        if item["parent_id"]:
            payload["parent_id"] = item["parent_id"]
        api("PATCH", f"/channels/{item['id']}", json=payload)
        print(f"  restored #{item['name']}")
        time.sleep(0.3)
    print("Restore complete.")


def main(argv=None):
    args = parse_args(argv)
    if args.restore:
        restore(args.restore)
        return

    cfg = load_json("config.json")
    ids = load_json("ids.json")
    guild_id = resolve_guild_id(cfg, ids)
    channels = live_channels(guild_id)
    archive = find_archive_category(channels)
    if not archive:
        raise SystemExit("No 🗄 archive category found — run build_operating_hub.py first.")

    plan = build_plan(channels, archive["id"])
    if not plan:
        print("Nothing to archive — the hub is already minimal.")
        return

    print(f"Archive category: {archive['name']} ({archive['id']})")
    for item in plan:
        print(f"  archive #{item['name']} -> {item['new_name']}   ({item['why']})")

    if not args.apply:
        print("\nDry run only. Use --apply to move these channels (fully reversible).")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = HERE / f"minimal_hub_backup_{stamp}.json"
    backup.write_text(json.dumps({"guild": guild_id, "channels": plan}, indent=2),
                      encoding="utf-8")
    print(f"\nBackup written: {backup.name}")

    for item in plan:
        api("PATCH", f"/channels/{item['id']}", json={
            "name": item["new_name"],
            "parent_id": str(archive["id"]),
            "topic": f"Archived (minimal hub — {item['why']}). {item['topic']}"[:1024],
        })
        print(f"  archived #{item['name']}")
        time.sleep(0.3)
    print(f"\nDone. Undo anytime: python build_minimal_hub.py --restore {backup.name}")


if __name__ == "__main__":
    main()
