"""Non-destructive migration for the 💰 finance section of the Limitless Discord OS.

Dry run:
    python build_finance_section.py

Apply to Discord:
    python build_finance_section.py --apply

Creates the 💰 finance category + #books-inbox, #statements, #month-close,
#net-worth (founder-only), plus a webhook per feed channel, and writes the new
ids/webhooks into ids.json / webhooks.json. Safe to re-run.
"""

import argparse
import time

from discord_lib import api, load_json, save_json
from discord_structure import (
    FINANCE_CATEGORY_KEY,
    FINANCE_CATEGORY_NAME,
    FINANCE_CHANNELS,
    founder_only_overwrites,
    merge_ids,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Create or update the 💰 finance Discord section.")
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
    print(f"Category: {FINANCE_CATEGORY_NAME}")
    for channel in FINANCE_CHANNELS:
        hook = f" webhook={channel['webhook_key']}" if channel.get("webhook_key") else ""
        print(f"  #{channel['name']} [{channel['mode']}]{hook}")


def patch_channel(channel_id, payload, apply):
    if not apply:
        return
    api("PATCH", f"/channels/{channel_id}", json=payload)
    time.sleep(0.2)


def ensure_category(guild_id, channels_by_name, overwrites, apply):
    existing = channels_by_name.get(FINANCE_CATEGORY_NAME)
    payload = {"name": FINANCE_CATEGORY_NAME, "type": 4, "permission_overwrites": overwrites}
    if existing:
        patch_channel(existing["id"], {"permission_overwrites": overwrites}, apply)
        print(f"  category exists {FINANCE_CATEGORY_NAME}")
        return existing["id"]
    if not apply:
        print(f"  would create category {FINANCE_CATEGORY_NAME}")
        return f"dry-run-{FINANCE_CATEGORY_KEY}"
    created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
    print(f"  category {FINANCE_CATEGORY_NAME}")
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


def ensure_webhook(channel_id, webhook_key, webhooks, apply):
    if not webhook_key:
        return None
    if webhooks.get(webhook_key):
        print(f"  webhook exists {webhook_key}")
        return webhooks[webhook_key]
    if not apply:
        print(f"  would create webhook {webhook_key}")
        return f"dry-run-webhook-{webhook_key}"
    hook = api("POST", f"/channels/{channel_id}/webhooks", json={"name": "Limitless Finance OS"})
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

    print(f"Building 💰 finance in: {guild['name']} ({guild_id}) as {me['username']}")

    founder_role_id = (ids.get("roles", {}) or {}).get("Founder") or \
        (roles_by_name.get("Founder", {}) or {}).get("id")
    bot_role_id = (ids.get("roles", {}) or {}).get("Bot") or \
        (roles_by_name.get("Bot", {}) or {}).get("id")
    if not founder_role_id:
        raise SystemExit("Founder role not found — run build_personal_section.py --apply first.")

    overwrites = founder_only_overwrites(guild_id, founder_role_id, bot_role_id)
    category_id = ensure_category(guild_id, channels_by_name, overwrites, args.apply)

    channel_ids = {}
    for channel in FINANCE_CHANNELS:
        channel_id = ensure_text_channel(
            guild_id, category_id, channels_by_name, channel, overwrites, args.apply)
        channel_ids[channel["name"]] = channel_id
        hook_url = ensure_webhook(channel_id, channel.get("webhook_key"), webhooks, args.apply)
        if hook_url and channel.get("webhook_key"):
            webhooks[channel["webhook_key"]] = hook_url

    merged_ids = merge_ids(ids, {
        "guild": guild_id,
        "categories": {FINANCE_CATEGORY_KEY: category_id},
        "channels": channel_ids,
    })
    save_json("ids.json", merged_ids)
    save_json("webhooks.json", webhooks)
    print("\n💰 finance migration complete. ids.json and webhooks.json updated.")


if __name__ == "__main__":
    main()
