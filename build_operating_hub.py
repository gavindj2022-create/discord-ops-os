"""Non-destructive migration for the Limitless Discord Operating Hub.

Dry run:
    python build_operating_hub.py

Apply to Discord:
    python build_operating_hub.py --apply
"""

import argparse
import time

from discord_lib import GOLD, api, load_json, save_json
from discord_structure import (
    OPERATING_HUB_CATEGORIES,
    OPERATING_HUB_CHANNELS,
    founder_only_overwrites,
    merge_ids,
    operating_hub_category_specs_by_key,
)


GUIDE_FOOTER = "Limitless OS · Channel Guide"
PRIVATE_CHAT_CHANNEL_KEYS = ("alfred", "founder-command", "alpha-chat", "olivia")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Clean up the Limitless Discord Operating Hub.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Make live Discord API changes. Omit for dry-run output.",
    )
    parser.add_argument(
        "--no-seed",
        action="store_true",
        help="Skip pinned channel guide cards.",
    )
    return parser.parse_args(argv)


def by_name(items, item_type=None):
    found = {}
    for item in items:
        if item_type is None or item.get("type") == item_type:
            found[item["name"]] = item
    return found


def by_id(items):
    return {str(item["id"]): item for item in items if item.get("id")}


def resolve_guild_id(cfg, ids):
    if cfg.get("guild_id"):
        return str(cfg["guild_id"])
    if ids.get("guild"):
        return str(ids["guild"])
    guilds = api("GET", "/users/@me/guilds")
    if not guilds:
        raise SystemExit("Bot is not in any server yet - invite it first.")
    return str(guilds[0]["id"])


def find_category(category, ids, live_categories):
    category_ids = ids.get("categories", {})
    live_by_id = by_id(live_categories)
    live_by_name = by_name(live_categories, item_type=4)
    category_id = category_ids.get(category["key"])
    if category_id and str(category_id) in live_by_id:
        return live_by_id[str(category_id)]
    if live_by_name.get(category["name"]):
        return live_by_name[category["name"]]
    for alias in category.get("aliases", []):
        if live_by_name.get(alias):
            return live_by_name[alias]
    return None


def find_channel(channel, ids, live_channels):
    channel_ids = ids.get("channels", {})
    live_by_id = by_id(live_channels)
    live_by_name = by_name(live_channels, item_type=0)
    channel_id = channel_ids.get(channel["key"])
    if channel_id and str(channel_id) in live_by_id:
        return live_by_id[str(channel_id)]
    return live_by_name.get(channel["display_name"]) or live_by_name.get(channel["key"])


def build_plan(ids, live_channels, live_categories):
    actions = []
    for position, category in enumerate(OPERATING_HUB_CATEGORIES):
        existing = find_category(category, ids, live_categories)
        action = "patch_category" if existing else "create_category"
        actions.append(
            {
                "action": action,
                "key": category["key"],
                "category": category,
                "existing_id": existing.get("id") if existing else None,
                "position": position,
            }
        )

    for position, channel in enumerate(OPERATING_HUB_CHANNELS):
        existing = find_channel(channel, ids, live_channels)
        if existing:
            actions.append(
                {
                    "action": "patch_channel",
                    "key": channel["key"],
                    "channel": channel,
                    "existing_id": existing["id"],
                    "position": position,
                }
            )
        elif channel.get("create_if_missing"):
            actions.append(
                {
                    "action": "create_channel",
                    "key": channel["key"],
                    "channel": channel,
                    "existing_id": None,
                    "position": position,
                }
            )
        else:
            actions.append(
                {
                    "action": "skip_missing",
                    "key": channel["key"],
                    "channel": channel,
                    "existing_id": None,
                    "position": position,
                }
            )
    return actions


def has_existing_guide(messages):
    for message in messages or []:
        for embed in message.get("embeds", []) or []:
            footer = embed.get("footer") or {}
            if footer.get("text") == GUIDE_FOOTER:
                return True
    return False


def guide_embed(channel):
    guide = channel["guide"]
    return {
        "title": guide["title"],
        "description": guide["body"],
        "color": GOLD,
        "fields": [
            {
                "name": "How to use it",
                "value": channel["topic"],
                "inline": False,
            },
            {
                "name": "Status",
                "value": {
                    "public": "🟢 visible start lane",
                    "founder": "🔒 founder-only OS lane",
                    "archive": "🗄 archived; kept for history, not daily use",
                }.get(channel["visibility"], "🟡 configured"),
                "inline": False,
            },
        ],
        "footer": {"text": GUIDE_FOOTER},
    }


def category_payload(category, overwrites_by_visibility):
    payload = {
        "name": category["name"],
        "type": 4,
    }
    overwrites = overwrites_by_visibility.get(category["visibility"])
    if overwrites is not None:
        payload["permission_overwrites"] = overwrites
    return payload


def channel_payload(channel, category_id, overwrites_by_visibility):
    payload = {
        "name": channel["display_name"],
        "type": 0,
        "parent_id": category_id,
        "topic": channel["topic"],
    }
    overwrites = overwrites_by_visibility.get(channel["visibility"])
    if overwrites is not None:
        payload["permission_overwrites"] = overwrites
    return payload


