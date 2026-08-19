"""Page builders for the pro Market Brief.

Each function returns a Discord embed dict (via discord_lib.embed) for one page of
the brief. The bot's MarketBriefView pre-builds all pages once and flips between
them on button click (instant), and the /tree /macro /bubble /indicators /geo
slash commands reuse these same builders. Visual-first: every page carries a
QuickChart image (gauge / sparkline / allocation bar) on top of the emoji text.

Public API:
    build_all_pages() -> {"order": [...], "labels": {...}, "embeds": {key: embed}}
    overview_embed(), tree_embed(tree), macro_embed(), bubble_embed(),
    geo_embed(), news_embed()
"""

import sys

import ai_bubble
import ai_debate
import charts
import definitions
import geopolitics
import japan_monitor
import macro_indicators
import market_indicators
import portfolio
import portfolio_tree
from discord_lib import embed
from news_brief import news_brief_embed

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

GREEN = 0x27AE60
BLUE = 0x2F80ED
GOLD = 0xD4AF37
PURPLE = 0x9B51E0
RED = 0xE74C3C

INDICES = [
    ("S&P 500", "SPY"), ("Nasdaq 100", "QQQ"), ("Dow", "DIA"),
    ("Bitcoin", "BTC-USD"), ("VIX", "^VIX"), ("10Y", "^TNX"),
]

PAGE_ORDER = ["overview", "setups", "debate", "japan", "tree", "macro", "bubble", "geo", "news"]
PAGE_LABELS = {
    "overview": "🏁 Overview", "setups": "⚡ Setups", "debate": "⚖️ Boom/Bust",
    "japan": "💴 Japan", "tree": "🌳 Tree", "macro": "🏦 Macro",
    "bubble": "🫧 Bubble", "geo": "🌍 Geo", "news": "📰 News",
}

DASHBOARD_NOTE = "🖥️ Full one-page dashboard: latest HTML drop in this channel · vault `Dashboard/Market Dashboard.html`"


def dashboard_note():
    """Clickable permanent dashboard link once published; static note before."""
    try:
        import market_dashboard
        link = market_dashboard.stable_link()
        if link:
            return f"🖥️ **[Open the Market Dashboard]({link})** — one page, always current"
    except Exception:
        pass
    return DASHBOARD_NOTE


def _index_line(label, sym):
    q = portfolio.fetch_quote(sym)
    if not q:
        return f"⚪ **{label}** · n/a"
    fmt = "${:,.0f}" if q["price"] >= 1000 else "{:,.2f}"
    return f"{portfolio._marker(q['pct'])} **{label}** · {fmt.format(q['price'])} · `{q['pct']:+.2f}%`"


# ── pages ──

def overview_embed(tree=None):
    indices = "\n".join(_index_line(label, sym) for label, sym in INDICES)
    fg = market_indicators.fear_greed()
    movers_txt = "—"
    if tree:
        ranked = sorted(
            (n for n in tree if n["quote"]),
            key=lambda n: abs(n["quote"]["pct"]), reverse=True,
        )[:5]
        movers_txt = "\n".join(
            f"{portfolio._marker(n['quote']['pct'])} **{n['sym']}** `{n['quote']['pct']:+.2f}%`"
            for n in ranked
        ) or "—"
    return embed(
        title="📈 MARKET BRIEF · Overview",
        description=f"**Markets**\n{indices}\n\n{dashboard_note()}",
        color=GREEN,
        fields=[
            {"name": f"{fg['emoji']} Fear & Greed (stocks)",
             "value": f"**{fg['score']}** · {fg['rating']} ({fg['source']})", "inline": True},
            {"name": "🔥 Your Top Movers", "value": movers_txt, "inline": True},
            market_indicators.volatility_field(),
        ],
        image=market_indicators.fear_gauge_url(),
        footer="Limitless · Alfred · live markets · page 1/9",
        timestamp=True,
    )


def setups_embed():
    """Main tracker + live strategy states + recognized patterns + risk rules."""
    import patterns
    import trade_signals
    signals, states = trade_signals.scan_all()
    fields = [trade_signals.tracker_field(states)]
    if signals:
        body = "\n\n".join("\n".join(trade_signals.signal_lines(s)) for s in signals)
        fields.append({"name": "⚡ Signals live right now", "value": body[:1024], "inline": False})
    fields.append(patterns.patterns_field())
    fields.append({"name": "🛡️ Risk rules", "value": trade_signals.RISK_FOOTER, "inline": False})
    fields.append(definitions.glossary_field(definitions.SETUPS, name="ℹ️ What these mean"))
    return embed(
        title="⚡ SETUPS & SIGNALS",
        description=("Mean reversion on S&P/Nasdaq 15-minute candles · momentum breakouts on "
                     f"Bitcoin 1-hour · trend following on gold/oil.\n{dashboard_note()}"),
        color=0x22D3EE,
        fields=fields,
        footer="Limitless · Alfred · signals engine · page 2/9",
        timestamp=True,
    )


