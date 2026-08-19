"""One-off: create (or reuse) an #alerts channel + webhook for Alfred build alerts.

Registers the webhook under webhooks.json["alerts"] so loop_notify.py can post:
    python loop_notify.py "Alfred done building" alerts info
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discord_lib import api, load_json, save_json  # noqa: E402


def main():
    ids = load_json("ids.json")
    guild = ids.get("guild")
    if not guild:
        raise SystemExit("ids.json missing guild")

    channels = api("GET", f"/guilds/{guild}/channels")
    alerts = next(
        (c for c in channels if c.get("name") == "alerts" and c.get("type") == 0), None
    )
    if alerts:
        print(f"reusing existing #alerts ({alerts['id']})")
    else:
        alerts = api(
            "POST",
            f"/guilds/{guild}/channels",
            json={
                "name": "alerts",
                "type": 0,
                "topic": "Alfred build alerts — pings when a build is done or a limit is hit.",
            },
        )
        print(f"created #alerts ({alerts['id']})")
    cid = alerts["id"]

    existing = api("GET", f"/channels/{cid}/webhooks")
    wh = next((h for h in existing if h.get("name") == "Alfred Alerts"), None)
    if wh and wh.get("token"):
        print("reusing existing 'Alfred Alerts' webhook")
    else:
        wh = api("POST", f"/channels/{cid}/webhooks", json={"name": "Alfred Alerts"})
        print("created 'Alfred Alerts' webhook")

    url = f"https://discord.com/api/webhooks/{wh['id']}/{wh['token']}"
    hooks = load_json("webhooks.json")
    hooks["alerts"] = url
    save_json("webhooks.json", hooks)
    print("registered webhooks.json['alerts']")
    print("CHANNEL_ID=" + cid)


if __name__ == "__main__":
    main()
