"""Migration for the founder-only Higgsfield Airbnb section (consolidated layout).

Keeps the "🎥 higgsfield airbnb" category but collapses it to a SINGLE channel
(🎥-airbnb-studio) that runs the whole operation. Re-running this also cleans up
the earlier 5-channel layout: it deletes the obsolete channels and prunes their
webhook keys. Safe + idempotent; only touches the Airbnb category.

Dry run:
    python build_airbnb_section.py

Apply to Discord:
    python build_airbnb_section.py --apply
"""

import argparse
import time

from discord_lib import api, load_json, save_json
from discord_structure import (
    AIRBNB_CATEGORY_KEY,
    AIRBNB_CATEGORY_NAME,
    AIRBNB_CHANNELS,
    AIRBNB_OBSOLETE_CHANNELS,
    AIRBNB_OBSOLETE_WEBHOOK_KEYS,
    founder_only_overwrites,
    merge_ids,
)
from build_personal_section import (
    by_name,
    ensure_role,
    ensure_text_channel,
    ensure_webhook,
    resolve_guild_id,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Create or update the consolidated Higgsfield Airbnb channel.")
    parser.add_argument("--apply", action="store_true",
                        help="Make live Discord API changes. Omit for dry-run output.")
    return parser.parse_args(argv)


def dry_run():
    print("Dry run only. Use --apply to change Discord.")
    print(f"Category: {AIRBNB_CATEGORY_NAME}")
    for channel in AIRBNB_CHANNELS:
        hook = f" webhook={channel['webhook_key']}" if channel.get("webhook_key") else ""
        print(f"  keep/create #{channel['name']}{hook}")
    for name in AIRBNB_OBSOLETE_CHANNELS:
        print(f"  delete (if present) #{name}")


def ensure_category(guild_id, channels_by_name, overwrites, apply):
    existing = channels_by_name.get(AIRBNB_CATEGORY_NAME)
    payload = {"name": AIRBNB_CATEGORY_NAME, "type": 4, "permission_overwrites": overwrites}
    if existing:
        if apply:
            api("PATCH", f"/channels/{existing['id']}", json={"permission_overwrites": overwrites})
            time.sleep(0.2)
        print(f"  category exists {AIRBNB_CATEGORY_NAME}")
        return existing["id"]
    if not apply:
        print(f"  would create category {AIRBNB_CATEGORY_NAME}")
        return f"dry-run-{AIRBNB_CATEGORY_KEY}"
    created = api("POST", f"/guilds/{guild_id}/channels", json=payload)
    print(f"  category {AIRBNB_CATEGORY_NAME}")
    time.sleep(0.3)
    return created["id"]


def delete_obsolete(channels_by_name, ids, webhooks, apply):
    """Delete the old 5-channel layout + prune their ids/webhook keys."""
    for name in AIRBNB_OBSOLETE_CHANNELS:
        existing = channels_by_name.get(name)
        if existing:
            if apply:
                api("DELETE", f"/channels/{existing['id']}")
                time.sleep(0.3)
            print(f"  deleted #{name}")
        ids.get("channels", {}).pop(name, None)
    for key in AIRBNB_OBSOLETE_WEBHOOK_KEYS:
        webhooks.pop(key, None)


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
    channels_by_name = by_name(api("GET", f"/guilds/{guild_id}/channels"))

    print(f"Consolidating Higgsfield Airbnb in: {guild['name']} ({guild_id}) as {me['username']}")

    founder_role_id = ensure_role(
        guild_id, roles_by_name, "Founder",
        {"name": "Founder", "color": 0xD4AF37, "hoist": True, "mentionable": True}, args.apply)
    bot_role_id = ensure_role(
        guild_id, roles_by_name, "Bot",
        {"name": "Bot", "color": 0x5C5F66, "hoist": False}, args.apply)

    overwrites = founder_only_overwrites(guild_id, founder_role_id, bot_role_id)
    category_id = ensure_category(guild_id, channels_by_name, overwrites, args.apply)

    # Remove the old 5-channel layout first.
    delete_obsolete(channels_by_name, ids, webhooks, args.apply)

    # Ensure the single consolidated channel + its one webhook.
    channel_ids = {}
    for channel in AIRBNB_CHANNELS:
        channel_id = ensure_text_channel(
            guild_id, category_id, channels_by_name, channel, overwrites, args.apply)
        channel_ids[channel["name"]] = channel_id
        hook_url = ensure_webhook(channel_id, channel.get("webhook_key"), webhooks, args.apply)
        if hook_url and channel.get("webhook_key"):
            webhooks[channel["webhook_key"]] = hook_url

    merged_ids = merge_ids(ids, {
        "guild": guild_id,
        "categories": {AIRBNB_CATEGORY_KEY: category_id},
        "channels": channel_ids,
    })
    save_json("ids.json", merged_ids)
    save_json("webhooks.json", webhooks)
    print("\nConsolidation complete — one channel, ids.json and webhooks.json updated.")


if __name__ == "__main__":
    main()
