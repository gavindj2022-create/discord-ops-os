"""Higgsfield image-to-video worker for the Airbnb studio.

This module prints the exact render procedure for an Alfred session that has
the Higgsfield MCP. The studio now renders one 16:9 walkthrough at a time:
each leg imports a start photo and an end photo, then asks Kling 3.0 to morph
between them as a smooth real-estate fly-through.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import airbnb_credits
import airbnb_queue

WORKER_INSTRUCTIONS = """\
HIGGSFIELD AIRBNB - 16:9 morph walkthrough render procedure (run with the Higgsfield MCP):

1. Get the next job:   python airbnb_worker.py --json
   It lists walkthrough legs. Each leg has a start_source and end_source
   (kind=url | kind=file), a camera move, a prompt, and verification status.

2. Refresh pricing + balance:
   - Higgsfield get_cost for Kling 3.0 image-to-video, std mode, 16:9, 5s,
     sound off, start_image + end_image.
     Push it:   python airbnb_worker.py --set-cost <credits>
   - Higgsfield show_plans_and_credits -> current balance.
     Push it:   python airbnb_worker.py --snapshot <credits>
   If balance cannot cover the job estimate, STOP:
     python airbnb_worker.py --fail <job_id> "low credits - top up"

3. Start: python airbnb_worker.py --start <job_id> --before <balance>
   This snapshots the pre-render balance and posts the live counter.

4. For each leg:
   a. Import BOTH photos:
        kind=url  -> Higgsfield media_import_url -> media_id
        kind=file -> Higgsfield media_upload -> media_confirm -> media_id
   b. Generate one Kling 3.0 clip:
        model=Kling 3.0, mode=std, sound=off, aspect=16:9, duration=5s,
        start_image=<start media_id>, end_image=<end media_id>,
        prompt=<leg prompt>.
      Poll to done.
   c. After EACH clip: read balance and update the live counter:
        python airbnb_worker.py --tick <job_id> --clip-n <n> --remaining <balance> --label "From -> To"
   d. Collect each hosted MP4 URL.

5. Finish - report all clips + final balance:
   python airbnb_worker.py --done <job_id> --after <balance> --cover <thumb_url> \\
     --clip "16:9|Front -> Living|https://...mp4" --clip "16:9|Living -> Backyard|https://...mp4"

