"""Posts + pins the rep onboarding docs (Rep Handbook.html, Onboarding
Checklist.md) into #sales. Re-run any time QUILL regenerates them — it unpins
the previous copy first so #sales always has exactly one pinned doc message.

    python pin_sales_docs.py
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / ".deps"))
sys.path.insert(0, str(HERE))

import requests  # noqa: E402

from discord_lib import API, api, bot_headers, load_json  # noqa: E402

DOCS_DIR = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain\Projects\Limitless Outbound\Rep Onboarding")
DOCS = ["Rep Handbook.html", "Onboarding Checklist.md"]
MARKER = "📌 Rep starter pack"


def main():
    channel_id = (load_json("ids.json").get("channels") or {}).get("sales")
    if not channel_id:
        raise SystemExit("#sales id missing from ids.json — run build_team_section.py --apply")

    paths = [DOCS_DIR / name for name in DOCS]
    missing = [p.name for p in paths if not p.exists()]
    if missing:
        raise SystemExit(f"missing docs: {missing}")

    # unpin any previous starter-pack message so there's exactly one
    for msg in api("GET", f"/channels/{channel_id}/pins") or []:
        if MARKER in (msg.get("content") or ""):
            api("DELETE", f"/channels/{channel_id}/pins/{msg['id']}")
            print(f"unpinned old copy {msg['id']}")

    content = (f"{MARKER} — everything a new rep needs:\n"
               "• **Rep Handbook.html** — open in any browser (offers, pricing, scripts, objections)\n"
               "• **Onboarding Checklist.md** — your first-week checklist\n\n"
               "**Your call rhythm:**\n"
               "1️⃣ **Before dialing** — `/precall` (60-sec pack: checklist, opener, flow, objections) · `/leads` · `/playbook <niche>`\n"
               "2️⃣ **After each call** — `/logcall` (that's how you get on `/scorecard`)\n"
               "3️⃣ **Stuck on something a prospect said?** Just **@Alfred** it in any sales channel — no slash needed — or `/coach`\n"
               "4️⃣ **Booked one?** `/bookdemo` 🎉")
    files, handles = {}, []
    try:
        for i, p in enumerate(paths):
            fh = p.open("rb")
            handles.append(fh)
            files[f"files[{i}]"] = (p.name, fh)
        r = requests.post(
            f"{API}/channels/{channel_id}/messages", headers=bot_headers(),
            data={"payload_json": json.dumps({"content": content})}, files=files, timeout=120)
    finally:
        for fh in handles:
            fh.close()
    if r.status_code >= 400:
        raise SystemExit(f"post failed {r.status_code}: {r.text[:300]}")
    message = r.json()
    api("PUT", f"/channels/{channel_id}/pins/{message['id']}")
    print(f"posted + pinned message {message['id']} in #sales "
          f"({', '.join(a['filename'] for a in message.get('attachments', []))})")


if __name__ == "__main__":
    main()
