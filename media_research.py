"""Daily faceless-content research + production brief engine for Media Studio.

Each morning Alfred scans free trend feeds across Gav's content lanes
(business/money/AI, viral curiosity, motivation), picks the highest-opportunity
angle for the day, and writes a *production-ready* brief: hook/title options, a
full voiceover script, shot-by-shot Higgsfield scene prompts, a thumbnail
concept, and a caption + hashtags.

The brief is posted to #media-brief (with Generate Video / Tweak / New Topic /
Save buttons added by the bot), saved to the vault, and stored in
media_briefs.json so the Generate button can look it up by id.

Standalone:
    python media_research.py --once        # build, save, post (webhook, no buttons)
    python media_research.py --dry          # build + print, no posting
"""

import argparse
import json
import re
import sys
import time
import uuid
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import model_router
from discord_lib import embed, load_json, post_webhook, save_json, syslog
from news_brief import fetch_text, parse_rss_items

HERE = Path(__file__).parent
BRIEFS_FILE = "media_briefs.json"
VAULT = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain")
BRIEF_VAULT_DIR = VAULT / "Projects" / "Limitless Media" / "Briefs"

GOOGLE_NEWS = "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
GOOGLE_TRENDS = "https://trends.google.com/trending/rss?geo=US"
REDDIT_HOT = "https://www.reddit.com/r/{sub}/hot/.rss?limit=8"

# ── content lanes ──
# Starting niche: MOTIVATIONAL LARP (Bro2Bro / yellow-caption mentality content).
# LARP = "live action role play" your highest self — act as if, become the
# character, maintain the LARP until it's real. Each lane feeds the trend scan
# and biases topic selection; "let Alfred decide daily" = pick the strongest lane.
NICHES = [
    {
        "key": "larp",
        "name": "Motivational LARP",
        "query": "act as if OR become that man OR discipline mindset OR sigma motivation",
        "subreddits": ["GetMotivated", "selfimprovement", "Sigmamale"],
        "keywords": ["become", "discipline", "mindset", "grind", "future self", "act as if",
                     "self", "man", "war", "alone", "rise", "winner"],
    },
    {
        "key": "bro2bro",
        "name": "Bro2Bro / Brotherhood",
        "query": "bro to bro advice OR men supporting men OR keep going brother",
        "subreddits": ["GetMotivated", "decidingtobebetter", "getdisciplined"],
        "keywords": ["brother", "bro", "men", "alone", "real", "keep going", "proud",
                     "journey", "strong", "tough", "lonely"],
    },
    {
        "key": "mentality",
        "name": "Mentality / Self-Mastery",
        "query": "stoicism OR mental toughness OR discipline over motivation OR self mastery",
        "subreddits": ["Stoicism", "getdisciplined", "selfimprovement"],
        "keywords": ["discipline", "mental", "stoic", "control", "focus", "pain", "weak",
                     "strong", "habit", "mindset", "comfort"],
    },
]

# ── house style: motivational LARP / Bro2Bro / yellow-caption ──
STYLE_NAME = "Motivational LARP — Bro2Bro / yellow-caption"
YELLOW_HEX = "#f7c204"  # the on-screen keyword highlight + emotional/introspection signal
CAPTION_SPEC = (
    "BOLD UPPERCASE captions, 3-5 words per line, centered lower-third. White text, "
    f"thick black outline (5-8px), ONE keyword per line highlighted in yellow {YELLOW_HEX}. "
    "Word-by-word 'karaoke' pop synced to the voiceover. Font: Montserrat Black / Anton / "
    "The Bold Font (weight 800-900)."
)
STYLE_BRIEF = (
    "FORMAT: faceless 30-60s vertical 9:16 MOTIVATIONAL LARP reel in the Bro2Bro / "
    "mentality style. Theme = role-playing your highest self ('act as if', 'become that "
    "man', 'maintain the LARP', discipline, brotherhood, men supporting men). "
    "VOICEOVER: deep, slow, second-person bro-to-bro ('You're not behind, brother. You're "
    "just early.'), raw and real, builds to an uplifting payoff. "
    "B-ROLL: cinematic moody masculine AI scenes — lone disciplined man, 5am gym, cold rain, "
    "sharp suit, late-night work by lamplight, cold plunge, night drive, city skyline at dawn "
    "— slow motion, dark desaturated / teal-orange grade, shallow depth of field, no faces "
    "in tight focus, no readable logos or text. "
    f"ON-SCREEN CAPTIONS: {CAPTION_SPEC} "
    f"THUMBNAIL: bold UPPERCASE white + yellow {YELLOW_HEX} keyword, dark cinematic frame."
)


