"""Geopolitics layer for the Limitless brief.

Gav wants the kind of read his worldmonitor.app map gives him — conflicts, sanctions,
nuclear, energy chokepoints — folded into the market brief. worldmonitor.app has no
public API, so we:

  • keep a deep-link button straight to Gav's saved map view, and
  • replicate its key layers as live headline signals via Google News RSS buckets
    (reliable, same source the portfolio news uses), with GDELT as a best-effort bonus.

Public API:
    WORLDMONITOR_URL                      -> deep-link for the button
    build_geopolitics(per_bucket=1)       -> {"field": embed-field, "items": [...]}
"""

import sys

import news_brief

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Gav's saved worldmonitor.app view (global, 7d, all layers).
WORLDMONITOR_URL = (
    "https://www.worldmonitor.app/?lat=20.0000&lon=0.0000&zoom=1.00&view=global"
    "&timeRange=7d&layers=conflicts%2Cbases%2Chotspots%2Cnuclear%2Csanctions"
    "%2Cweather%2Ceconomic%2Cwaterways%2Coutages%2Cmilitary%2Cnatural%2CiranAttacks"
)

GOOGLE_NEWS = "https://news.google.com/rss/search?q={q}+when:2d&hl=en-US&gl=US&ceid=US:en"

# Each bucket mirrors a worldmonitor layer.
GEO_BUCKETS = [
    ("⚔️ Conflicts", "war OR military strike OR offensive OR ceasefire"),
    ("☢️ Nuclear", "nuclear weapons OR nuclear program OR enrichment"),
    ("🛑 Sanctions", "sanctions OR export controls"),
    ("🛢️ Energy / Chokepoints", "oil supply OR strait of hormuz OR OPEC OR pipeline"),
]


def _top_for(query):
    url = GOOGLE_NEWS.format(q=query.replace(" ", "+"))
    try:
        xml = news_brief.fetch_text(url, timeout=15)
        items = news_brief.parse_rss_items(xml, "Google News", "geopolitics", limit=2)
        return items
    except Exception:
        return []


def build_geopolitics(per_bucket=1):
    """Return an embed field of geopolitical signals + the raw items."""
    lines, items = [], []
    for label, query in GEO_BUCKETS:
        hits = _top_for(query)[:per_bucket]
        if not hits:
            lines.append(f"{label} · *quiet / no fresh signal*")
            continue
        for it in hits:
            title = it["title"][:100]
            lines.append(f"{label} · [{title}]({it['link']})")
            items.append(it)
    lines.append(f"\n🗺️ **[Open the live World Monitor map]({WORLDMONITOR_URL})** — conflicts · nuclear · sanctions · waterways")
    field = {"name": "🌍 Geopolitics", "value": "\n".join(lines)[:1024], "inline": False}
    return {"field": field, "items": items}


if __name__ == "__main__":
    g = build_geopolitics()
    print(g["field"]["value"])
