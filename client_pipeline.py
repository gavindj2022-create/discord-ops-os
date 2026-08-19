"""Client pipeline seed cards for Alfred Discord Founder OS.

The module is intentionally offline-testable: no Discord calls, no network, and
vault enrichment is optional read-only discovery from caller-provided paths.
"""

import copy
import re
from pathlib import Path


DISCORD_MESSAGE_LIMIT = 2000
DISCORD_EMBED_DESCRIPTION_LIMIT = 4096
PLACEHOLDER_URL = "Needs website link"
FOOTER = "Limitless - Alfred - client pipeline"

SECRET_PATTERNS = [
    re.compile(r"discord(?:app)?\.com/api/webhooks", re.I),
    re.compile(r"\b(webhook|token|secret|api[_ -]?key|password)\b", re.I),
]

URL_RE = re.compile(r"https?://[^\s<>)\]\"']+", re.I)


BASE_CLIENTS = [
    {
        "key": "studiobee",
        "name": "Studio B Hair Design & Spa",
        "stage": "pilot",
        "lane": "AI receptionist + weekly BI",
        "owner": "Becky",
        "location": "Peoria, IL",
        "links": {
            "website": PLACEHOLDER_URL,
            "booking": "https://studio-b-hair-design.square.site/",
            "facebook": "https://www.facebook.com/StudioBHairDesign16/",
        },
        "status": "Pilot with Ana Johnson; full salon expansion depends on owner approval and Square access.",
        "next_move": "Confirm Square access path, then package the Bella pilot proof for Becky.",
        "proof": [
            "Existing salon pilot",
            "Square booking flow identified",
            "Weekly BI report workflow drafted",
        ],
    },
    {
        "key": "je_ward",
        "name": "Example Client LLC",
        "stage": "published",
        "lane": "static website + lead forms",
        "owner": "Jackson Ward",
        "location": "Peoria, IL",
        "links": {
            "website": "https://example-client.com",
            "preview": "https://jeward-llc.pages.dev",
        },
        "status": "Six-page site live with contact, junk removal, and public adjusting forms.",
        "next_move": "Collect real photos and confirm ongoing maintenance offer.",
        "proof": [
            "Cloudflare Pages deployment",
            "Custom domain live",
            "Form submissions routed to business email",
        ],
    },
    {
        "key": "sdr_str",
        "name": "Short Term Retreats",
        "stage": "active",
        "lane": "STR website + walkthrough funnel",
        "owner": "Gav / family STR portfolio",
        "location": "Peoria, IL",
        "links": {
            "website": "https://str-website.pages.dev/",
        },
        "status": "Airbnb/STR website and property walkthrough assets are in active build state.",
        "next_move": "Publish or send the STR website demo, then turn the flow into a repeatable owner outreach kit.",
        "proof": [
            "STR website project exists",
            "Walkthrough pages for properties exist",
            "Family portfolio can supply proof assets",
        ],
    },
]

DISCOVERY_TARGETS = {
    "studiobee": ["Studio B", "StudioBee", "Studio B Hair Design"],
    "je_ward": ["Example Client", "JE Ward", "J E Ward", "Ward LLC"],
    "sdr_str": ["Short Term Retreats", "STR Website", "Airbnb STR"],
}


def trim(text, limit):
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def sanitize_text(value):
    text = str(value or "").replace("@everyone", "@ everyone").replace("@here", "@ here")
    lines = []
    for line in text.splitlines():
        if any(pattern.search(line) for pattern in SECRET_PATTERNS):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _clean_url(url):
    url = sanitize_text(url).strip().rstrip(".,")
    if not url.startswith(("http://", "https://")):
        return ""
    if any(pattern.search(url) for pattern in SECRET_PATTERNS):
        return ""
    return url


def _candidate_files(vault_path):
    root = Path(vault_path)
    if not root.exists():
        return []
    allowed = {".md", ".html", ".json", ".txt"}
    files = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in allowed:
            continue
        lowered = str(path).lower()
        if any(skip in lowered for skip in ("webhook", ".env", "secret", "token")):
            continue
        files.append(path)
    return files