# ── trend scan ──

def _fetch_items(url, source, lane, limit=8):
    try:
        return parse_rss_items(fetch_text(url, timeout=15), source, lane, limit)
    except Exception:
        return []


def gather_trend_signals(niches=None):
    """Return {lane_key: [titles...]} pulled from news, Reddit, and Google Trends."""
    niches = niches or NICHES
    signals = {}
    trending_titles = [item["title"] for item in
                       _fetch_items(GOOGLE_TRENDS, "Google Trends", "trends", 12)]
    for niche in niches:
        titles = []
        news_url = GOOGLE_NEWS.format(q=niche["query"].replace(" ", "%20"))
        titles += [i["title"] for i in _fetch_items(news_url, "Google News", niche["key"], 6)]
        for sub in niche["subreddits"]:
            titles += [i["title"] for i in
                       _fetch_items(REDDIT_HOT.format(sub=sub), f"r/{sub}", niche["key"], 4)]
        signals[niche["key"]] = [t for t in titles if t]
    signals["_trending"] = trending_titles
    return signals


def _score_lane(niche, titles):
    """Reward keyword hits + raw signal volume so a hot lane bubbles up."""
    text = " ".join(titles).lower()
    hits = sum(text.count(kw) for kw in niche["keywords"])
    return hits * 2 + len(titles)


def select_lane(signals, niches=None):
    """Pick the day's strongest lane (the 'let Alfred decide daily' behaviour)."""
    niches = niches or NICHES
    ranked = sorted(
        niches,
        key=lambda n: _score_lane(n, signals.get(n["key"], [])),
        reverse=True,
    )
    return ranked[0]


# ── brief generation ──

BRIEF_SYSTEM = (
    "You are Alfred, Gav's content strategist for a faceless MOTIVATIONAL LARP channel "
    "(Bro2Bro / mentality style). Using the trend signals provided, design ONE "
    "high-opportunity video for today in this exact house style:\n"
    + STYLE_BRIEF +
    "\nReturn the brief using EXACTLY these section headers, each on its own line, in this "
    "order. No extra commentary before or after. Use '- ' for list items.\n\n"
    "TOPIC: <the specific angle, one line>\n"
    "NICHE: <one line>\n"
    "RATIONALE: <1-2 sentences on why this wins today>\n"
    "TITLES:\n- <hook 1>\n- <hook 2>\n- <hook 3>\n"
    "SCRIPT:\n<full deep bro-to-bro voiceover, 150-220 words, raw and uplifting; may span "
    "multiple lines>\n"
    "CAPTIONS:\n- <SHORT UPPERCASE on-screen line, 3-5 words, highlight word in *asterisks*>\n"
    "- <6 to 10 of these total, synced to the script beats>\n"
    "SCENES:\n- <shot label> :: <vivid Higgsfield text-to-video prompt, cinematic moody "
    "masculine 9:16 b-roll>\n- <4 to 6 scenes total>\n"
    "THUMBNAIL: <bold UPPERCASE thumbnail concept using a yellow keyword>\n"
    "POSTCAPTION: <the platform caption>\n"
    "HASHTAGS: <5-8 hashtags separated by spaces>\n"
    "PLATFORMS: <comma-separated, e.g. YouTube Shorts, TikTok, Instagram Reels>\n"
)

_SECTION_HEADERS = {"TOPIC", "NICHE", "RATIONALE", "TITLES", "SCRIPT", "CAPTIONS",
                    "SCENES", "THUMBNAIL", "POSTCAPTION", "HASHTAGS", "PLATFORMS"}


def build_brief_prompt(lane, signals):
    titles = signals.get(lane["key"], [])[:10]
    trending = signals.get("_trending", [])[:8]
    return (
        f"Today is {date.today().isoformat()}.\n"
        f"Target lane: {lane['name']}.\n\n"
        f"Recent signals in this lane:\n- " + "\n- ".join(titles or ["(no fresh signals)"]) +
        f"\n\nWhat's broadly trending right now:\n- " + "\n- ".join(trending or ["(none)"]) +
        "\n\nDesign the single best faceless video for today. JSON only."
    )


def _default_ask(prompt, system):
    text, _ = model_router.ask(prompt, forced="codex", system=system)
    return text


