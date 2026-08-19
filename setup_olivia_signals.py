"""Create the private iPhone telemetry channel and webhook without rebuilding Discord.

Dry-run by default. ``--apply`` creates only ``#olivia-signals`` (when absent),
creates/reuses its webhook, and records IDs locally. It never prints the webhook
URL or token.
"""

import argparse

from discord_lib import api, load_json, save_json


VIEW_CHANNEL = 1 << 10
SEND_MESSAGES = 1 << 11
MANAGE_WEBHOOKS = 1 << 29
CHANNEL_NAME = "olivia-signals"
WEBHOOK_NAME = "Olivia iPhone Signals"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    ids = load_json("ids.json")
    guild_id = str(ids.get("guild") or "")
    if not guild_id:
        raise SystemExit("ids.json has no guild id")

    channels = api("GET", f"/guilds/{guild_id}/channels")
    channel = next((row for row in channels if row.get("name") == CHANNEL_NAME), None)
    if not args.apply:
        print("FOUND" if channel else "WOULD_CREATE", CHANNEL_NAME)
        return 0

    if not channel:
        roles = ids.get("roles", {})
        founder_id = str(roles.get("Founder") or "")
        bot_id = str(roles.get("Bot") or "")
        parent_id = str(ids.get("categories", {}).get("alfred_command") or "") or None
        overwrites = [{"id": guild_id, "type": 0, "deny": str(VIEW_CHANNEL)}]
        if founder_id:
            overwrites.append({
                "id": founder_id,
                "type": 0,
                "allow": str(VIEW_CHANNEL | SEND_MESSAGES),
            })
        if bot_id:
            overwrites.append({
                "id": bot_id,
                "type": 0,
                "allow": str(VIEW_CHANNEL | SEND_MESSAGES | MANAGE_WEBHOOKS),
            })
        channel = api("POST", f"/guilds/{guild_id}/channels", json={
            "name": CHANNEL_NAME,
            "type": 0,
            "parent_id": parent_id,
            "topic": "Private local-only iPhone telemetry for Olivia Brand OS.",
            "permission_overwrites": overwrites,
        })

    hooks = api("GET", f"/channels/{channel['id']}/webhooks")
    webhook = next((row for row in hooks if row.get("name") == WEBHOOK_NAME), None)
    if not webhook or not webhook.get("token"):
        webhook = api(
            "POST",
            f"/channels/{channel['id']}/webhooks",
            json={"name": WEBHOOK_NAME},
        )

    ids.setdefault("channels", {})[CHANNEL_NAME] = str(channel["id"])
    ids["phone_signal_webhook_id"] = str(webhook["id"])
    save_json("ids.json", ids)

    webhooks = load_json("webhooks.json")
    webhooks["olivia_signals"] = (
        f"https://discord.com/api/webhooks/{webhook['id']}/{webhook['token']}"
    )
    save_json("webhooks.json", webhooks)
    print("READY", CHANNEL_NAME, "(webhook token saved locally; not printed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
