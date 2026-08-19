"""Cinematic project planner for the Higgsfield Airbnb studio.

The first render pass is a one-house-at-a-time 16:9 walkthrough. Each Kling clip
is a morph leg from one real listing photo into the next using start_image and
end_image. Reel output is kept as a future plan, but it does not spend credits
until explicitly enabled after the walkthrough is proven.

State: airbnb_projects.json   (no network/Discord beyond the embed builder)
"""

import argparse
import json
import re
import sys
import uuid
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import airbnb_credits
import airbnb_houses
from discord_lib import embed, load_json, save_json

PROJECTS_FILE = "airbnb_projects.json"

FORMATS = ["16:9"]
GOLD = 0xC9A46B  # STR brand gold

WALKTHROUGH_STYLE = (
    "Continuous cinematic real-estate walkthrough, smooth fast forward drone glide, "
    "fluid gimbal motion as if flying through the home, photoreal, keep architecture "
    "and proportions accurate, no warping or morphing of structures, natural light, "
    "16:9, filmic color grade."
)

VERIFY_RANK = {"verified": 0, "unverified": 1, "mismatch": 2}


def _caption_for(shot, house):
    """One short feature caption for future reel use."""
    chips = shot.get("chips") or []
    if chips:
        return " - ".join(chips[:2])
    name = shot.get("name", "")
    if name and not name.lower().startswith(house["name"].lower()):
        return name
    return house["tagline"]


def _shot_text(shot):
    return f"{shot.get('label', '')} {shot.get('name', '')}".lower()


def _shot_bucket(shot):
    text = _shot_text(shot)
    if "exterior" in text or re.search(r"\b(front|entrance)\b", text):
        return 0
    if any(k in text for k in ("backyard", "waterfront", "outdoor", "outdoors",
                               "pool", "patio", "deck", "shore", "lake", "beach")):
        return 90
    if any(k in text for k in ("main floor", "indoor living", "living", "kitchen", "dining")):
        return 10
    if any(k in text for k in ("lower level", "lower lounge", "lounge", "game")):
        return 20
    if any(k in text for k in ("sleeping", "upstairs", "bedroom", "suite")):
        return 30
    if "bath" in text:
        return 40
    return 50


def _ordered_walkthrough_shots(raw_shots):
    indexed = [(i, s) for i, s in enumerate(raw_shots)]
    return [s for i, s in sorted(indexed, key=lambda item: (_shot_bucket(item[1]), item[0]))]


def _walkthrough_path(raw_shots):
    """Return the actual fly-through path: front, interiors, one outside outro."""
    ordered = _ordered_walkthrough_shots(raw_shots)
    if len(ordered) <= 2:
        return ordered

    entry = ordered[0]
    rest = [s for s in ordered[1:] if s["source"]["value"] != entry["source"]["value"]]
    outdoor = [s for s in rest if _shot_bucket(s) == 90]
    interiors = [s for s in rest if _shot_bucket(s) != 90]
    named_outdoor = [s for s in outdoor if (s.get("label") or "").lower() != "gallery"]
    outro = (named_outdoor[-1] if named_outdoor else
             outdoor[-1] if outdoor else
             interiors[-1] if interiors else rest[-1])

    path = [entry]
    for shot in interiors:
        if shot["source"]["value"] != outro["source"]["value"]:
            path.append(shot)
    if path[-1]["source"]["value"] != outro["source"]["value"]:
        path.append(outro)
    return path


def _worst_verify(*statuses):
    return max((s or "unverified" for s in statuses), key=lambda s: VERIFY_RANK.get(s, 1))


def _camera_move(kind, start, end):
    start_name = start.get("name") or start.get("label") or "the previous space"
    end_name = end.get("name") or end.get("label") or "the next space"
    if kind == "entry":
        return (
            "drone glides toward the front of the house and in through the "
            f"front door into the {end_name}"
        )
    if kind == "exit":
        return (
            f"camera glides out from {start_name} and rises to reveal the "
            f"{end_name} and the full property"
        )
    return (
        f"smooth fast flying camera glides forward out of {start_name}, "
        f"through the doorway, into {end_name}"
    )


def _build_walkthrough_legs(path_shots):
    legs = []
    for i, (start, end) in enumerate(zip(path_shots, path_shots[1:]), 1):
        kind = "entry" if i == 1 else "exit" if i == len(path_shots) - 1 else "transition"
        move = _camera_move(kind, start, end)
        start_verify = start.get("verify", "unverified")
        end_verify = end.get("verify", "unverified")
        legs.append({
            "n": i,
            "kind": kind,
            "start_source": start["source"],
            "end_source": end["source"],
            "from_room": start.get("name", ""),
            "to_room": end.get("name", ""),
            "from_label": start.get("label", ""),
            "to_label": end.get("label", ""),
            "camera_move": move,
            "prompt": f"{move}. {WALKTHROUGH_STYLE}",
            "start_verify": start_verify,
            "end_verify": end_verify,
            "verify": _worst_verify(start_verify, end_verify),
            "start_source_link": start.get("source_link") or start["source"]["value"],
            "end_source_link": end.get("source_link") or end["source"]["value"],
        })
    return legs


