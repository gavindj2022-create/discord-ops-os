"""Higgsfield generation worker for Media Studio.

This is the bridge between the Discord queue and Higgsfield. Higgsfield is only
reachable through the MCP, so this worker is meant to be run *by an Alfred session
that has the Higgsfield connector* — either:

  • an interactive Alfred/Claude session ("Alfred, process the media queue"), or
  • `claude -p` via start_media_worker.bat *if* that CLI has the Higgsfield MCP.

Run `python media_worker.py` to print the next queued job as a ready-to-execute
generation spec. The session then follows WORKER_INSTRUCTIONS using the Higgsfield
MCP tools and reports results back with the helpers here (mark_generating /
complete_job / fail_job), which post the finished package to #video-queue.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import media_queue

WORKER_INSTRUCTIONS = """\
MEDIA STUDIO — Higgsfield generation procedure (run with the Higgsfield MCP):

1. Run `python media_worker.py --json` to get the next queued job (id, scenes, thumbnail_concept).
2. Check credits with the Higgsfield `show_plans_and_credits` tool. If credits are too
   low to cover one thumbnail image + every scene clip, STOP and run
   `python media_worker.py --fail <job_id> "low credits — top up"`.
3. Call `media_queue.mark_generating(<job_id>)` (or `python media_worker.py --start <job_id>`).
4. Generate the thumbnail: Higgsfield `generate_image` from `thumbnail_concept` (9:16). Keep its hosted URL.
5. For each scene, Higgsfield `generate_video` (text-to-video, 9:16, cinematic) from `scene.prompt`.
   Poll job status until each finishes; collect the hosted MP4 URL per scene.
6. Report results:
   `python media_worker.py --done <job_id> --thumb <url> --clip "shot=URL" --clip "shot=URL" ...`
   (or call media_queue.mark_ready(job_id, thumbnail_url=..., clips=[{"shot":..,"url":..}]) directly).
   This posts the assembly-ready package to #video-queue and flips the pipeline card to Ready.
7. Gav assembles the clips + voiceover in CapCut, then runs /publish <job_id> <live_url>.
"""


def job_spec_text(job):
    scenes = "\n".join(
        f"  {i + 1}. [{s.get('shot', 'shot')}] {s.get('prompt', '')}"
        for i, s in enumerate(job.get("scenes", []))
    )
    captions = " | ".join(job.get("captions", []))
    return (
        f"JOB {job['id']}  ·  {job['topic']}\n"
        f"Niche: {job.get('niche', '')}   Style: {job.get('style', '')}\n"
        f"Caption style: {job.get('caption_spec', '')}\n"
        f"On-screen captions: {captions}\n"
        f"Thumbnail concept (bold UPPERCASE + yellow keyword): {job.get('thumbnail_concept', '')}\n"
        f"Scenes ({len(job.get('scenes', []))}):\n{scenes}\n"
    )


def _parse_clip(value):
    if "=" in value:
        shot, url = value.split("=", 1)
        return {"shot": shot.strip(), "url": url.strip()}
    return {"shot": "clip", "url": value.strip()}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Media Studio Higgsfield generation worker.")
    parser.add_argument("--list", action="store_true", help="List all jobs.")
    parser.add_argument("--json", action="store_true", help="Print the next queued job as JSON.")
    parser.add_argument("--start", metavar="JOB_ID", help="Mark a job as generating.")
    parser.add_argument("--done", metavar="JOB_ID", help="Mark a job ready and post results.")
    parser.add_argument("--fail", nargs=2, metavar=("JOB_ID", "REASON"), help="Mark a job failed.")
    parser.add_argument("--thumb", help="Thumbnail hosted URL (with --done).")
    parser.add_argument("--clip", action="append", default=[], help="shot=URL (repeatable, with --done).")
    args = parser.parse_args(argv)

    if args.list:
        for j in media_queue.load_jobs():
            icon = media_queue.STATUS_ICON.get(j["status"], "•")
            print(f"{icon} {j['id']}  {j['status']:<10} {j['topic'][:60]}")
        return

    if args.start:
        media_queue.mark_generating(args.start)
        print(f"{args.start} -> generating")
        return

    if args.fail:
        media_queue.mark_failed(args.fail[0], args.fail[1])
        print(f"{args.fail[0]} -> failed ({args.fail[1]})")
        return

    if args.done:
        clips = [_parse_clip(c) for c in args.clip]
        media_queue.mark_ready(args.done, thumbnail_url=args.thumb, clips=clips)
        print(f"{args.done} -> ready ({len(clips)} clips). Posted to #video-queue.")
        return

    pending = media_queue.pending_jobs()
    if not pending:
        print("Queue empty — no jobs to generate.")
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
