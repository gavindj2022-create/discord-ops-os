"""Audit + lockdown of channel visibility for the Limitless Discord OS.

Dry run (prints a who-can-see-what table and the planned lockdown):
    python audit_permissions.py

Apply the founder-only lockdown to the LOCKDOWN_CHANNELS list:
    python audit_permissions.py --apply

Before patching anything, the current overwrites of every affected channel are
saved to permissions_backup_<timestamp>.json so the lockdown is reversible:
    python audit_permissions.py --restore permissions_backup_<timestamp>.json
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from discord_lib import api, load_json
from discord_structure import EVERYONE_DENY, FOUNDER_ALLOW, founder_only_overwrites

HERE = Path(__file__).parent

# Channels that hold business-private material and must be founder-only before
# any hire joins the server. #welcome #announcements #general #resources #wins
# stay public on purpose.
LOCKDOWN_CHANNELS = [
    "alerts",
    "alfred",
    "capture",
    "clients",
    "command",
    "daily",
    "daily-brief",
    "dashboard",
    "forms",
    "ideas",
    "leads",
    "logs",
    "money",
    "outbound",
    "project-feed",
    "websites",
]


def plain_name(channel_name):
    """Strip the emoji/decoration prefix: '🧲-leads' -> 'leads'."""
    return channel_name.lstrip("".join(ch for ch in channel_name if not ch.isascii())).lstrip("-")

CHANNEL_TYPES = {0: "text", 2: "voice", 4: "category", 5: "news", 15: "forum"}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Audit channel visibility; lock down private channels.")
    parser.add_argument("--apply", action="store_true",
                        help="Patch founder-only overwrites onto the lockdown list.")
    parser.add_argument("--restore", metavar="BACKUP_JSON",
                        help="Restore overwrites from a permissions_backup_*.json file.")
    return parser.parse_args(argv)


def visibility(channel, guild_id, founder_role_id):
    """Classify a channel from its permission overwrites."""
    overwrites = channel.get("permission_overwrites") or []
    everyone = next((o for o in overwrites if str(o["id"]) == str(guild_id)), None)
    founder = next((o for o in overwrites if str(o["id"]) == str(founder_role_id)), None)
    everyone_denied = everyone and int(everyone.get("deny") or 0) & (1 << 10)
    if everyone_denied and founder:
        return "FOUNDER-ONLY"
    if everyone_denied:
        return "HIDDEN (no founder allow!)"
    if overwrites:
        return "CUSTOM"
    return "PUBLIC"


def audit(channels, guild_id, founder_role_id):
    print(f"{'channel':<28} {'type':<9} {'visibility':<26} lockdown?")
    print("-" * 78)
    for channel in sorted(channels, key=lambda c: (c.get("type", 0) != 4, c.get("position", 0))):
        vis = visibility(channel, guild_id, founder_role_id)
        flag = "-> LOCK" if plain_name(channel["name"]) in LOCKDOWN_CHANNELS and vis != "FOUNDER-ONLY" else ""
        ctype = CHANNEL_TYPES.get(channel.get("type"), str(channel.get("type")))
        print(f"#{channel['name']:<27} {ctype:<9} {vis:<26} {flag}")


def backup_overwrites(channels, targets):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = HERE / f"permissions_backup_{stamp}.json"
    data = {
        c["id"]: {"name": c["name"], "permission_overwrites": c.get("permission_overwrites") or []}
        for c in channels if c["name"] in targets
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Backed up current overwrites of {len(data)} channels -> {path.name}")
    return path


def restore(backup_file):
    data = json.loads(Path(backup_file).read_text(encoding="utf-8"))
    for channel_id, entry in data.items():
        api("PATCH", f"/channels/{channel_id}",
            json={"permission_overwrites": entry["permission_overwrites"]})
        print(f"  restored #{entry['name']}")
        time.sleep(0.2)
    print("Restore complete.")


def main(argv=None):
    args = parse_args(argv)
    if args.restore:
        restore(args.restore)
        return

    ids = load_json("ids.json")
    guild_id = str(ids["guild"])
    founder_role_id = (ids.get("roles", {}) or {}).get("Founder")
    bot_role_id = (ids.get("roles", {}) or {}).get("Bot")
    if not founder_role_id:
        raise SystemExit("Founder role missing from ids.json.")

    channels = api("GET", f"/guilds/{guild_id}/channels")
    audit(channels, guild_id, founder_role_id)

    to_lock = [c for c in channels
               if plain_name(c["name"]) in LOCKDOWN_CHANNELS
               and visibility(c, guild_id, founder_role_id) != "FOUNDER-ONLY"]
    if not to_lock:
        print("\nNothing to lock down — all listed channels are already founder-only.")
        return
    if not args.apply:
        print(f"\nDry run: {len(to_lock)} channels would be locked founder-only "
              f"({', '.join('#' + c['name'] for c in to_lock)}). Use --apply.")
        return

    backup_overwrites(channels, {c["name"] for c in to_lock})
    overwrites = founder_only_overwrites(guild_id, founder_role_id, bot_role_id)
    for channel in to_lock:
        api("PATCH", f"/channels/{channel['id']}", json={"permission_overwrites": overwrites})
        print(f"  locked #{channel['name']}")
        time.sleep(0.2)
    print(f"\nLockdown complete: {len(to_lock)} channels are now founder-only.")


if __name__ == "__main__":
    main()
