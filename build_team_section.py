"""Non-destructive migration for the team hub of the Limitless Discord OS.

Dry run:
    python build_team_section.py

Apply to Discord:
    python build_team_section.py --apply

Creates the @Dev Team and @Sales Team roles, the 💻 dev team and 📞 sales team
categories with their five channels each (onboarding/handbook read-only, the
rest read-write for the team, everything hidden from @everyone), and writes the
new ids into ids.json. Safe to re-run.
"""

import argparse
import time

from discord_lib import api, load_json, save_json
from discord_structure import (
    DEV_CATEGORY_KEY,
    DEV_CATEGORY_NAME,
    DEV_CHANNELS,
    SALES_CATEGORY_KEY,
    SALES_CATEGORY_NAME,
    SALES_CHANNELS,
    TEAM_ROLES,
    merge_ids,
    team_overwrites,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Create or update the Dev/Sales team Discord sections.")
    parser.add_argument("--apply", action="store_true",
                        help="Make live Discord API changes. Omit for dry-run output.")
    return parser.parse_args(argv)


def resolve_guild_id(cfg, ids):
    if cfg.get("guild_id"):
        return str(cfg["guild_id"])
    if ids.get("guild"):
        return str(ids["guild"])
    guilds = api("GET", "/users/@me/guilds")
    if not guilds:
        raise SystemExit("Bot is not in any server yet - invite it first.")
    return str(guilds[0]["id"])


def by_name(items, item_type=None):
    found = {}
    for item in items:
        if item_type is None or item.get("type") == item_type:
            found[item["name"]] = item
    return found


def dry_run():
    print("Dry run only. Use --apply to change Discord.")
    for key, role in TEAM_ROLES.items():
        print(f"Role: @{role['name']} ({key})")
    for cat_name, channels in ((DEV_CATEGORY_NAME, DEV_CHANNELS),
                               (SALES_CATEGORY_NAME, SALES_CHANNELS)):
        print(f"Category: {cat_name}")
        for channel in channels:
            print(f"  #{channel['name']} [{channel['mode']}]")


def ensure_role(guild_id, roles_by_name, role_spec, apply):
    existing = roles_by_name.get(role_spec["name"])
    if existing:
        print(f"  role exists @{role_spec['name']}")
        return existing["id"]
    if not apply:
        print(f"  would create role @{role_spec['name']}")
        return f"dry-run-role-{role_spec['name']}"
    created = api("POST", f"/guilds/{guild_id}/roles", json={
        "name": role_spec["name"],
        "color": role_spec["color"],
        "hoist": True,
        "mentionable": True,
    })
    print(f"  role @{role_spec['name']}")
    time.sleep(0.3)
    return created["id"]


def patch_channel(channel_id, payload, apply):
    if not apply:
        return
    api("PATCH", f"/channels/{channel_id}", json=payload)
    time.sleep(0.2)


def ensure_category(guild_id, channels_by_name, name, key, overwrites, apply):
    existing = channels_by_name.get(name)
    payload = {"name": name, "type": 4, "permission_overwrites": overwrites}
    if existing:
        patch_channel(existing["id"], {"permission_overwrites": overwrites}, apply)
        print(f"  category exists {name}")
        return existing["id"]
    if not apply:
        print(f"  would create category {name}")
        return f"dry-run-{key}"
    created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
    print(f"  category {name}")
    time.sleep(0.3)
    return created["id"]


def ensure_text_channel(guild_id, category_id, channels_by_name, channel, overwrites, apply):
    existing = channels_by_name.get(channel["name"])
    payload = {
        "name": channel["name"],
        "type": 0,
        "parent_id": category_id,
        "topic": channel["topic"],
        "permission_overwrites": overwrites,
    }
    if existing:
        patch_channel(existing["id"],
                      {"parent_id": category_id, "topic": channel["topic"],
                       "permission_overwrites": overwrites}, apply)
        print(f"  channel exists #{channel['name']}")
        return existing["id"]
    if not apply:
        print(f"  would create #{channel['name']}")
        return f"dry-run-{channel['name']}"
    created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
    print(f"  channel #{channel['name']}")
    time.sleep(0.3)
    return created["id"]


def build_section(guild_id, channels_by_name, cat_name, cat_key, channels,
                  founder_role_id, team_role_id, bot_role_id, apply):
    category_overwrites = team_overwrites(
        guild_id, founder_role_id, team_role_id, bot_role_id, read_only=False)
    category_id = ensure_category(
        guild_id, channels_by_name, cat_name, cat_key, category_overwrites, apply)
    channel_ids = {}
    for channel in channels:
        overwrites = team_overwrites(
            guild_id, founder_role_id, team_role_id, bot_role_id,
            read_only=(channel["mode"] == "readonly"))
        channel_ids[channel["name"]] = ensure_text_channel(
            guild_id, category_id, channels_by_name, channel, overwrites, apply)
    return category_id, channel_ids


def main(argv=None):
    args = parse_args(argv)
    if not args.apply:
        dry_run()
        return

    cfg = load_json("config.json")
    ids = load_json("ids.json")

    guild_id = resolve_guild_id(cfg, ids)
    me = api("GET", "/users/@me")
    guild = api("GET", f"/guilds/{guild_id}")
    roles_by_name = by_name(api("GET", f"/guilds/{guild_id}/roles"))
    channels_by_name = by_name(api("GET", f"/guilds/{guild_id}/channels"))

    print(f"Building team hub in: {guild['name']} ({guild_id}) as {me['username']}")

    founder_role_id = (ids.get("roles", {}) or {}).get("Founder") or \
        (roles_by_name.get("Founder", {}) or {}).get("id")
    bot_role_id = (ids.get("roles", {}) or {}).get("Bot") or \
        (roles_by_name.get("Bot", {}) or {}).get("id")
    if not founder_role_id:
        raise SystemExit("Founder role not found — run build_personal_section.py --apply first.")

    role_ids = {}
    for key, role_spec in TEAM_ROLES.items():
        role_ids[role_spec["name"]] = ensure_role(guild_id, roles_by_name, role_spec, args.apply)

    dev_cat, dev_channels = build_section(
        guild_id, channels_by_name, DEV_CATEGORY_NAME, DEV_CATEGORY_KEY, DEV_CHANNELS,
        founder_role_id, role_ids[TEAM_ROLES["dev"]["name"]], bot_role_id, args.apply)
    sales_cat, sales_channels = build_section(
        guild_id, channels_by_name, SALES_CATEGORY_NAME, SALES_CATEGORY_KEY, SALES_CHANNELS,
        founder_role_id, role_ids[TEAM_ROLES["sales"]["name"]], bot_role_id, args.apply)

    merged_ids = merge_ids(ids, {
        "guild": guild_id,
        "roles": role_ids,
        "categories": {DEV_CATEGORY_KEY: dev_cat, SALES_CATEGORY_KEY: sales_cat},
        "channels": {**dev_channels, **sales_channels},
    })
    save_json("ids.json", merged_ids)
    print("\nTeam hub migration complete. ids.json updated.")


if __name__ == "__main__":
    main()
