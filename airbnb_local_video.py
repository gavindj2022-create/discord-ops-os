"""Build a local 16:9 edited Airbnb walkthrough before Higgsfield polish."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

import requests
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import airbnb_studio

RENDER_ROOT = Path("airbnb_renders")
DEFAULT_SIZE = (1920, 1080)
DEFAULT_FPS = 24
DEFAULT_SHOT_SECONDS = 3.2
DEFAULT_TRANSITION_SECONDS = 0.55


def _safe_name(text):
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in text.lower()).strip("-") or "video"


def _default_output_path(project):
    out_dir = RENDER_ROOT / project["slug"]
    return str(out_dir / f"{project['id']}-local-16x9.mp4")


def build_video_plan(slug, target_count=12, output_path=None, size=DEFAULT_SIZE,
                     fps=DEFAULT_FPS, shot_seconds=DEFAULT_SHOT_SECONDS):
    """Return the deterministic local edit plan for one house."""
    project = airbnb_studio.build_project(slug, target_count=target_count)
    if not project:
        return None
    shots = [s for s in project.get("shots", []) if (s.get("label") or "").lower() != "gallery"]
    if not shots:
        shots = project.get("shots", [])
    return {
        "id": project["id"],
        "slug": project["slug"],
        "house_name": project["house_name"],
        "location": project["location"],
        "tagline": project["tagline"],
        "size": tuple(size),
        "fps": int(fps),
        "output_path": output_path or _default_output_path(project),
        "shots": [
            {
                "n": i + 1,
                "room": shot.get("name", ""),
                "label": shot.get("label", ""),
                "source": shot["source"],
                "caption": shot.get("caption", ""),
                "verify": shot.get("verify", "unverified"),
                "duration": float(shot_seconds),
            }
            for i, shot in enumerate(shots)
        ],
    }


def _source_path(source, cache_dir):
    if source.get("kind") == "file":
        return Path(source["value"])
    value = source["value"]
    cache_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(value.split("?", 1)[0]).suffix or ".jpg"
    name = hashlib.sha1(value.encode("utf-8")).hexdigest() + suffix
    path = cache_dir / name
    if path.exists() and path.stat().st_size > 0:
        return path
    response = requests.get(value, timeout=30)
    response.raise_for_status()
    path.write_bytes(response.content)
    return path


def _cover_image(path, size):
    width, height = size
    with Image.open(path) as img:
        img = img.convert("RGB")
        scale = max(width / img.width, height / img.height)
        scaled = img.resize((int(img.width * scale) + 1, int(img.height * scale) + 1), Image.Resampling.LANCZOS)
    left = (scaled.width - width) // 2
    top = (scaled.height - height) // 2
    return scaled.crop((left, top, left + width, top + height))


def _motion_frame(base, progress, index, size):
    width, height = size
    zoom = 1.035 + (0.065 * progress)
    scaled = base.resize((int(width * zoom) + 1, int(height * zoom) + 1), Image.Resampling.LANCZOS)
    max_x = max(0, scaled.width - width)
    max_y = max(0, scaled.height - height)
    if index % 2:
        x = int(max_x * (1 - progress))
        y = int(max_y * (0.2 + 0.55 * progress))
    else:
        x = int(max_x * progress)
        y = int(max_y * (0.75 - 0.55 * progress))
    return scaled.crop((x, y, x + width, y + height))


def _iter_frames(images, plan, transition_seconds=DEFAULT_TRANSITION_SECONDS):
    size = tuple(plan["size"])
    fps = int(plan["fps"])
    transition_frames = max(1, int(transition_seconds * fps))
    black = Image.new("RGB", size, (0, 0, 0))
    prev_base = None
    for index, (base, shot) in enumerate(zip(images, plan["shots"])):
        frame_count = max(1, int(float(shot["duration"]) * fps))
        for frame_index in range(frame_count):
            progress = frame_index / max(1, frame_count - 1)
            frame = _motion_frame(base, progress, index, size)
            if index == 0 and frame_index < transition_frames:
                frame = Image.blend(black, frame, (frame_index + 1) / transition_frames)
            elif prev_base is not None and frame_index < transition_frames:
                prev = _motion_frame(prev_base, 1.0, index - 1, size)
                frame = Image.blend(prev, frame, (frame_index + 1) / transition_frames)
            if index == len(images) - 1 and frame_index >= frame_count - transition_frames:
                fade_progress = (frame_index - (frame_count - transition_frames)) / transition_frames
                frame = Image.blend(frame, black, max(0.0, min(1.0, fade_progress)))
            yield frame
        prev_base = base


def render_video(plan):
    """Render the local MP4 and return its path."""
    output = Path(plan["output_path"])
    output.parent.mkdir(parents=True, exist_ok=True)
    cache_dir = output.parent / "sources"
    size = tuple(plan["size"])
    images = [_cover_image(_source_path(shot["source"], cache_dir), size) for shot in plan["shots"]]
    width, height = size
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{width}x{height}",
        "-r", str(plan["fps"]),
        "-i", "-",
        "-an",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        str(output),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for frame in _iter_frames(images, plan):
            proc.stdin.write(frame.convert("RGB").tobytes())
        proc.stdin.close()
        _, stderr = proc.communicate()
    except Exception:
        proc.kill()
        raise
    if proc.returncode:
        raise RuntimeError(stderr.decode("utf-8", errors="replace")[-2000:])
    return str(output)


def build_and_render(slug, output_path=None, target_count=12, size=DEFAULT_SIZE,
                     fps=DEFAULT_FPS, shot_seconds=DEFAULT_SHOT_SECONDS):
    plan = build_video_plan(slug, target_count=target_count, output_path=output_path,
                            size=size, fps=fps, shot_seconds=shot_seconds)
    if not plan:
        return None
    render_video(plan)
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build a local 16:9 Airbnb walkthrough MP4.")
    parser.add_argument("--house", required=True, help="House slug, e.g. milpoint.")
    parser.add_argument("--output", help="Optional output MP4 path.")
    parser.add_argument("--width", type=int, default=DEFAULT_SIZE[0])
    parser.add_argument("--height", type=int, default=DEFAULT_SIZE[1])
    parser.add_argument("--fps", type=int, default=DEFAULT_FPS)
    parser.add_argument("--seconds", type=float, default=DEFAULT_SHOT_SECONDS)
    parser.add_argument("--json", action="store_true", help="Print plan JSON without rendering.")
    args = parser.parse_args(argv)

    plan = build_video_plan(args.house, output_path=args.output, size=(args.width, args.height),
                            fps=args.fps, shot_seconds=args.seconds)
    if not plan:
        print(f"Unknown house: {args.house}")
        return
    if args.json:
        import json
        print(json.dumps(plan, indent=2))
        return
    path = render_video(plan)
    print(f"Rendered {plan['house_name']} local 16:9 walkthrough: {path}")


if __name__ == "__main__":
    main()