def debate_embed():
    """The two-sided AI Boom-vs-Crash thesis with a live tilt gauge."""
    s = ai_debate.debate_summary(include_headlines=True)
    net = s["tilt"]
    color = GREEN if net >= 15 else (RED if net <= -15 else GOLD)
    desc = (f"**Tilt: {s['emoji']} {net:+d}** · {s['label']}\n"
            f"⚡ **Swing factor:** {s['swing']}")
    return embed(
        title="⚖️ AI BOOM vs CRASH",
        description=desc,
        color=color,
        fields=[
            {"name": "🐂 Bull case", "value": ai_debate.case_text(s["factors"], "bull")[:1024], "inline": False},
            {"name": "🐻 Bear case", "value": ai_debate.case_text(s["factors"], "bear")[:1024], "inline": False},
            definitions.glossary_field(definitions.DEBATE, name="ℹ️ What these mean"),
        ],
        image=ai_debate.tilt_gauge_url(net),
        footer="Limitless · Alfred · boom/bust tilt · page 3/9",
        timestamp=True,
    )


def japan_embed():
    """Japan / carry-trade crash radar."""
    field, stress = japan_monitor.japan_field()
    score = stress.get("score")
    color = RED if (score is not None and score >= 60) else (GOLD if (score is not None and score >= 30) else GREEN)
    return embed(
        title="💴 JAPAN / CARRY RADAR",
        description="Yen-carry crash radar — USD/JPY, 10Y JGB, Nikkei, and the US-Japan rate spread. The Aug-2024 flash crash started here.",
        color=color,
        fields=[field, definitions.glossary_field(definitions.CARRY, name="ℹ️ What these mean")],
        image=japan_monitor.japan_sparkline_url() or None,
        footer="Limitless · Alfred · Japan carry · page 4/9",
        timestamp=True,
    )


def tree_embed(tree):
    body = portfolio_tree.compact_tree_text(tree)
    if len(body) > 4000:
        body = body[:3990].rstrip() + "\n…"
    alloc = charts.allocation(portfolio_tree.allocation_nodes(tree))
    return embed(
        title="🌳 PORTFOLIO TREE",
        description=body or "No holdings configured.",
        color=GOLD,
        fields=[
            {"name": "🧭 Theme Pulse", "value": portfolio_tree.theme_pulse_text(tree)[:1024], "inline": False},
            {"name": "🔑 Legend", "value": definitions.TREE_LEGEND, "inline": False},
        ],
        image=alloc or None,
        footer="Limitless · Alfred · holdings + branches · page 5/9",
        timestamp=True,
    )


def macro_embed():
    rows = macro_indicators.build_macro()
    body = "\n".join(r["text"] for r in rows)
    # show a sparkline for the first read that has one (usually Fed Funds / GDP)
    spark = next((r["spark"] for r in rows if r.get("spark")), None)
    return embed(
        title="🏦 MACRO DASHBOARD",
        description=body[:4000],
        color=BLUE,
        fields=[definitions.glossary_field(definitions.MACRO, name="ℹ️ What these mean")],
        image=spark or None,
        footer="Limitless · Alfred · FRED macro · page 6/9",
        timestamp=True,
    )


def bubble_embed():
    field, score = ai_bubble.bubble_field()
    return embed(
        title="🫧 AI BUBBLE WATCH",
        description=field["value"],
        color=RED if score >= 66 else (GOLD if score >= 40 else GREEN),
        fields=[definitions.glossary_field(definitions.BUBBLE, name="ℹ️ What these mean")],
        image=ai_bubble.gauge_url(score),
        footer="Limitless · Alfred · froth signals · page 7/9",
        timestamp=True,
    )


def indicators_embed():
    """Standalone indicators page (used by /indicators)."""
    fields, fg = market_indicators.indicator_fields()
    fields.append(market_indicators.volatility_field())
    fields.append(definitions.glossary_field(definitions.INDICATORS, name="ℹ️ What these mean"))
    return embed(
        title="📊 MARKET INDICATORS",
        description="Cross-asset gauges that move markets.",
        color=BLUE,
        fields=fields,
        image=market_indicators.fear_gauge_url(),
        footer="Limitless · Alfred · indicators",
        timestamp=True,
    )


def geo_embed():
    geo = geopolitics.build_geopolitics()
    return embed(
        title="🌍 GEOPOLITICS",
        description="Conflict · nuclear · sanctions · energy chokepoints — mirrors your World Monitor map.",
        color=PURPLE,
        fields=[geo["field"]],
        footer="Limitless · Alfred · geopolitics · page 8/9",
        timestamp=True,
    )


def news_embed():
    return news_brief_embed()


# ── assembly ──

def build_all_pages():
    """Blocking: build every page embed once for the paged view."""
    tree = portfolio_tree.build_tree(news=True, news_scope="core")
    embeds = {
        "overview": overview_embed(tree),
        "setups": setups_embed(),
        "debate": debate_embed(),
        "japan": japan_embed(),
        "tree": tree_embed(tree),
        "macro": macro_embed(),
        "bubble": bubble_embed(),
        "geo": geo_embed(),
        "news": news_embed(),
    }
    return {"order": PAGE_ORDER, "labels": PAGE_LABELS, "embeds": embeds}


if __name__ == "__main__":
    pages = build_all_pages()
    for key in pages["order"]:
        e = pages["embeds"][key]
        print(f"--- {pages['labels'][key]} ---")
        print(e.get("title"), "| image:", bool(e.get("image")))
