"""Posts the weekly sales scorecard into #sales.

Scheduled: Mondays 08:30 via Task Scheduler ("Limitless Sales Weekly Scorecard"),
launched hidden through run_hidden.vbs -> task_sales_scorecard.bat.
Run manually any time: python sales_scorecard_post.py
"""

import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent))  # vault root -> AGENTS package

from discord_lib import api, load_json, syslog  # noqa: E402
from AGENTS.steve_agent.sales import rep_tracker  # noqa: E402


def main():
    channel_id = (load_json("ids.json").get("channels") or {}).get("sales")
    if not channel_id:
        raise SystemExit("#sales channel id missing from ids.json — run build_team_section.py --apply")
    text = rep_tracker.render_scorecard()
    header = f"☀️ **Monday scorecard** — week of {time.strftime('%b %d')}\n"
    api("POST", f"/channels/{channel_id}/messages", json={"content": (header + text)[:1990]})
    print("Scorecard posted to #sales.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        syslog(f"sales_scorecard_post failed: {exc}", "error")
        raise
