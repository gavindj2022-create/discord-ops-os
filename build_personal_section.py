"""Non-destructive migration for the founder-only Limitless Discord section.

Dry run:
    python build_personal_section.py

Apply to Discord:
    python build_personal_section.py --apply
"""

import argparse
import time

from discord_lib import api, load_json, save_json
from discord_structure import (
    FOUNDER_CATEGORY_KEY,
    FOUNDER_CATEGORY_NAME,
    FOUNDER_CHANNELS,
    founder_only_overwrites,
    merge_ids,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Create or update founder-only Discord channels.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Make live Discord API changes. Omit for dry-run output.",
    )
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
    print(f"Category: {FOUNDER_CATEGORY_NAME}")
    for channel in FOUNDER_CHANNELS:
        hook = f" webhook={channel['webhook_key']}" if channel.get("webhook_key") else ""
        print(f"  #{channel['name']} [{channel['mode']}]{hook}")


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


def patch_channel(channel_id, payload, apply):
    if not apply:
        return
    api("PATCH", f"/channels/{channel_id}", json=payload)
    time.sleep(0.2)


def ensure_category(guild_id, channels_by_name, overwrites, apply):
    existing = channels_by_name.get(FOUNDER_CATEGORY_NAME)
    payload = {
        "name": FOUNDER_CATEGORY_NAME,
        "type": 4,
        "permission_overwrites": overwrites,
    }
    if existing:
        patch_channel(existing["id"], {"permission_overwrites": overwrites}, apply)
        print(f"  category exists {FOUNDER_CATEGORY_NAME}")
        return existing["id"]
    if not apply:
        print(f"  would create category {FOUNDER_CATEGORY_NAME}")
        return f"dry-run-{FOUNDER_CATEGORY_KEY}"
    created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
    print(f"  category {FOUNDER_CATEGORY_NAME}")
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
        patch_channel(
            existing["id"],
            {
                "parent_id": category_id,
                "topic": channel["topic"],
                "permission_overwrites": overwrites,
            },
            apply,
        )
        print(f"  channel exists #{channel['name']}")
        return existing["id"]
    if not apply:
        print(f"  would create #{channel['name']}")
        return f"dry-run-{channel['name']}"
    created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
    print(f"  channel #{channel['name']}")
    time.sleep(0.3)
    return created["id"]


def ensure_webhook(channel_id, webhook_key, webhooks, apply):
    if not webhook_key:
        return None
    if webhooks.get(webhook_key):
        print(f"  webhook exists {webhook_key}")
        return webhooks[webhook_key]
    if not apply:
        print(f"  would create webhook {webhook_key}")
        return f"dry-run-webhook-{webhook_key}"
    hook = api("POST", f"/channels/{channel_id}/webhooks", json={"name": "Limitless Founder OS"})
    url = f"https://discord.com/api/webhooks/{hook['id']}/{hook['token']}"
    print(f"  webhook {webhook_key}")
    time.sleep(0.3)
    return url


def main(argv=None):
    args = parse_args(argv)
    if not args.apply:
        dry_run()
        return

    cfg = load_json("config.json")
    ids = load_json("ids.json")
    webhooks = load_json("webhooks.json")

    guild_id = resolve_guild_id(cfg, ids)
    me = api("GET", "/users/@me")
    guild = api("GET", f"/guilds/{guild_id}")
    roles_by_name = by_name(api("GET", f"/guilds/{guild_id}/roles"))
    channels = api("GET", f"/guilds/{guild_id}/channels")
    channels_by_name = by_name(channels)

    print(f"Building founder OS in: {guild['name']} ({guild_id}) as {me['username']}")

    founder_role_id = ensure_role(
        guild_id,
        roles_by_name,
        "Founder",
        {"name": "Founder", "color": 0xD4AF37, "hoist": True, "mentionable": True},
        args.apply,
    )
    bot_role_id = ensure_role(
        guild_id,
        roles_by_name,
        "Bot",
        {"name": "Bot", "color": 0x5C5F66, "hoist": False},
        args.apply,
    )

    api("PUT", f"/guilds/{guild_id}/members/{guild['owner_id']}/roles/{founder_role_id}")
    api("PUT", f"/guilds/{guild_id}/members/{me['id']}/roles/{bot_role_id}")

    overwrites = founder_only_overwrites(guild_id, founder_role_id, bot_role_id)
    category_id = ensure_category(guild_id, channels_by_name, overwrites, args.apply)

    channel_ids = {}
    for channel in FOUNDER_CHANNELS:
        channel_id = ensure_text_channel(
            guild_id,
            category_id,
            channels_by_name,
            channel,
            overwrites,
            args.apply,
        )
        channel_ids[channel["name"]] = channel_id
        hook_url = ensure_webhook(channel_id, channel.get("webhook_key"), webhooks, args.apply)
        if hook_url and channel.get("webhook_key"):
            webhooks[channel["webhook_key"]] = hook_url

    merged_ids = merge_ids(
        ids,
        {
            "guild": guild_id,
            "roles": {"Founder": founder_role_id, "Bot": bot_role_id},
            "categories": {FOUNDER_CATEGORY_KEY: category_id},
            "channels": channel_ids,
        },
    )
    save_json("ids.json", merged_ids)
    save_json("webhooks.json", webhooks)
    print("\nFounder OS migration complete. ids.json and webhooks.json updated.")


if __name__ == "__main__":
    main()