6. Gav assembles the 16:9 walkthrough in CapCut, adds a music bed, exports.
"""


def job_legs(job):
    return job.get("legs") or job.get("shots", [])


def verification_errors(job):
    errors = []
    for leg in job_legs(job):
        if leg.get("verify") == "mismatch":
            label = f"{leg.get('from_room', 'start')} -> {leg.get('to_room', 'end')}"
            errors.append(f"{label}: source attribution mismatch")
    return errors


def job_spec_text(job):
    lines = []
    for leg in job_legs(job):
        if leg.get("start_source") and leg.get("end_source"):
            start = leg.get("start_source", {})
            end = leg.get("end_source", {})
            label = f"{leg.get('from_room', '')} -> {leg.get('to_room', '')}"
            lines.append(
                f"  {leg['n']:>2}. [{leg.get('verify', 'unverified')}] {label[:60]}\n"
                f"       move: {leg.get('camera_move')}\n"
                f"       start: {start.get('value')}\n"
                f"       end: {end.get('value')}\n"
                f"       prompt: {leg.get('prompt')}"
            )
            continue

        src = leg.get("source", {})
        reel = "  +9:16" if leg.get("reel") else ""
        lines.append(
            f"  {leg['n']:>2}. [{src.get('kind')}] {leg.get('room', '')[:34]}"
            f"  - {leg.get('move')}{reel}\n"
            f"       photo: {src.get('value')}\n"
            f"       caption: {leg.get('caption')}\n"
            f"       prompt: {leg.get('prompt')}"
        )

    est = job.get("credit_estimate", {})
    errors = verification_errors(job)
    warning = ""
    if errors:
        warning = "\nVERIFICATION BLOCK:\n" + "\n".join(f"  - {e}" for e in errors) + "\n"
    return (
        f"JOB {job['id']}  -  {job['house_name']}\n"
        f"Formats: {', '.join(job.get('formats', []))}   "
        f"Clips: {job['clip_count']} (tour {job['tour_clips']} + reel {job['reel_clips']})\n"
        f"Estimate: ~{est.get('total', '?')} credits "
        f"({est.get('low', '?')}-{est.get('high', '?')})\n"
        f"{warning}"
        "Legs:\n" + "\n".join(lines)
    )


def _parse_clip(value):
    """'16:9|Room name|https://...mp4' -> {format, room, url}."""
    parts = value.split("|", 2)
    if len(parts) == 3:
        fmt, room, url = parts
        return {"format": fmt.strip(), "room": room.strip(), "url": url.strip()}
    return {"format": "16:9", "room": "clip", "url": value.strip()}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Higgsfield Airbnb image-to-video worker.")
    parser.add_argument("--list", action="store_true", help="List all jobs.")
    parser.add_argument("--json", action="store_true", help="Print the next queued job as JSON.")
    parser.add_argument("--start", metavar="JOB_ID", help="Mark generating + start live counter.")
    parser.add_argument("--before", type=float, help="Pre-render balance (with --start).")
    parser.add_argument("--tick", metavar="JOB_ID", help="Update the live counter after a clip.")
    parser.add_argument("--clip-n", type=int, default=0, help="Clips done so far (with --tick).")
    parser.add_argument("--remaining", type=float, help="Current balance (with --tick).")
    parser.add_argument("--label", default="", help="Current room label (with --tick).")
    parser.add_argument("--done", metavar="JOB_ID", help="Mark ready + post deliverables.")
    parser.add_argument("--after", type=float, help="Final balance (with --done).")
    parser.add_argument("--cover", help="Cover image URL (with --done).")
    parser.add_argument("--clip", action="append", default=[],
                        help="'fmt|room|url' (repeatable, with --done).")
    parser.add_argument("--fail", nargs=2, metavar=("JOB_ID", "REASON"), help="Mark a job failed.")
    parser.add_argument("--set-cost", type=float, help="Cache the per-clip credit cost from the MCP.")
    parser.add_argument("--snapshot", type=float, help="Record current balance from the MCP.")
    args = parser.parse_args(argv)

    if args.set_cost is not None:
        print(f"clip cost cached: {airbnb_credits.set_clip_cost(args.set_cost)}")
        return
    if args.snapshot is not None:
        print(f"balance snapshot: {airbnb_credits.snapshot(args.snapshot)}")
        return
    if args.list:
        for j in airbnb_queue.load_jobs():
            icon = airbnb_queue.STATUS_ICON.get(j["status"], "*")
            print(f"{icon} {j['id']}  {j['status']:<10} {j.get('house_name', '')[:40]}")
        return
    if args.start:
        job = airbnb_queue.get_job(args.start)
        errors = verification_errors(job or {})
        if errors:
            reason = "; ".join(errors)
            airbnb_queue.mark_failed(args.start, reason)
            print(f"{args.start} refused: {reason}")
            return
        if args.before is not None:
            airbnb_credits.snapshot(args.before)
        airbnb_queue.mark_generating(args.start, credit_before=args.before)
        airbnb_queue.start_live_counter(args.start)
        print(f"{args.start} -> generating (live counter posted)")
        return
    if args.tick:
        job = airbnb_queue.get_job(args.tick)
        spent = None
        if job and job.get("credit_before") is not None and args.remaining is not None:
            spent = round(job["credit_before"] - args.remaining, 1)
        if args.remaining is not None:
            airbnb_credits.snapshot(args.remaining)
        airbnb_queue.update_live_counter(args.tick, args.clip_n, spent, args.remaining, args.label)
        print(f"{args.tick} tick: clip {args.clip_n}, remaining {args.remaining}, spent {spent}")
        return
    if args.fail:
        airbnb_queue.mark_failed(args.fail[0], args.fail[1])
        print(f"{args.fail[0]} -> failed ({args.fail[1]})")
        return
    if args.done:
        clips = [_parse_clip(c) for c in args.clip]
        airbnb_queue.mark_ready(args.done, clips=clips, credit_after=args.after, cover_url=args.cover)
        print(f"{args.done} -> ready ({len(clips)} clips). Posted to #finished-films + ledger.")
        return

    pending = airbnb_queue.pending_jobs()
    if not pending:
        print("Queue empty - no jobs to render.")
        return
    job = pending[0]
    if args.json:
        import json
        print(json.dumps(job, indent=2))
        return
    print(WORKER_INSTRUCTIONS)
    print("\nNEXT JOB:\n" + job_spec_text(job))


if __name__ == "__main__":
    main()
