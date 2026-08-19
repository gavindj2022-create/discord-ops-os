"""Post + pin the Dev and Sales handbooks into the team onboarding channels.

Usage:
    python post_team_onboarding.py          # dry run: shows what would post where
    python post_team_onboarding.py --apply  # post and pin

Attaches the self-contained handbook HTML files directly to Discord (they open
in any browser), plus a pinned welcome message with the first-week checklist.
Safe to re-run: skips a channel if a pinned Alfred message with the same title
already exists.
"""

import argparse
import json
from pathlib import Path

from discord_lib import api, load_json

VAULT = Path(__file__).resolve().parents[1].parent  # .../Gavs Brain/Gavs Brain
HANDBOOKS = VAULT / "Knowledge" / "Handbooks"

GOLD = 0xE8B44A
CYAN = 0x4DD8E6

POSTS = [
    {
        "channel": "dev-onboarding",
        "pin": True,
        "title": "👋 Welcome to the Limitless Dev Team",
        "color": GOLD,
        "description": (
            "**Your first week, in order:**\n"
            "1. Work through **SETUP.md** (attached) — accounts, toolchain, vault access\n"
            "2. Open **index.html** (attached) — the interactive Dev Handbook hub\n"
            "3. Do modules 1→8, including every *Try it now* exercise\n"
            "4. Post your fire-drill alert from module 8 — that's your graduation\n\n"
            "Stuck at any point → ask in <#dev-help>. Daily check-ins → <#dev-standup>.\n"
            "Vault path: `Knowledge/Handbooks/Dev Handbook/`"
        ),
        "files": ["Dev Handbook/SETUP.md", "Dev Handbook/index.html"],
    },
    {
        "channel": "dev-handbook",
        "pin": True,
        "title": "📘 The Dev Handbook — all modules",
        "color": CYAN,
        "description": (
            "Self-contained HTML — download and open in any browser, or read in the "
            "vault at `Knowledge/Handbooks/Dev Handbook/`.\n\n"
            "**01** Big Picture · **02** Claude Code 101 · **03** Second Brain · "
            "**04** Meet the Agents · **05** Discord OS · **06** Skills & Mods · "
            "**07** Repos & Deploys · **08** Expert Ops\n\n"
            "`dev-handbook.md` is the searchable text mirror."
        ),
        "files": [
            "Dev Handbook/index.html",
            "Dev Handbook/01-big-picture.html",
            "Dev Handbook/02-claude-code.html",
            "Dev Handbook/03-second-brain.html",
            "Dev Handbook/04-agents.html",
            "Dev Handbook/05-discord-os.html",
            "Dev Handbook/06-skills-mods.html",
            "Dev Handbook/07-repos-deploys.html",
            "Dev Handbook/08-expert-ops.html",
            "Dev Handbook/dev-handbook.md",
        ],
    },
    {
        "channel": "sales-onboarding",
        "pin": True,
        "title": "👋 Welcome to the Limitless Sales Team",
        "color": GOLD,
        "description": (
            "**Your first week, in order:**\n"
            "1. Open **index.html** (attached) — the interactive Sales Handbook hub\n"
            "2. Modules 1–2: know every offer and its price cold (module 2 is the "
            "pricing source of truth)\n"
            "3. Modules 3–5: positioning, the sales motion, objections + the ROI calculator\n"
            "4. Modules 6–7: pilot→paid playbook, then build your first call sheet\n\n"
            "Pricing or objection questions → <#sales-help>. Log every deal in "
            "<#sales-pipeline>. Close something → brag in <#sales-wins>.\n"
            "Vault path: `Knowledge/Handbooks/Sales Handbook/`"
        ),
        "files": ["Sales Handbook/index.html"],
    },
    {
        "channel": "sales-handbook",
        "pin": True,
        "title": "📗 The Sales Handbook — all modules",
        "color": CYAN,
        "description": (
            "Self-contained HTML — download and open in any browser, or read in the "
            "vault at `Knowledge/Handbooks/Sales Handbook/`.\n\n"
            "**01** What We Sell · **02** Offers & Pricing (source of truth) · "
            "**03** Positioning · **04** The Sales Motion · **05** Objections & ROI · "
            "**06** Pilot→Paid · **07** Selling Like an Owner\n\n"
            "`OFFER-CATALOG.md` is the canonical pricing file; `sales-handbook.md` "
            "is the searchable text mirror."
        ),
        "files": [
            "Sales Handbook/index.html",
            "Sales Handbook/01-what-we-sell.html",
            "Sales Handbook/02-offer-catalog.html",
            "Sales Handbook/03-positioning.html",
            "Sales Handbook/04-sales-motion.html",
            "Sales Handbook/05-objections-roi.html",
            "Sales Handbook/06-pilot-to-paid.html",
            "Sales Handbook/07-expert.html",
            "Sales Handbook/OFFER-CATALOG.md",
            "Sales Handbook/sales-handbook.md",
        ],
    },
]


def already_posted(channel_id, title):
    pins = api("GET", f"/channels/{channel_id}/pins") or []
    for message in pins:
        for emb in message.get("embeds", []):
            if emb.get("title") == title:
                return True
    return False


def post(channel_id, spec):
    payload = {
        "embeds": [{
            "title": spec["title"],
            "description": spec["description"],
            "color": spec["color"],
        }]
    }
    files = {}
    handles = []
    try:
        for i, rel in enumerate(spec["files"]):
            path = HANDBOOKS / rel
            fh = open(path, "rb")
            handles.append(fh)
            files[f"files[{i}]"] = (path.name, fh)
        message = api(
            "POST",
            f"/channels/{channel_id}/messages",
            data={"payload_json": json.dumps(payload)},
            files=files,
        )
    finally:
        for fh in handles:
            fh.close()
    if spec.get("pin") and message:
        api("PUT", f"/channels/{channel_id}/pins/{message['id']}")
    return message


def main(argv=None):
    parser = argparse.ArgumentParser(description="Post + pin team handbooks to Discord.")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    ids = load_json("ids.json")
    channels = ids.get("channels", {})

    for spec in POSTS:
        channel_id = channels.get(spec["channel"])
        if not channel_id:
            print(f"SKIP #{spec['channel']}: not in ids.json")
            continue
        missing = [rel for rel in spec["files"] if not (HANDBOOKS / rel).exists()]
        if missing:
            print(f"SKIP #{spec['channel']}: missing files {missing}")
            continue
        if not args.apply:
            print(f"would post to #{spec['channel']}: {spec['title']} "
                  f"(+{len(spec['files'])} attachments, pin={spec['pin']})")
            continue
        if already_posted(channel_id, spec["title"]):
            print(f"exists  #{spec['channel']}: {spec['title']}")
            continue
        post(channel_id, spec)
        print(f"posted  #{spec['channel']}: {spec['title']}")

    if not args.apply:
        print("\nDry run only. Use --apply to post.")


if __name__ == "__main__":
    main()
