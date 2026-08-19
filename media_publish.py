"""Publishing + analytics tracker for Media Studio (#published).

/publish records a live video link, flips its pipeline card to Published, and
posts it to #published. View stats come from the YouTube Data API when a
`youtube_api_key` is set in config.json; TikTok/Instagram have no free stats API
so those are tracked as links (views can be entered manually).

State: media_published.json -> {"videos": [ {video}, ... ]}
"""

import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discord_lib import embed, load_json, post_webhook, save_json

PUBLISHED_FILE = "media_published.json"
UA = {"User-Agent": "Mozilla/5.0 (Alfred-Media-Studio)"}


# ── platform detection ──

def detect_platform(url):
    u = (url or "").lower()
    if "youtu" in u:
        return "YouTube"
    if "tiktok" in u:
        return "TikTok"
    if "instagram" in u:
        return "Instagram"
    return "Other"


def youtube_video_id(url):
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", url or "")
    return m.group(1) if m else None


# ── youtube stats ──

def _youtube_key():
    return (load_json("config.json") or {}).get("youtube_api_key", "")


def fetch_youtube_stats(video_id, key=None):
    """Return {views, likes} or None. Uses the YouTube Data API when a key exists."""
    key = key or _youtube_key()
    if not key or not video_id:
        return None
    url = (
        "https://www.googleapis.com/youtube/v3/videos?part=statistics"
        f"&id={urllib.parse.quote(video_id)}&key={urllib.parse.quote(key)}"
    )
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        items = data.get("items") or []
        if not items:
            return None
        stats = items[0].get("statistics", {})
        return {
            "views": int(stats.get("viewCount", 0)),
            "likes": int(stats.get("likeCount", 0)),
        }
    except Exception:
        return None


# ── state ──

def load_videos():
    return (load_json(PUBLISHED_FILE) or {}).get("videos", [])


def save_videos(videos):
    save_json(PUBLISHED_FILE, {"videos": videos})


def record_publish(ref, url, platform=None, topic=None):
    """Record a published video. `ref` is the job/brief id it came from."""
    platform = platform or detect_platform(url)
    video = {
        "ref": ref,
        "url": url,
        "platform": platform,
        "topic": topic or "",
        "published_at": datetime.now().isoformat(timespec="seconds"),
        "views": None,
        "likes": None,
    }
    if platform == "YouTube":
        stats = fetch_youtube_stats(youtube_video_id(url))
        if stats:
            video.update(stats)
    videos = load_videos()
    videos.append(video)
    save_videos(videos)
    _post_published(video)
    return video


def refresh_stats():
    """Re-pull YouTube view counts for tracked videos."""
    videos = load_videos()
    changed = False
    for v in videos:
        if v.get("platform") == "YouTube":
            stats = fetch_youtube_stats(youtube_video_id(v.get("url", "")))
            if stats:
                v.update(stats)
                changed = True
    if changed:
        save_videos(videos)
    return videos


# ── presentation ──

def _fmt_views(v):
    if v is None:
        return "—"
    if v >= 1000:
        return f"{v / 1000:.1f}k"
    return str(v)


def _post_published(video):
    url = (load_json("webhooks.json") or {}).get("published")
    if not url:
        return None
    return post_webhook(url, embeds=[published_embed(video)])


def published_embed(video):
    icon = {"YouTube": "▶️", "TikTok": "🎵", "Instagram": "📸"}.get(video["platform"], "🔗")
    return embed(
        title=f"{icon} PUBLISHED — {(video.get('topic') or video['platform'])[:80]}",
        description=f"**Platform:** {video['platform']}\n**Link:** {video['url']}\n"
                    f"**Views:** {_fmt_views(video.get('views'))}",
        color=0x1ABC9C,
        footer=f"Limitless · Media Studio · {video.get('ref', '')}",
        timestamp=True,
    )


def stats_text():
    videos = load_videos()
    if not videos:
        return "No published videos yet. Use `/publish <id> <url>` after a video goes live."
    lines = ["📊 **Published performance**", ""]
    total = 0
    for v in sorted(videos, key=lambda x: x.get("views") or 0, reverse=True):
        views = v.get("views")
        total += views or 0
        lines.append(f"• **{(v.get('topic') or v['platform'])[:55]}** — {v['platform']} · "
                     f"{_fmt_views(views)} views")
    lines.append("")
    lines.append(f"**Total tracked views:** {_fmt_views(total)} across {len(videos)} videos")
    return "\n".join(lines)


if __name__ == "__main__":
    print(stats_text())
