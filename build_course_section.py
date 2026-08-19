"""Non-destructive migration for the 🎓 course section of the Limitless Discord OS.

Dry run:
    python build_course_section.py

Apply to Discord:
    python build_course_section.py --apply

Creates the @Course Member role and the 🎓 course category (#course-community,
#course-help) — hidden from @everyone, visible to Founder + Course Member +
Dev/Sales teams. Writes ids into ids.json. Safe to re-run.
"""

import argparse
import time

from discord_lib import api, load_json, save_json
from discord_structure import (
    BOT_ALLOW,
    COURSE_CATEGORY_KEY,
    COURSE_CATEGORY_NAME,
    COURSE_CHANNELS,
    COURSE_ROLE,
    EVERYONE_DENY,
    FOUNDER_ALLOW,
    TEAM_MEMBER_ALLOW,
    merge_ids,
)
from build_team_section import (
    by_name,
    ensure_category,
    ensure_role,
    ensure_text_channel,
    resolve_guild_id,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Create or update the 🎓 course Discord section.")
    parser.add_argument("--apply", action="store_true",
                        help="Make live Discord API changes. Omit for dry-run output.")
    return parser.parse_args(argv)


def course_overwrites(guild_id, founder_role_id, course_role_id, bot_role_id=None,
                      extra_role_ids=()):
    overwrites = [
        {"id": str(guild_id), "type": 0, "deny": str(EVERYONE_DENY)},
        {"id": str(founder_role_id), "type": 0, "allow": str(FOUNDER_ALLOW)},
        {"id": str(course_role_id), "type": 0, "allow": str(TEAM_MEMBER_ALLOW)},
    ]
    for role_id in extra_role_ids:
        if role_id:
            overwrites.append({"id": str(role_id), "type": 0, "allow": str(TEAM_MEMBER_ALLOW)})
    if bot_role_id:
        overwrites.append({"id": str(bot_role_id), "type": 0, "allow": str(BOT_ALLOW)})
    return overwrites


def main(argv=None):
    args = parse_args(argv)
    if not args.apply:
        print("Dry run only. Use --apply to change Discord.")
        print(f"Role: @{COURSE_ROLE['name']}")
        print(f"Category: {COURSE_CATEGORY_NAME}")
        for channel in COURSE_CHANNELS:
            print(f"  #{channel['name']} [{channel['mode']}]")
        return

    cfg = load_json("config.json")
    ids = load_json("ids.json")
    guild_id = resolve_guild_id(cfg, ids)
    guild = api("GET", f"/guilds/{guild_id}")
    roles_by_name = by_name(api("GET", f"/guilds/{guild_id}/roles"))
    channels_by_name = by_name(api("GET", f"/guilds/{guild_id}/channels"))

    print(f"Building 🎓 course in: {guild['name']} ({guild_id})")

    roles = ids.get("roles", {}) or {}
    founder_role_id = roles.get("Founder") or (roles_by_name.get("Founder", {}) or {}).get("id")
    bot_role_id = roles.get("Bot") or (roles_by_name.get("Bot", {}) or {}).get("id")
    if not founder_role_id:
        raise SystemExit("Founder role not found — run build_personal_section.py --apply first.")

    course_role_id = ensure_role(guild_id, roles_by_name, COURSE_ROLE, args.apply)
    extra = (roles.get("Dev Team"), roles.get("Sales Team"))

    overwrites = course_overwrites(guild_id, founder_role_id, course_role_id, bot_role_id, extra)

    # ensure_category/ensure_text_channel are the finance/team-builder helpers,
    # parameterized here via module-level names they read from their own module,
    # so pass explicit names instead.
    category_id = ensure_category_named(guild_id, channels_by_name, overwrites, args.apply)
    channel_ids = {}
    for channel in COURSE_CHANNELS:
        channel_ids[channel["name"]] = ensure_text_channel(
            guild_id, category_id, channels_by_name, channel, overwrites, args.apply)

    merged = merge_ids(ids, {
        "guild": guild_id,
        "roles": {COURSE_ROLE["name"]: course_role_id},
        "categories": {COURSE_CATEGORY_KEY: category_id},
        "channels": channel_ids,
    })
    save_json("ids.json", merged)
    print("\n🎓 course migration complete. ids.json updated.")


def ensure_category_named(guild_id, channels_by_name, overwrites, apply):
    existing = channels_by_name.get(COURSE_CATEGORY_NAME)
    payload = {"name": COURSE_CATEGORY_NAME, "type": 4, "permission_overwrites": overwrites}
    if existing:
        if apply:
            api("PATCH", f"/channels/{existing['id']}", json={"permission_overwrites": overwrites})
            time.sleep(0.2)
        print(f"  category exists {COURSE_CATEGORY_NAME}")
        return existing["id"]
    if not apply:
        print(f"  would create category {COURSE_CATEGORY_NAME}")
        return f"dry-run-{COURSE_CATEGORY_KEY}"
    created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
    print(f"  category {COURSE_CATEGORY_NAME}")
    time.sleep(0.3)
    return created["id"]


if __name__ == "__main__":
    main()
