"""Generation queue + live credit counter for the Higgsfield Airbnb studio.

Mirrors media_queue.py: the Discord bot can't call Higgsfield, so the Approve
button just enqueues a planned project here and the worker (an Alfred session
with the Higgsfield MCP) picks it up. The difference is the **live credit
counter**: the worker posts one embed to #render-room when it starts, then edits
it in place after every clip — spent so far, balance remaining, clip N/total —
so Gav watches the credits tick down live.

State: airbnb_queue.json  ->  {"jobs": [ {job}, ... ]}
"""

import sys
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import airbnb_credits
from discord_lib import edit_webhook_message, embed, load_json, post_webhook, progress_bar, save_json

QUEUE_FILE = "airbnb_queue.json"

GOLD = 0xC9A46B
GREEN = 0x27AE60
PURPLE = 0x9B51E0

STATUS_ICON = {
    "queued": "🟡",
    "generating": "🎬",
    "ready": "✅",
    "failed": "🔴",
}


# ── state ──

def load_jobs():
    return (load_json(QUEUE_FILE) or {}).get("jobs", [])


def save_jobs(jobs):
    save_json(QUEUE_FILE, {"jobs": jobs})


def get_job(job_id):
    for job in load_jobs():
        if job["id"] == job_id:
            return job
    return None


def update_job(job_id, **fields):
    jobs = load_jobs()
    for job in jobs:
        if job["id"] == job_id:
            job.update(fields)
            job["updated"] = datetime.now().isoformat(timespec="seconds")
            save_jobs(jobs)
            return job
    return None


def pending_jobs():
    return [job for job in load_jobs() if job.get("status") == "queued"]


def active_jobs():
    """Jobs that should block starting another one-house render."""
    return [job for job in load_jobs() if job.get("status") in ("queued", "generating")]


def new_job_id():
    return f"abq-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:4]}"


# ── enqueue ──

def enqueue(project, enforce_one_at_a_time=False):
    """Create a generation job from a planned project (status queued)."""
    if enforce_one_at_a_time and active_jobs():
        raise RuntimeError("active Airbnb render already queued or generating")
    job = {
        "id": new_job_id(),
        "project_id": project.get("id"),
        "slug": project.get("slug"),
        "house_name": project.get("house_name", ""),
        "tagline": project.get("tagline", ""),
        "booking_url": project.get("booking_url", ""),
        "formats": project.get("formats", ["16:9"]),
        "shots": project.get("shots", []),
        "legs": project.get("legs", []),
        "tour_clips": project.get("tour_clips", 0),
        "reel_clips": project.get("reel_clips", 0),
        "clip_count": project.get("clip_count", 0),
        "credit_estimate": project.get("credit_estimate", {}),
        "status": "queued",
        "created": datetime.now().isoformat(timespec="seconds"),
        "live_msg_id": None,
        "credit_before": None,
        "credit_after": None,
        "results": {},
    }
    jobs = load_jobs()
    jobs.append(job)
    save_jobs(jobs)
    return job


# ── webhooks ──
# The whole operation lives in ONE channel, so every post uses one webhook.
AIRBNB_HOOK = "airbnb"


def _hook(key=AIRBNB_HOOK):
    return (load_json("webhooks.json") or {}).get(key)


# ── queue announce (shot-room style summary) ──

def queue_embed(job):
    icon = STATUS_ICON.get(job["status"], "•")
    est = job.get("credit_estimate", {})
    reel_txt = f" + reel {job['reel_clips']}" if job.get("reel_clips") else ""
    return embed(
        title=f"{icon} RENDER QUEUED — {job['house_name']}",
        description=(f"**Status:** `{job['status']}`  ·  **Clips:** {job['clip_count']} "
                     f"(16:9 walkthrough {job['tour_clips']}{reel_txt})\n"
                     f"**Estimate:** ~{est.get('total', '?')} credits"),
        color=PURPLE,
        footer=f"Limitless · Higgsfield Airbnb · {job['id']}",
        timestamp=True,
    )


def post_queue_update(job):
    url = _hook()
    if not url:
        return None
    return post_webhook(url, embeds=[queue_embed(job)])


# ── live credit counter (#render-room, edit-in-place) ──

