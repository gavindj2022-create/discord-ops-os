"""Non-destructive migration for the founder-only Media Studio section.

Adds the "- media studio -" category and its channels (media-brief, video-queue,
content-pipeline, published, media-ideas) without touching any existing channels.
Webhooks and IDs are appended to webhooks.json / ids.json.

Dry run:
    python build_media_section.py

Apply to Discord:
    python build_media_section.py --apply
"""

import argparse
import time

from discord_lib import api, load_json, save_json
from discord_structure import (
    MEDIA_CATEGORY_KEY,
    MEDIA_CATEGORY_NAME,
    MEDIA_CHANNELS,
    founder_only_overwrites,
    merge_ids,
)
# Reuse the proven, side-effect-free helpers from the founder-OS migration so the
# two scripts stay behaviourally identical.
from build_personal_section import (
    by_name,
    ensure_role,
    ensure_text_channel,
    ensure_webhook,
    resolve_guild_id,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Create or update the Media Studio Discord channels.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Make live Discord API changes. Omit for dry-run output.",
    )
    return parser.parse_args(argv)


def dry_run():
    print("Dry run only. Use --apply to change Discord.")
    print(f"Category: {MEDIA_CATEGORY_NAME}")
    for channel in MEDIA_CHANNELS:
        hook = f" webhook={channel['webhook_key']}" if channel.get("webhook_key") else ""
        print(f"  #{channel['name']} [{channel['mode']}]{hook}")


def patch_channel(channel_id, payload, apply):
    if not apply:
        return
    api("PATCH", f"/channels/{channel_id}", json=payload)
    time.sleep(0.2)


def ensure_category(guild_id, channels_by_name, overwrites, apply):
    existing = channels_by_name.get(MEDIA_CATEGORY_NAME)
    payload = {
        "name": MEDIA_CATEGORY_NAME,
        "type": 4,
        "permission_overwrites": overwrites,
    }
    if existing:
        patch_channel(existing["id"], {"permission_overwrites": overwrites}, apply)
        print(f"  category exists {MEDIA_CATEGORY_NAME}")
        return existing["id"]
    if not apply:
        print(f"  would create category {MEDIA_CATEGORY_NAME}")
        return f"dry-run-{MEDIA_CATEGORY_KEY}"
    created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
    print(f"  category {MEDIA_CATEGORY_NAME}")
    time.sleep(0.3)
    return created["id"]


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

    print(f"Building media studio in: {guild['name']} ({guild_id}) as {me['username']}")

    # Founder/Bot roles already exist from the founder-OS build; ensure_role is a
    # no-op lookup when present, so this stays safe and idempotent.
    founder_role_id = ensure_role(
        guild_id, roles_by_name, "Founder",
        {"name": "Founder", "color": 0xD4AF37, "hoist": True, "mentionable": True},
        args.apply,
    )
    bot_role_id = ensure_role(
        guild_id, roles_by_name, "Bot",
        {"name": "Bot", "color": 0x5C5F66, "hoist": False},
        args.apply,
    )

    overwrites = founder_only_overwrites(guild_id, founder_role_id, bot_role_id)
    category_id = ensure_category(guild_id, channels_by_name, overwrites, args.apply)

    channel_ids = {}
    for channel in MEDIA_CHANNELS:
        channel_id = ensure_text_channel(
            guild_id, category_id, channels_by_name, channel, overwrites, args.apply,
        )
        channel_ids[channel["name"]] = channel_id
        hook_url = ensure_webhook(channel_id, channel.get("webhook_key"), webhooks, args.apply)
        if hook_url and channel.get("webhook_key"):
            webhooks[channel["webhook_key"]] = hook_url

    merged_ids = merge_ids(
        ids,
        {
            "guild": guild_id,
            "categories": {MEDIA_CATEGORY_KEY: category_id},
            "channels": channel_ids,
        },
    )
    save_json("ids.json", merged_ids)
    save_json("webhooks.json", webhooks)
    print("\nMedia Studio migration complete. ids.json and webhooks.json updated.")


if __name__ == "__main__":
    main()
