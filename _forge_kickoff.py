"""One-shot Forge kickoff (Gav asked to build A + plan the 3 while at the gym).

Runs each phase through the real pipeline (intake_pipeline + job_runner) and
posts real, tappable cards to #build-intake via REST. The persistent IntakeButton
DynamicItem is already registered on the live bot, so the buttons work when Gav
taps them. Sequential, so there is never a provider collision with the live bot.

  • Phone Record Agent (B) → PLAN (claude)   → Plan Card (Approve & Build / Re-plan / Cancel)
  • Git Repo Agent (C)     → PLAN (codex)     → Plan Card
  • Brain Engine (A)       → BUILD (claude)   → Done / Paused card

Temp file — safe to delete after it finishes.
"""

import sys
import traceback

import intake_pipeline as ip
import job_runner
from discord_lib import api, load_json, embed as E
from minimal_os_routes import resolve_channel_key

_IDS = load_json("ids.json")
CID = _IDS["channels"][resolve_channel_key("build-intake", _IDS)]

BLUE, GREEN, RED, AMBER, GOLD = 0x2F80ED, 0x27AE60, 0xE74C3C, 0xEF9F27, 0xD4AF37


def post(embed, components=None):
    body = {"embeds": [embed]}
    if components:
        body["components"] = components
    try:
        api("POST", f"/channels/{CID}/messages", json=body)
    except Exception as exc:  # noqa: BLE001
        print("post failed:", exc)


def btn(label, cid, style=2, emoji=None):
    c = {"type": 2, "style": style, "label": label, "custom_id": cid}
    if emoji:
        c["emoji"] = {"name": emoji}
    return c


def row(*btns):
    return [{"type": 1, "components": list(btns)}]


def find(sub):
    for o in ip.recent(50):
        if sub.lower() in (o.get("title") or "").lower():
            return o
    return None


def _guard_running(job_id):
    # Prevent the live bot's drain-on-finish from also claiming this queued job.
    try:
        job_runner.update(job_id, status="running", started=job_runner._now())
    except Exception:  # noqa: BLE001
        pass


def run_plan(order, builder_key):
    ip.set_builder(order["id"], builder_key)
    o = ip.get_order(order["id"])
    job = job_runner.enqueue(**ip.planning_job_kwargs(o))
    _guard_running(job["job_id"])
    final = job_runner.execute(job["job_id"])
    up = ip.write_plan(order["id"], final.get("log_path"), final.get("result_summary") or "")
    summary = (up.get("result_summary") or "").strip() or "Plan written to the vault."
    e = E(title=f"🛠️ Plan ready — {up['title']}",
          description=f"```\n{summary[-1400:]}\n```",
          fields=[{"name": "Builder", "value": f"`{up['assigned_provider']}`", "inline": True},
                  {"name": "Plan file", "value": f"`{up['plan_path']}`", "inline": False}],
          color=BLUE, footer="Limitless · The Forge · approve to build autonomously",
          timestamp=True)
    post(e, row(
        btn("Approve & Build", f"intk:approve:{up['id']}", 3, "✅"),
        btn("Re-plan", f"intk:replan:{up['id']}", 2, "♻️"),
        btn("Cancel", f"intk:cancel:{up['id']}", 2, "✖️")))
    print("PLAN posted for", up["title"])


def run_build(order):
    # Bounded first pass so it finishes cleanly inside a supervised foreground
    # window and writes progress.md; the rest resumes on tap.
    job_runner.TIMEOUTS["claude"] = 560
    ip.set_builder(order["id"], "claude")
    o = ip.get_order(order["id"])
    time_box = (
        "TIME-BOXED FIRST PASS (about 8 minutes). Write progress.md FIRST with the "
        "plan and a file checklist, then build file-by-file and SAVE EACH FILE "
        "immediately as you finish it (never batch to the end). Ship a working "
        "scaffold plus the core module this pass; leftover items go in progress.md "
        "for a resume. Do not spend the window planning - write code.")
    kw = ip.build_job_kwargs(o, extra_head=time_box)
    job = job_runner.enqueue(**kw)
    _guard_running(job["job_id"])
    final = job_runner.execute(job["job_id"])
    summ = final.get("result_summary") or ""
    up, outcome = ip.mark_build_result(
        order["id"], final.get("status"), summ, final.get("log_path") or "")
    # A time-cap (30-min ceiling) is not a real failure — treat like a pause so
    # Gav gets a Resume button that continues from progress.md.
    if outcome == "failed" and "timed out" in summ.lower():
        up = ip._update(order["id"], {"status": "paused_no_credits"})
        outcome = "paused"
    if outcome == "paused":
        e = E(title=f"⏸️ Paused — {up['title']}",
              description=("Build paused at a credit/time cap. Progress is saved "
                           "(progress.md). Tap **Resume** to continue where it left off."),
              fields=[{"name": "Dir", "value": f"`{ip.project_dir(up)}`", "inline": False}],
              color=AMBER, footer="Limitless · The Forge", timestamp=True)
        post(e, row(btn("Resume", f"intk:resume:{up['id']}", 3, "▶️"),
                    btn("Cancel", f"intk:cancel:{up['id']}", 2, "✖️")))
    else:
        ok = outcome == "done"
        e = E(title=(f"✅ Built — {up['title']}" if ok else f"❌ Build blocked — {up['title']}"),
              description=f"```\n{(summ or '(no output)')[-1400:]}\n```",
              fields=[{"name": "Dir", "value": f"`{ip.project_dir(up)}`", "inline": False},
                      {"name": "Log", "value": f"`{up.get('log_path')}`", "inline": False}],
              color=GREEN if ok else RED, footer="Limitless · The Forge", timestamp=True)
        post(e)
    print("BUILD posted for", up["title"], "->", outcome)


def notice(text):
    post(E(title="🔨 The Forge — working while you're out", description=text,
           color=GOLD, footer="Limitless · The Forge", timestamp=True))


def main():
    # CLI: <mode> <title-substring> [builder_key]
    #   plan  "Phone Record" claude
    #   build "Brain Engine"
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    sub = sys.argv[2] if len(sys.argv) > 2 else ""
    builder = sys.argv[3] if len(sys.argv) > 3 else "claude"
    order = find(sub)
    if not order:
        print("no order matching:", sub)
        return
    if mode == "plan":
        run_plan(order, builder)
    elif mode == "build":
        run_build(order)
    elif mode == "notice":
        notice(sub)
    print("DONE", mode, order.get("title"))


if __name__ == "__main__":
    main()