def _extract_json(text):
    """Pull the first JSON object out of a model reply (handles stray fences/prose)."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?|\n?```$", "", text).strip()
    start, depth = text.find("{"), 0
    if start == -1:
        return None
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except json.JSONDecodeError:
                    return None
    return None


def _header_of(line):
    """If a line begins a known section ('TOPIC:' or 'SCENES:'), return that header."""
    stripped = line.strip().lstrip("*# ").rstrip()
    for sep in (":", ""):
        head = stripped.split(":", 1)[0].strip().upper() if sep == ":" else stripped.upper()
        if head in _SECTION_HEADERS:
            inline = stripped.split(":", 1)[1].strip() if ":" in stripped else ""
            return head, inline
    return None, None


def parse_brief_sections(text):
    """Parse the labeled-section brief format into a dict (robust to multiline scripts)."""
    text = (text or "").replace("\r\n", "\n")
    lines = text.split("\n")
    sections, current, buffer = {}, None, []

    def flush():
        if current:
            sections[current] = "\n".join(buffer).strip()

    for line in lines:
        head, inline = _header_of(line)
        if head:
            flush()
            current, buffer = head, ([inline] if inline else [])
        elif current:
            buffer.append(line)
    flush()
    if not sections.get("TOPIC"):
        return {}

    def items(key):
        return [re.sub(r"^[-*•]\s*", "", ln).strip()
                for ln in sections.get(key, "").split("\n")
                if ln.strip() and re.match(r"^\s*[-*•]", ln)]

    scenes = []
    for raw in items("SCENES"):
        if "::" in raw:
            shot, prompt = raw.split("::", 1)
            scenes.append({"shot": shot.strip(), "prompt": prompt.strip()})
        elif raw:
            scenes.append({"shot": "Shot", "prompt": raw})

    return {
        "topic": sections.get("TOPIC", ""),
        "niche": sections.get("NICHE", ""),
        "rationale": sections.get("RATIONALE", ""),
        "titles": items("TITLES"),
        "script": sections.get("SCRIPT", ""),
        "captions": items("CAPTIONS"),
        "scenes": scenes,
        "thumbnail": sections.get("THUMBNAIL", ""),
        "caption": sections.get("POSTCAPTION", ""),
        "hashtags": sections.get("HASHTAGS", "").split(),
        "platforms": [p.strip() for p in sections.get("PLATFORMS", "").split(",") if p.strip()],
    }


def new_brief_id():
    return f"mb-{date.today().strftime('%Y%m%d')}-{uuid.uuid4().hex[:4]}"


def generate_brief(signals=None, ask_fn=None, lane=None):
    """Build a structured brief dict. ask_fn(prompt, system) -> text (injectable)."""
    signals = signals if signals is not None else gather_trend_signals()
    lane = lane or select_lane(signals)
    ask_fn = ask_fn or _default_ask
    raw = ask_fn(build_brief_prompt(lane, signals), BRIEF_SYSTEM)
    data = parse_brief_sections(raw) or _extract_json(raw) or {}
    brief = {
        "id": new_brief_id(),
        "date": date.today().isoformat(),
        "lane": lane["key"],
        "niche": data.get("niche") or lane["name"],
        "topic": data.get("topic") or "(topic generation failed)",
        "rationale": data.get("rationale", ""),
        "titles": data.get("titles") or [],
        "script": data.get("script", ""),
        "scenes": data.get("scenes") or [],
        "captions": data.get("captions") or [],
        "style": STYLE_NAME,
        "caption_spec": CAPTION_SPEC,
        "thumbnail": data.get("thumbnail", ""),
        "caption": data.get("caption", ""),
        "hashtags": data.get("hashtags") or [],
        "platforms": data.get("platforms") or ["YouTube Shorts", "TikTok", "Instagram Reels"],
        "status": "scripted",
    }
    return brief


# ── persistence ──

def load_briefs():
    return load_json(BRIEFS_FILE) or {}


def save_brief(brief):
    briefs = load_briefs()
    briefs[brief["id"]] = brief
    save_json(BRIEFS_FILE, briefs)
    return brief


def get_brief(brief_id):
    return load_briefs().get(brief_id)


def revise_script(brief_id, instruction, ask_fn=None):
    """Rewrite a brief's voiceover script per Gav's instruction; persist + re-save vault."""
    brief = get_brief(brief_id)
    if not brief:
        return None
    ask_fn = ask_fn or _default_ask
    system = ("You are Alfred revising a faceless-video voiceover script. Return ONLY the "
              "revised script text (150-220 words), no preamble.")
    prompt = (f"Current script:\n{brief['script']}\n\n"
              f"Revise it per this direction: {instruction}")
    revised = (ask_fn(prompt, system) or "").strip()
    if revised:
        brief["script"] = revised
        save_brief(brief)
        save_brief_vault(brief)
    return brief


def save_brief_vault(brief):
    BRIEF_VAULT_DIR.mkdir(parents=True, exist_ok=True)
    path = BRIEF_VAULT_DIR / f"{brief['date']} - {brief['id']}.md"
    scenes = "\n".join(
        f"{i + 1}. **{s.get('shot', 'Shot')}** — {s.get('prompt', '')}"
        for i, s in enumerate(brief["scenes"])
    )
    captions = "\n".join(f"- {c}" for c in brief.get("captions", []))
    body = "\n".join([
        "---",
        "tags: [limitless, media, faceless, larp, motivation]",
        f"brief_id: {brief['id']}",
        f"niche: {brief['niche']}",
        f"style: {brief.get('style', STYLE_NAME)}",
        f"created: {time.strftime('%Y-%m-%d %H:%M')}",
        "---",
        "",
        f"# {brief['topic']}",
        "",
        f"**Niche:** {brief['niche']}  ·  **Style:** {brief.get('style', STYLE_NAME)}",
        f"**Platforms:** {', '.join(brief['platforms'])}",
        f"**Why today:** {brief['rationale']}",
        "",
        "## Title / Hook options",
        "\n".join(f"- {t}" for t in brief["titles"]) or "- (none)",
        "",
        "## Voiceover script (deep bro-to-bro)",
        brief["script"] or "(none)",
        "",
        "## On-screen captions (yellow keyword = *asterisks*)",
        captions or "(none)",
        "",
        f"_Caption style:_ {brief.get('caption_spec', CAPTION_SPEC)}",
        "",
        "## Scene prompts (Higgsfield)",
        scenes or "(none)",
        "",
        "## Thumbnail",
        brief["thumbnail"] or "(none)",
        "",
        "## Caption",
        brief["caption"] or "(none)",
        "",
        "## Hashtags",
        " ".join(brief["hashtags"]),
        "",
    ])
    path.write_text(body, encoding="utf-8")
    return path


# ── embed ──

def brief_embed(brief):
    scenes = "\n".join(
        f"`{i + 1}.` {s.get('shot') or s.get('prompt', '')[:70]}"
        for i, s in enumerate(brief["scenes"][:6])
    ) or "—"
    titles = "\n".join(f"• {t}" for t in brief["titles"][:3]) or "—"
    captions = "  ·  ".join(brief.get("captions", [])[:8]) or "—"
    fields = [
        {"name": "🎯 Topic", "value": brief["topic"][:1000], "inline": False},
        {"name": "🪝 Hooks", "value": titles[:1000], "inline": False},
        {"name": "🟡 On-screen captions", "value": captions[:1000], "inline": False},
        {"name": "🎬 Scenes", "value": scenes[:1000], "inline": False},
        {"name": "🖼️ Thumbnail", "value": (brief["thumbnail"] or "—")[:1000], "inline": False},
        {"name": "🏷️ Tags", "value": (" ".join(brief["hashtags"]) or "—")[:1000], "inline": False},
    ]
    script = brief["script"] or "(script generation failed)"
    return embed(
        title=f"📹 MEDIA BRIEF — {brief['niche']}",
        description=f"_{brief['rationale']}_\n\n**Script:**\n{script}"[:4000],
        fields=fields,
        color=0xF7C204,  # yellow — the niche's signature caption color
        footer=f"Limitless · Media Studio · {brief['style']} · {brief['id']}",
        timestamp=True,
    )


# ── standalone posting ──

def post_brief_webhook(brief):
    hooks = load_json("webhooks.json")
    url = hooks.get("media_brief")
    if not url:
        print("No media_brief webhook configured yet — run build_media_section.py --apply.")
        return None
    return post_webhook(url, embeds=[brief_embed(brief)])


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the daily Media Studio brief.")
    parser.add_argument("--once", action="store_true", help="Build, save, and post via webhook.")
    parser.add_argument("--dry", action="store_true", help="Build and print only.")
    args = parser.parse_args(argv)

    brief = generate_brief()
    save_brief(brief)
    vault_path = save_brief_vault(brief)
    print(f"Brief {brief['id']} — {brief['topic']}")
    print(f"Saved to vault: {vault_path}")
    if args.dry:
        print(json.dumps(brief, indent=2)[:2000])
        return
    if args.once:
        post_brief_webhook(brief)
        print("Posted to #media-brief (webhook; buttons appear on the bot-posted brief).")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        syslog(f"media_research failed: {exc}", "error")
        raise
