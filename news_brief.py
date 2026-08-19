"""RSS-based signal brief for Founder OS.

The goal is not a generic headline dump. Alfred ranks world, AI, market, and
crypto items into a compact "why it matters" style brief for Gav.
"""

import html
import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import portfolio
from discord_lib import embed
from market_intel import format_news_signal


# Company / asset aliases so a headline that never says the ticker still matches
# one of Gav's holdings. Tickers not listed fall back to the symbol itself.
HOLDING_ALIASES = {
    "NVDA": ["nvidia"],
    "AMD": ["amd", "advanced micro"],
    "MSFT": ["microsoft"],
    "CVX": ["chevron"],
    "ADBE": ["adobe"],
    "OKLO": ["oklo"],
    "SPCX": ["spacex"],
    "BTC": ["bitcoin"],
    "SOL": ["solana"],
    "VOO": ["s&p 500", "sp500"],
}


def _holding_match(sym, text):
    """A headline matches a holding if it names the company (alias substring) OR
    carries the ticker as a standalone token (e.g. "NVDA" / "$NVDA"). The token
    rule avoids greedy false hits like WAR→"Warsh" or VU→ordinary words."""
    aliases = HOLDING_ALIASES.get(sym.upper())
    if aliases and any(a in text.lower() for a in aliases):
        return True
    return re.search(rf"(?<![A-Za-z0-9])\$?{re.escape(sym.upper())}(?![A-Za-z0-9])", text) is not None


SOURCES_FILE = Path(__file__).parent / "news_sources.json"