def ensure_role(guild_id, existing_roles, role_name, spec, apply):
    existing = existing_roles.get(role_name)
    if existing:
        return existing["id"]
    if not apply:
        return f"dry-run-{role_name.lower()}"
    role = api("POST", f"/guilds/{guild_id}/roles", json=spec)
    print(f"  role @{role_name}")
    time.sleep(0.2)
    return role["id"]


def print_dry_run(actions):
    print("Dry run only. Use --apply to change Discord.")
    for action in actions:
        if action["action"].endswith("category"):
            category = action["category"]
            target = category["name"]
        else:
            channel = action["channel"]
            target = "#" + channel["display_name"]
        suffix = f" existing={action['existing_id']}" if action.get("existing_id") else ""
        print(f"  {action['action']}: {action['key']} -> {target}{suffix}")


def seed_channel_guide(channel_id, channel, apply):
    messages = api("GET", f"/channels/{channel_id}/messages?limit=50")
    if has_existing_guide(messages):
        print(f"  guide exists #{channel['display_name']}")
        return None
    if not apply:
        print(f"  would seed guide #{channel['display_name']}")
        return None
    msg = api("POST", f"/channels/{channel_id}/messages", json={"embeds": [guide_embed(channel)]})
    api("PUT", f"/channels/{channel_id}/pins/{msg['id']}")
    print(f"  guide pinned #{channel['display_name']}")
    time.sleep(0.2)
    return msg["id"]


def apply_actions(guild_id, actions, roles_by_name, skip_seed=False):
    me = api("GET", "/users/@me")
    guild = api("GET", f"/guilds/{guild_id}")
    founder_role_id = ensure_role(
        guild_id,
        roles_by_name,
        "Founder",
        {"name": "Founder", "color": 0xD4AF37, "hoist": True, "mentionable": True},
        True,
    )
    bot_role_id = ensure_role(
        guild_id,
        roles_by_name,
        "Bot",
        {"name": "Bot", "color": 0x5C5F66, "hoist": False},
        True,
    )

    api("PUT", f"/guilds/{guild_id}/members/{guild['owner_id']}/roles/{founder_role_id}")
    api("PUT", f"/guilds/{guild_id}/members/{me['id']}/roles/{bot_role_id}")

    founder_overwrites = founder_only_overwrites(guild_id, founder_role_id, bot_role_id)
    overwrites_by_visibility = {
        "founder": founder_overwrites,
        "archive": founder_overwrites,
    }
    category_specs = operating_hub_category_specs_by_key()
    category_ids = {}
    channel_ids = {}

    for action in actions:
        if action["action"] not in {"patch_category", "create_category"}:
            continue
        category = action["category"]
        payload = category_payload(category, overwrites_by_visibility)
        payload["position"] = action["position"]
        if action["action"] == "patch_category":
            category_id = action["existing_id"]
            api("PATCH", f"/channels/{category_id}", json=payload)
            print(f"  category patched {category['name']}")
        else:
            created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
            category_id = created["id"]
            print(f"  category created {category['name']}")
        category_ids[category["key"]] = category_id
        time.sleep(0.25)

    for action in actions:
        if action["action"] not in {"patch_channel", "create_channel"}:
            if action["action"] == "skip_missing":
                print(f"  missing skipped #{action['channel']['display_name']}")
            continue
        channel = action["channel"]
        category_id = category_ids.get(channel["category_key"])
        if not category_id:
            category_id = category_specs[channel["category_key"]].get("id")
        payload = channel_payload(channel, category_id, overwrites_by_visibility)
        payload["position"] = action["position"]
        if action["action"] == "patch_channel":
            channel_id = action["existing_id"]
            api("PATCH", f"/channels/{channel_id}", json=payload)
            print(f"  channel patched #{channel['display_name']}")
        else:
            created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
            channel_id = created["id"]
            print(f"  channel created #{channel['display_name']}")
        channel_ids[channel["key"]] = channel_id
        time.sleep(0.25)
        if not skip_seed:
            seed_channel_guide(channel_id, channel, True)

    return {
        "guild": guild_id,
        "roles": {"Founder": founder_role_id, "Bot": bot_role_id},
        "categories": category_ids,
        "channels": channel_ids,
    }


def main(argv=None):
    args = parse_args(argv)
    cfg = load_json("config.json")
    ids = load_json("ids.json")
    guild_id = resolve_guild_id(cfg, ids)

    live = api("GET", f"/guilds/{guild_id}/channels")
    live_categories = [item for item in live if item.get("type") == 4]
    live_channels = [item for item in live if item.get("type") == 0]
    actions = build_plan(ids, live_channels, live_categories)

    if not args.apply:
        print_dry_run(actions)
        if not args.no_seed:
            for action in actions:
                if action["action"] == "patch_channel":
                    seed_channel_guide(action["existing_id"], action["channel"], False)
        return

    roles_by_name = by_name(api("GET", f"/guilds/{guild_id}/roles"))
    updates = apply_actions(guild_id, actions, roles_by_name, skip_seed=args.no_seed)
    save_json("ids.json", merge_ids(ids, updates))
    print("\nOperating Hub migration complete. ids.json updated.")


if __name__ == "__main__":
    main()