def live_embed(job, clip_idx, total, spent, remaining, label=""):
    pct = int((clip_idx / total) * 100) if total else 0
    spent_txt = f"{round(spent, 1)}" if spent is not None else "…"
    rem_txt = f"{round(remaining, 1)}" if remaining is not None else "unknown"
    return embed(
        title=f"🎬 RENDERING — {job['house_name']}",
        description=(f"{progress_bar(pct)}  **{clip_idx}/{total}** clips  ·  {pct}%\n"
                     f"**Now:** {label or '—'}"),
        fields=[
            {"name": "💳 Credits spent", "value": f"**{spent_txt}**", "inline": True},
            {"name": "🟢 Balance left", "value": f"**{rem_txt}**", "inline": True},
            {"name": "🎯 Estimate", "value": f"~{job.get('credit_estimate', {}).get('total', '?')}",
             "inline": True},
        ],
        color=GOLD,
        footer=f"Limitless · Higgsfield Airbnb · {job['id']} · live",
        timestamp=True,
    )


def start_live_counter(job_id):
    """Post the initial live-counter embed to #render-room; store its message id."""
    job = get_job(job_id)
    url = _hook()
    if not job or not url:
        return None
    msg = post_webhook(url, embeds=[live_embed(job, 0, job["clip_count"], 0,
                                               airbnb_credits.balance_value(), "starting…")])
    if msg:
        update_job(job_id, live_msg_id=msg.get("id"))
    return msg


def update_live_counter(job_id, clip_idx, spent, remaining, label=""):
    """Edit the live #render-room embed after a clip finishes."""
    job = get_job(job_id)
    url = _hook()
    if not job or not url or not job.get("live_msg_id"):
        return None
    e = live_embed(job, clip_idx, job["clip_count"], spent, remaining, label)
    return edit_webhook_message(url, job["live_msg_id"], [e])


# ── lifecycle ──

def mark_generating(job_id, credit_before=None):
    fields = {"status": "generating"}
    if credit_before is not None:
        fields["credit_before"] = credit_before
    return update_job(job_id, **fields)


def result_embed(job):
    results = job.get("results", {})
    clips = results.get("clips", [])
    by_fmt = {"16:9": [], "9:16": []}
    for c in clips:
        by_fmt.setdefault(c.get("format", "16:9"), []).append(c)

    def fmt_block(fmt):
        rows = by_fmt.get(fmt, [])
        return "\n".join(f"`{i + 1}.` [{c.get('room', 'clip')[:34]}]({c.get('url')})"
                         for i, c in enumerate(rows) if c.get("url")) or "—"

    spent = job.get("results", {}).get("spent")
    spent_txt = f"{spent} credits" if spent is not None else "see ledger"
    fields = [
        {"name": "🎞️ 16:9 walkthrough tour", "value": fmt_block("16:9")[:1000], "inline": False},
    ]
    if by_fmt.get("9:16") or job.get("reel_clips"):
        fields.append({"name": "📱 9:16 reel", "value": fmt_block("9:16")[:1000], "inline": False})
    e = embed(
        title=f"✅ FILMS READY — {job['house_name']}",
        description=(f"Assembly-ready clips below — drop into CapCut, add a music bed, export.\n"
                     f"**Spent:** {spent_txt}  ·  [Book listing]({job.get('booking_url', '')})"),
        fields=fields,
        color=GREEN,
        footer=f"Limitless · Higgsfield Airbnb · {job['id']} · assemble in CapCut",
        timestamp=True,
    )
    if results.get("cover_url"):
        e["image"] = {"url": results["cover_url"]}
    return e


def mark_ready(job_id, clips=None, credit_after=None, cover_url=None, notes=""):
    """Record results, flip to ready, post deliverables to #finished-films, log spend."""
    job = get_job(job_id)
    if not job:
        return None
    spent = None
    if job.get("credit_before") is not None and credit_after is not None:
        spent = round(float(job["credit_before"]) - float(credit_after), 1)
    job = update_job(
        job_id,
        status="ready",
        credit_after=credit_after,
        results={"clips": clips or [], "cover_url": cover_url, "notes": notes, "spent": spent},
    )
    # Post the finished package.
    url = _hook()
    if url:
        post_webhook(url, embeds=[result_embed(job)])
    # Record the true spend in the ledger + warn if low.
    airbnb_credits.record_spend(
        job_id, job.get("house_name", job.get("slug", "")), job.get("clip_count", 0),
        job.get("credit_estimate", {}).get("total"), job.get("credit_before"), credit_after,
    )
    airbnb_credits.post_ledger()
    airbnb_credits.low_balance_warning()
    return job


def mark_failed(job_id, reason=""):
    job = update_job(job_id, status="failed", results={"notes": reason})
    if job:
        url = _hook()
        if url:
            post_webhook(url, content=f"🔴 Render failed for `{job_id}` — {reason[:300]}")
    return job


if __name__ == "__main__":
    for j in load_jobs():
        print(f"{STATUS_ICON.get(j['status'], '•')} {j['id']}  {j['status']:<10} "
              f"{j.get('house_name', '')[:30]}  clips={j.get('clip_count')}")