DEFAULT_NEWS_SOURCES = [
    {"name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "lane": "world"},
    {"name": "NPR News", "url": "https://feeds.npr.org/1001/rss.xml", "lane": "world"},
    {"name": "HN Front Page", "url": "https://hnrss.org/frontpage", "lane": "ai-tech"},
    {"name": "CNBC Markets", "url": "https://www.cnbc.com/id/100003114/device/rss/rss.html", "lane": "markets"},
    {"name": "CoinDesk", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/", "lane": "crypto"},
    # ── markets: WSJ + Bloomberg (free headlines + links; bodies are paywalled) ──
    {"name": "WSJ Markets", "url": "https://feeds.a.dj.com/rss/RSSMarketsMain.xml", "lane": "markets"},
    {"name": "Bloomberg", "url": "https://news.google.com/rss/search?q=site:bloomberg.com+markets+when:1d&hl=en-US&gl=US&ceid=US:en", "lane": "markets"},
    # ── government / policy signal ──
    {"name": "Federal Reserve", "url": "https://www.federalreserve.gov/feeds/press_all.xml", "lane": "gov"},
    {"name": "SEC", "url": "https://www.sec.gov/news/pressreleases.rss", "lane": "gov"},
    {"name": "BLS Economic Data", "url": "https://www.bls.gov/feed/bls_latest.rss", "lane": "gov"},
]


def load_sources():
    """Enabled sources from news_sources.json; falls back to the built-in list.
    Gav toggles sources by flipping 'enabled' in the JSON — no code change."""
    try:
        data = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
        enabled = [s for s in data.get("sources", []) if s.get("enabled")]
        if enabled:
            return enabled
    except Exception:
        pass
    return DEFAULT_NEWS_SOURCES


NEWS_SOURCES = load_sources()

SIGNAL_KEYWORDS = [
    "ai",
    "artificial intelligence",
    "openai",
    "nvidia",
    "chips",
    "semiconductor",
    "market",
    "stocks",
    "fed",
    "fomc",
    "rates",
    "inflation",
    "cpi",
    "jobs",
    "gdp",
    "treasury",
    "yield",
    "bitcoin",
    "crypto",
    "startup",
    "automation",
    "real estate",
    "small business",
    "war",
    "sanctions",
    "nuclear",
    "oil",
    "energy",
    "tariff",
]


def fetch_text(url, timeout=20):
    # SEC/gov feeds require a descriptive UA with contact info.
    request = urllib.request.Request(url, headers={"User-Agent": "Alfred-Founder-OS/1.0 (you@example.com)"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def clean_text(value):
    value = html.unescape(value or "")
    return " ".join(value.replace("\n", " ").split())


def child_text(element, name):
    child = element.find(name)
    if child is not None and child.text:
        return clean_text(child.text)
    for candidate in element:
        if candidate.tag.endswith(name) and candidate.text:
            return clean_text(candidate.text)
    return ""


def _atom_entries(root, source, lane, limit):
    """Reddit + Substack serve Atom feeds: <entry><title/><link href=…/>."""
    ns = {"a": "http://www.w3.org/2005/Atom"}
    items = []
    for entry in root.findall(".//a:entry", ns)[:limit]:
        title = clean_text(entry.findtext("a:title", default="", namespaces=ns))
        link_el = entry.find("a:link", ns)
        link = link_el.get("href", "") if link_el is not None else ""
        summary = clean_text(entry.findtext("a:summary", default="", namespaces=ns))[:300]
        if title:
            items.append({"title": title, "link": link, "description": summary,
                          "source": source, "lane": lane})
    return items


def parse_rss_items(xml_text, source, lane="world", limit=6):
    root = ET.fromstring(xml_text)
    if root.tag.endswith("feed"):  # Atom (Reddit, Substack)
        return _atom_entries(root, source, lane, limit)
    items = []
    for item in root.findall(".//item")[:limit]:
        title = child_text(item, "title")
        link = child_text(item, "link")
        description = child_text(item, "description")
        if title:
            items.append(
                {
                    "title": title,
                    "link": link,
                    "description": description,
                    "source": source,
                    "lane": lane,
                }
            )
    return items


def score_item(item):
    haystack = f"{item.get('title', '')} {item.get('description', '')}".lower()
    score = 0
    for keyword in SIGNAL_KEYWORDS:
        if keyword in haystack:
            score += 2
    lane_bonus = {"ai-tech": 3, "markets": 3, "gov": 3, "crypto": 2, "world": 1,
                  "geopolitics": 2, "social": 2, "traders": 3, "substack": 2}
    return score + lane_bonus.get(item.get("lane"), 0)


def fetch_news_items(sources=None, per_source=5):
    sources = sources or NEWS_SOURCES
    items = []
    errors = []
    for source in sources:
        try:
            xml_text = fetch_text(source["url"])
            items.extend(parse_rss_items(xml_text, source["name"], source.get("lane", "world"), per_source))
        except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError) as exc:
            errors.append(f"{source['name']}: {exc}")
    items.sort(key=score_item, reverse=True)
    return items, errors


def format_news_items(items, limit=7):
    if not items:
        return "No news items available right now. Check source connectivity."
    lines = []
    for item in items[:limit]:
        lane = item.get("lane", "world")
        severity = "yellow" if lane in {"markets", "crypto"} else "blue"
        lines.append(
            format_news_signal(
                {
                    "title": item["title"],
                    "url": item.get("link"),
                    "source": item.get("source"),
                    "signal_type": lane,
                    "severity": severity,
                }
            )
        )
    return "\n".join(lines)


def portfolio_hits(items, holdings=None):
    """Headlines that mention one of Gav's holdings → [{item, sym}], newest-first
    as supplied. A direct hit on a position is the highest-signal news there is."""
    holdings = holdings if holdings is not None else portfolio.all_holdings()
    syms = [h["sym"] for h in holdings]
    hits = []
    seen = set()
    for item in items or []:
        haystack = f"{item.get('title', '')} {item.get('description', '')}"
        for sym in syms:
            if _holding_match(sym, haystack):
                key = (sym, item.get("title", ""))
                if key not in seen:
                    seen.add(key)
                    hits.append({"item": item, "sym": sym})
                break
    return hits


def portfolio_hits_field(items, limit=5):
    """Discord embed field of portfolio-relevant headlines with direct links."""
    hits = portfolio_hits(items)[:limit]
    if not hits:
        return None
    lines = []
    for h in hits:
        it = h["item"]
        title = it.get("title", "")[:110]
        link = it.get("link")
        line = f"🎯 **{h['sym']}** — [{title}]({link})" if link else f"🎯 **{h['sym']}** — {title}"
        lines.append(line)
    return {"name": "🎯 Hits your portfolio", "value": "\n".join(lines)[:1024], "inline": False}


def build_news_brief_text(items=None, errors=None):
    if items is None:
        items, errors = fetch_news_items()
    errors = errors or []
    parts = [
        f"Signal Brief - {date.today().isoformat()}",
        "",
        format_news_items(items),
        "",
        "Alfred read:",
        "Watch for AI/automation, markets, crypto, local opportunity, and anything that changes execution priorities.",
    ]
    if errors:
        parts.extend(["", "Source notes:", "\n".join(f"- {error}" for error in errors[:3])])
    return "\n".join(parts)


def news_brief_embed(items=None, errors=None):
    if items is None:
        items, errors = fetch_news_items()
    hits = portfolio_hits_field(items)
    return embed(
        title="🌎 SIGNAL BRIEF",
        description=build_news_brief_text(items=items, errors=errors)[:3900],
        color=0x2F80ED,
        fields=[hits] if hits else None,
        footer="Limitless · Alfred · world/news signal",
        timestamp=True,
    )
