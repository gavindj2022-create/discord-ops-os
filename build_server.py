"""One-shot builder for the Limitless Discord hub.

This is destructive and only for an empty/new server. It wipes all channels and
rebuilds roles, categories, permissions, webhooks, and the welcome guide.

Usage:  python build_server.py --wipe-server
Needs:  config.json with {"bot_token": "..."} and the bot invited with
        Administrator permission.
"""

import argparse
import time

from discord_lib import api, embed, save_json, load_json, GOLD
from discord_structure import guard_wipe

# Permission bits
VIEW = 1 << 10
SEND = 1 << 11
CREATE_PUB_THREADS = 1 << 35
CREATE_PRIV_THREADS = 1 << 36
SEND_IN_THREADS = 1 << 38
ADMIN = 1 << 3

READ_ONLY_DENY = str(SEND | CREATE_PUB_THREADS | CREATE_PRIV_THREADS | SEND_IN_THREADS)

ROLES = [
    {"name": "Founder", "color": 0xD4AF37, "hoist": True, "mentionable": True,
     "permissions": str(ADMIN)},
    {"name": "Team", "color": 0xE8E6E3, "hoist": True, "mentionable": True},
    {"name": "Bot", "color": 0x5C5F66, "hoist": False},
    {"name": "Client", "color": 0x8A8D93, "hoist": False},
]

# name, topic, read_only, webhook_key
STRUCTURE = [
    ("─ start ─", [
        ("welcome", "Start here — what this server is and how it works.", True, None),
        ("announcements", "Founder announcements only.", "founder_only", None),
    ]),
    ("─ command center ─", [
        ("daily-brief", "Automated morning brief — schedule, priorities, reminders.", True, "daily_brief"),
        ("dashboard", "Live project status board. Always current.", True, "dashboard"),
        ("alfred", "Talk to Alfred. Ask about projects, leads, the vault — anything.", False, None),
    ]),
    ("─ pipeline ─", [
        ("leads", "New leads and form inquiries land here automatically.", True, "leads"),
        ("outbound", "Cold email campaign activity and replies.", True, "outbound"),
        ("clients", "One thread per client.", False, None),
    ]),
    ("─ projects ─", [
        ("project-feed", "Automated project status changes.", True, "project_feed"),
        ("forms", "Limitless Forms — backend dev and status.", False, None),
        ("websites", "Client website builds.", False, None),
        ("ideas", "Parking lot. Drop anything here.", False, None),
    ]),
    ("─ team ─", [
        ("general", "Team chat.", False, None),
        ("wins", "Closed deals, launches, milestones.", False, None),
        ("resources", "SOPs, links, tools. Read-only reference.", True, None),
    ]),
    ("─ system ─", [
        ("logs", "Automation and system events.", True, "logs"),
    ]),
]

CLIENT_THREADS = ["studio-b", "j-e-ward", "str"]

WELCOME_EMBEDS = [
    {
        "title": "LIMITLESS",
        "description": (
            "**The operations hub.** Everything the business is doing — projects, "
            "leads, priorities — flows through here automatically.\n​"
        ),
        "color": GOLD,
        "fields": [
            {"name": "─ command center", "value":
                "<#{daily-brief}> — the day's schedule and priorities, posted every morning\n"
                "<#{dashboard}> — live status board of every active project\n"
                "<#{alfred}> — talk to Alfred, the AI behind this server", "inline": False},
            {"name": "─ pipeline", "value":
                "<#{leads}> — new leads land here the moment they come in\n"
                "<#{outbound}> — cold email activity\n"
                "<#{clients}> — one thread per client", "inline": False},
            {"name": "─ projects", "value":
                "<#{project-feed}> — automated status changes\n"
                "<#{forms}> · <#{websites}> · <#{ideas}>", "inline": False},
            {"name": "─ team", "value":
                "<#{general}> — chat · <#{wins}> — milestones · <#{resources}> — SOPs and links",
             "inline": False},
        ],
        "footer": {"text": "Limitless · built and run by Alfred"},
    }
]

