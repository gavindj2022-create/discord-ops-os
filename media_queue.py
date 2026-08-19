"""Higgsfield generation queue for Media Studio.

The Discord bot can't call the Higgsfield MCP directly, so the "Generate Video"
button just enqueues an approved brief here and announces it in #video-queue. A
worker that *does* have Higgsfield (an Alfred session, or media_worker.py driven
by `claude -p` when the CLI has the connector) picks up queued jobs, generates the
thumbnail + scene clips, and calls mark_ready() with the hosted media URLs — which
posts the finished package back to #video-queue.

State: media_queue.json  ->  {"jobs": [ {job}, ... ]}
"""

import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discord_lib import embed, load_json, post_webhook, save_json

QUEUE_FILE = "media_queue.json"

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


def new_job_id():
    return f"vq-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:4]}"


# ── enqueue ──

def enqueue(brief):
    """Create a generation job from a brief dict and persist it (status queued)."""
    job = {
        "id": new_job_id(),
        "brief_id": brief.get("id"),
        "topic": brief.get("topic", ""),
        "niche": brief.get("niche", ""),
        "style": brief.get("style", ""),
        "script": brief.get("script", ""),
        "scenes": brief.get("scenes", []),
        "captions": brief.get("captions", []),
        "caption_spec": brief.get("caption_spec", ""),
        "thumbnail_concept": brief.get("thumbnail", ""),
        "platforms": brief.get("platforms", []),
        "status": "queued",
        "created": datetime.now().isoformat(timespec="seconds"),
        "results": {},
    }
    jobs = load_jobs()
    jobs.append(job)
    save_jobs(jobs)
    return job


# ── embeds ──

def queue_embed(job):
    icon = STATUS_ICON.get(job["status"], "•")
    scenes = "\n".join(
        f"`{i + 1}.` {s.get('shot') or s.get('prompt', '')[:70]}"
        for i, s in enumerate(job.get("scenes", [])[:6])
    ) or "—"
    return embed(
        title=f"{icon} VIDEO QUEUE — {job['topic'][:80]}",
        description=(
            f"**Status:** `{job['status']}`  ·  **Scenes:** {len(job.get('scenes', []))}\n"
            f"**Thumbnail:** {job.get('thumbnail_concept', '—')[:300]}"
        ),
        fields=[{"name": "🎬 Shots", "value": scenes[:1000], "inline": False}],
        color=0x9B51E0,
        footer=f"Limitless · Media Studio · {job['id']}",
        timestamp=True,
    )


def result_embed(job):
    results = job.get("results", {})
    clips = results.get("clips", [])
    clip_lines = "\n".join(
        f"`{i + 1}.` [{c.get('shot', 'clip')[:40]}]({c.get('url')})"
        for i, c in enumerate(clips) if c.get("url")
    ) or "—"
    note = results.get("notes", "")
    desc = f"Generation complete — assembly-ready package below.\n\n**Clips:**\n{clip_lines}"
    if note:
        desc += f"\n\n{note}"
    e = embed(
        title=f"✅ READY — {job['topic'][:80]}",
        description=desc[:4000],
        color=0x27AE60,
        footer=f"Limitless · Media Studio · {job['id']} · assemble in CapCut, then /publish",
        timestamp=True,
    )
    if results.get("thumbnail_url"):
        e["image"] = {"url": results["thumbnail_url"]}
    return e


# ── posting ──

def _hook():
    return (load_json("webhooks.json") or {}).get("video_queue")


def post_queue_update(job):
    url = _hook()
    if not url:
        return None
    return post_webhook(url, embeds=[queue_embed(job)])


def mark_generating(job_id):
    return update_job(job_id, status="generating")


def mark_ready(job_id, thumbnail_url=None, clips=None, notes=""):
    """Record results, flip to ready, and post the finished package to #video-queue."""
    job = update_job(
        job_id,
        status="ready",
        results={"thumbnail_url": thumbnail_url, "clips": clips or [], "notes": notes},
    )
    if job:
        url = _hook()
        if url:
            post_webhook(url, embeds=[result_embed(job)])
    return job


def mark_failed(job_id, reason=""):
    job = update_job(job_id, status="failed", results={"notes": reason})
    if job:
        url = _hook()
        if url:
            post_webhook(url, content=f"🔴 Generation failed for `{job_id}` — {reason[:300]}")
    return job


if __name__ == "__main__":
    for j in load_jobs():
        print(f"{STATUS_ICON.get(j['status'], '•')} {j['id']}  {j['status']:<10} {j['topic'][:60]}")