def discover_client_links(vault_path, client_key):
    """Find safe public URLs for one client from markdown/html/json notes."""
    terms = [term.lower() for term in DISCOVERY_TARGETS.get(client_key, [])]
    if not terms:
        return {}

    discovered = {}
    for path in _candidate_files(vault_path):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lowered = text.lower()
        if not any(term in lowered for term in terms):
            continue
        for match in URL_RE.findall(text):
            url = _clean_url(match)
            if not url:
                continue
            discovered.setdefault("website", url)
            if "facebook.com" in url:
                discovered["facebook"] = url
            if "square.site" in url:
                discovered["booking"] = url
            if "pages.dev" in url:
                discovered["preview"] = url
        if discovered.get("website"):
            break
    return discovered


def _merge_links(card, discovered):
    if not discovered:
        return card
    links = dict(card.get("links", {}))
    for label, url in discovered.items():
        clean = _clean_url(url)
        if not clean:
            continue
        if label not in links or links[label] == PLACEHOLDER_URL:
            links[label] = clean
    card["links"] = links
    return card


def seed_client_cards(vault_path=None):
    cards = copy.deepcopy(BASE_CLIENTS)
    if vault_path:
        for card in cards:
            _merge_links(card, discover_client_links(vault_path, card["key"]))
    return [_sanitize_card(card) for card in cards]


def get_client_card(key, vault_path=None):
    for card in seed_client_cards(vault_path=vault_path):
        if card["key"] == key:
            return card
    raise KeyError(f"Unknown client pipeline card: {key}")


def _sanitize_card(card):
    clean = {}
    for key, value in card.items():
        if isinstance(value, str):
            clean[key] = sanitize_text(value)
        elif isinstance(value, list):
            clean[key] = [sanitize_text(item) for item in value if sanitize_text(item)]
        elif isinstance(value, dict):
            clean[key] = {
                sanitize_text(k): sanitize_text(v)
                for k, v in value.items()
                if sanitize_text(k) and sanitize_text(v)
            }
        else:
            clean[key] = value
    return clean


def _link_lines(card):
    lines = []
    for label, url in card.get("links", {}).items():
        lines.append(f"- {label.title()}: {url}")
    return lines or [f"- Website: {PLACEHOLDER_URL}"]


def client_card_text(card):
    proof = card.get("proof") or []
    lines = [
        f"**{card['name']}**",
        f"Stage: {card['stage']}",
        f"Lane: {card['lane']}",
        f"Owner: {card['owner']}",
        f"Location: {card['location']}",
        "",
        "Links:",
        *_link_lines(card),
        "",
        f"Status: {card['status']}",
        f"Next: {card['next_move']}",
    ]
    if proof:
        lines.extend(["", "Proof:", *[f"- {item}" for item in proof]])
    return trim(sanitize_text("\n".join(lines)), DISCORD_MESSAGE_LIMIT)


def _field(name, value, inline=False):
    return {
        "name": trim(sanitize_text(name), 256),
        "value": trim(sanitize_text(value) or "-", 1024),
        "inline": inline,
    }


def client_card_embed(card):
    links = "\n".join(_link_lines(card))
    proof = "\n".join(f"- {item}" for item in card.get("proof", [])) or "-"
    description = f"{card['lane']}\n\n{card['status']}"
    return {
        "title": trim(sanitize_text(card["name"]), 256),
        "description": trim(sanitize_text(description), DISCORD_EMBED_DESCRIPTION_LIMIT),
        "color": 0xD4AF37,
        "fields": [
            _field("Stage", card["stage"], inline=True),
            _field("Owner", card["owner"], inline=True),
            _field("Location", card["location"], inline=True),
            _field("Links", links),
            _field("Next Move", card["next_move"]),
            _field("Proof", proof),
        ],
        "footer": {"text": FOOTER},
    }


def client_thread_seed(card):
    return {
        "content": client_card_text(card),
        "embeds": [client_card_embed(card)],
    }


def client_pipeline_payloads(vault_path=None):
    return [client_thread_seed(card) for card in seed_client_cards(vault_path=vault_path)]