RESOURCES_LINKS = (
    "**Client sites**\n"
    "· Studio B — https://studio-b-hair-design.pages.dev\n"
    "· Example Client — https://example-client.com\n"
    "· Short Term Retreats — https://shorttermretreats.com\n\n"
    "**Internal**\n"
    "· n8n — https://example.app.n8n.cloud\n"
    "· GenTIC OS — http://localhost:7777 (Gav's PC)\n"
    "· Olivia HUD — http://127.0.0.1:5555 (Gav's PC)"
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Destructively rebuild the Limitless server.")
    parser.add_argument(
        "--wipe-server",
        action="store_true",
        help="Required. Deletes every existing channel before rebuilding.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    guard_wipe(args.wipe_server)

    me = api("GET", "/users/@me")
    guilds = api("GET", "/users/@me/guilds")
    if not guilds:
        raise SystemExit("Bot is not in any server yet — invite it first.")
    cfg = load_json("config.json")
    gid = cfg.get("guild_id") or guilds[0]["id"]
    guild = api("GET", f"/guilds/{gid}")
    print(f"Building in: {guild['name']} ({gid}) as {me['username']}")

    # ── wipe existing channels ──
    for ch in api("GET", f"/guilds/{gid}/channels"):
        print(f"  wipe #{ch['name']}")
        api("DELETE", f"/channels/{ch['id']}")

    # ── roles ──
    existing = {r["name"]: r for r in api("GET", f"/guilds/{gid}/roles")}
    role_ids = {}
    for spec in ROLES:
        if spec["name"] in existing:
            role_ids[spec["name"]] = existing[spec["name"]]["id"]
            continue
        r = api("POST", f"/guilds/{gid}/roles", json=spec)
        role_ids[spec["name"]] = r["id"]
        print(f"  role @{spec['name']}")

    # founder = server owner, bot tags itself
    api("PUT", f"/guilds/{gid}/members/{guild['owner_id']}/roles/{role_ids['Founder']}")
    api("PUT", f"/guilds/{gid}/members/{me['id']}/roles/{role_ids['Bot']}")

    # ── categories + channels ──
    everyone = gid  # @everyone role id == guild id
    channel_ids, webhooks = {}, {}
    for cat_name, channels in STRUCTURE:
        cat = api("POST", f"/guilds/{gid}/channels", json={"name": cat_name, "type": 4})
        for name, topic, mode, hook_key in channels:
            overwrites = []
            if mode is True:  # read-only
                overwrites = [{"id": everyone, "type": 0, "deny": READ_ONLY_DENY}]
            elif mode == "founder_only":
                overwrites = [
                    {"id": everyone, "type": 0, "deny": str(SEND)},
                    {"id": role_ids["Founder"], "type": 0, "allow": str(SEND)},
                ]
            ch = api("POST", f"/guilds/{gid}/channels", json={
                "name": name, "type": 0, "parent_id": cat["id"],
                "topic": topic, "permission_overwrites": overwrites,
            })
            channel_ids[name] = ch["id"]
            print(f"  #{name}")
            if hook_key:
                wh = api("POST", f"/channels/{ch['id']}/webhooks", json={"name": "Limitless"})
                webhooks[hook_key] = f"https://discord.com/api/webhooks/{wh['id']}/{wh['token']}"
            time.sleep(0.3)  # be gentle with rate limits

    # ── client threads ──
    for t in CLIENT_THREADS:
        api("POST", f"/channels/{channel_ids['clients']}/threads",
            json={"name": t, "type": 11, "auto_archive_duration": 10080})
        print(f"  thread {t}")

    # ── welcome guide (pinned) ──
    import json as _json
    text = _json.dumps(WELCOME_EMBEDS)
    for name, cid in channel_ids.items():
        text = text.replace("{" + name + "}", cid)
    msg = api("POST", f"/channels/{channel_ids['welcome']}/messages",
              json={"embeds": _json.loads(text)})
    api("PUT", f"/channels/{channel_ids['welcome']}/pins/{msg['id']}")

    # ── seed resources + first announcement ──
    rmsg = api("POST", f"/channels/{channel_ids['resources']}/messages",
               json={"embeds": [embed("Resources", RESOURCES_LINKS)]})
    api("PUT", f"/channels/{channel_ids['resources']}/pins/{rmsg['id']}")
    api("POST", f"/channels/{channel_ids['announcements']}/messages",
        json={"embeds": [embed("The hub is live",
              "Limitless HQ is up. Feeds will start flowing automatically — "
              "daily brief at 8am, live dashboard, lead alerts.")]})

    save_json("webhooks.json", webhooks)
    save_json("ids.json", {"guild": gid, "channels": channel_ids, "roles": role_ids})
    print("\nDone. Webhooks + IDs saved.")


if __name__ == "__main__":
    main()