def new_project_id(slug):
    return f"ab-{date.today().strftime('%Y%m%d')}-{slug}-{uuid.uuid4().hex[:3]}"


def build_project(slug, target_count=12, reel_max=6):
    """Build an approval-ready project dict for one house."""
    house = airbnb_houses.get_house(slug)
    if not house:
        return None
    raw_shots = airbnb_houses.curate_shots(slug, target_count)
    ordered_shots = _ordered_walkthrough_shots(raw_shots)
    path_shots = _walkthrough_path(raw_shots)

    shots = []
    for i, shot in enumerate(ordered_shots):
        item = dict(shot)
        item["n"] = i + 1
        item["caption"] = _caption_for(shot, house)
        shots.append(item)

    legs = _build_walkthrough_legs(path_shots)
    tour_clips = len(legs)
    reel_clips = 0
    clip_count = tour_clips
    est = airbnb_credits.estimate(clip_count)

    return {
        "id": new_project_id(slug),
        "slug": slug,
        "house_name": house["name"],
        "location": house["location"],
        "tagline": house["tagline"],
        "rating": house["rating"],
        "booking_url": house["booking_url"],
        "formats": FORMATS,
        "shots": shots,
        "legs": legs,
        "tour_clips": tour_clips,
        "reel_clips": reel_clips,
        "clip_count": clip_count,
        "credit_estimate": est,
        "reel_ready": bool(shots),
        "reel_policy": (
            "Deferred: build reels from the verified shot pool only if credits allow "
            f"({reel_max} max)."
        ),
        "created": datetime.now().isoformat(timespec="seconds"),
        "status": "planned",
    }


def load_projects():
    return load_json(PROJECTS_FILE) or {}


def save_project(project):
    projects = load_projects()
    projects[project["id"]] = project
    save_json(PROJECTS_FILE, projects)
    return project


def get_project(project_id):
    return load_projects().get(project_id)


def _verify_label(status):
    if status == "verified":
        return "OK"
    if status == "mismatch":
        return "BLOCK"
    return "REVIEW"


def _review_links(leg):
    links = []
    if leg.get("start_verify") == "unverified":
        links.append(f"[review start]({leg.get('start_source_link')})")
    if leg.get("end_verify") == "unverified":
        links.append(f"[review end]({leg.get('end_source_link')})")
    return " - ".join(links)


def project_embed(project):
    legs = project.get("legs", [])
    leg_lines = []
    for leg in legs[:14]:
        review = _review_links(leg)
        suffix = f" - {review}" if review else ""
        leg_lines.append(
            f"`{leg['n']:>2}.` **{_verify_label(leg.get('verify'))}** "
            f"**{leg['from_room'][:28]} -> {leg['to_room'][:28]}** - "
            f"_{leg['camera_move'][:80]}_{suffix}"
        )
    leg_text = "\n".join(leg_lines) or "-"

    est = project["credit_estimate"]
    fields = [
        {"name": f"Walkthrough legs ({len(legs)} Kling morph clips)",
         "value": leg_text[:1000], "inline": False},
        {"name": "Format",
         "value": (f"16:9 continuous walkthrough ({project['tour_clips']} clips). "
                   "Reels are planned from the same verified shot pool after credit check."),
         "inline": False},
        {"name": "Credit estimate",
         "value": airbnb_credits.estimate_line(est)[:1000], "inline": False},
    ]
    return embed(
        title=f"{project['house_name']} - cinematic walkthrough",
        description=(f"_{project['tagline']}_\n"
                     f"{project['location']} - {project['rating']} stars - "
                     "Kling 3.0 start_image -> end_image, sound off, 16:9 first.\n\n"
                     f"Approve to spend ~{est['total']} credits, Tweak to re-plan, or Cancel."),
        fields=fields,
        color=GOLD,
        footer=f"Limitless - Higgsfield Airbnb - {project['id']}",
        timestamp=True,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="Plan a Higgsfield Airbnb cinematic project.")
    parser.add_argument("--house", metavar="SLUG", required=True,
                        help=f"One of: {', '.join(airbnb_houses.HOUSE_ORDER)}")
    parser.add_argument("--json", action="store_true", help="Print the full project JSON.")
    args = parser.parse_args(argv)

    project = build_project(args.house)
    if not project:
        print(f"Unknown house: {args.house}")
        return
    if args.json:
        print(json.dumps(project, indent=2))
        return

    print(f"{project['house_name']} - project {project['id']}")
    print(f"  legs: {len(project['legs'])}   16:9 clips: {project['tour_clips']}   "
          f"reel clips now: {project['reel_clips']}   total clips: {project['clip_count']}")
    print(f"  estimate: {airbnb_credits.estimate_line(project['credit_estimate'])}")
    print("\n  walkthrough legs:")
    for leg in project["legs"]:
        print(f"   {leg['n']:>2}. [{leg['verify']}] {leg['from_room'][:28]:<28} -> "
              f"{leg['to_room'][:28]:<28} | {leg['kind']}")


if __name__ == "__main__":
    main()
