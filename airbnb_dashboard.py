"""Operations dashboard for the Higgsfield Airbnb studio (single channel)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import airbnb_credits
import airbnb_houses
from discord_lib import embed, load_json, post_webhook

GOLD = 0xC9A46B


def dashboard_embed():
    bal = airbnb_credits.balance_value()
    bal_txt = f"**{round(bal, 1)} credits**" if bal is not None else "_run a render to snapshot_"
    houses = airbnb_houses.list_houses()
    house_lines = "\n".join(
        f"**{h['name']}** - {h['rating']} stars - {h['photo_count']} photos - _{h['tagline']}_"
        for h in houses
    ) or "-"

    flow = (
        "**1.** `/airbnb` -> pick one house\n"
        "**2.** Photo Scout verifies attribution and flags unverified sources\n"
        "**3.** Shot Director builds start_image -> end_image walkthrough legs\n"
        "**4.** Approve the 16:9 leg list and credit estimate; nothing spent before approval\n"
        "**5.** Higgsfield renders one house at a time with a live credit counter\n"
        "**6.** Finished 16:9 walkthrough is delivered; reels can be planned later if credits allow"
    )
    council = (
        "**Photo Scout** - curate photos and verify listing IDs\n"
        "**Walkthrough Director** - order the path from front to inside to outside\n"
        "**Credit Estimator** - cost before spend\n"
        "**Higgsfield Operator** - renders Kling 3.0 morph legs\n"
        "**Editor / QA** - assembles the 16:9 walkthrough, then optional reels"
    )

    return embed(
        title="Higgsfield Airbnb - Studio Control Room",
        description=("Turn the Short Term Retreats houses into cinematic walkthrough films. "
                     "The current build is 16:9 first, one house at a time, with reel planning "
                     "deferred until credits are confirmed."),
        fields=[
            {"name": "How it runs", "value": flow, "inline": False},
            {"name": "The agent council", "value": council, "inline": True},
            {"name": "Houses", "value": house_lines, "inline": True},
            {"name": "Credits", "value": (f"Balance: {bal_txt}\nModel: Kling 3.0 image-to-video "
                                           "with start and end images\nEstimate shown before every "
                                           "render; live counter during"), "inline": False},
            {"name": "Commands", "value": ("`/airbnb` - pick a house and plan\n"
                                           "`/airbnb-credits` - ledger and balance\n"
                                           "`/airbnb-dashboard` - repost this panel"), "inline": False},
        ],
        color=GOLD,
        footer="Limitless - Higgsfield Airbnb - control room",
        timestamp=True,
    )


def post_dashboard():
    url = (load_json("webhooks.json") or {}).get("airbnb")
    if not url:
        return None
    return post_webhook(url, embeds=[dashboard_embed()])


if __name__ == "__main__":
    import json
    print(json.dumps(dashboard_embed(), indent=2)[:2000])
