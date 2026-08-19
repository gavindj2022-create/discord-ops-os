"""Portfolio Tree — Gav's holdings branched into related tickers.

There is no Robinhood API, so the "news correlated to my stocks" need is met by a
manual tree: CORE holdings (the real positions in portfolio.json) branch out into
suppliers, customers, competitors, same-theme names, and ETF proxies (configured
in portfolio_tree.json). Alfred fetches a live quote for every node, a sparkline
for each core holding, and correlated headlines — so a move in NVDA shows TSM/AMD/
SMH right next to it, and a theme's news sits under the whole branch.

Visual-first: emoji status markers, an indented tree, a sparkline image per core,
and an allocation bar of position sizes. Reuses portfolio.py for all market data.

Public API:
    build_tree(news=True, news_scope="core") -> list[CoreNode dicts]
    compact_tree_text(tree)   -> str  (for the market-brief page)
    full_tree_text(tree)      -> list[str]  (chunked, for /tree)
    theme_pulse(tree)         -> list[(theme, avg_pct, emoji)]
    allocation_nodes(tree)    -> list[{name,value,color}]  (for charts.allocation)
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import charts
import portfolio

HERE = Path(__file__).parent
CONFIG_FILE = HERE / "portfolio_tree.json"

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# ── config ──

def load_config():
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"theme_of": {}, "branches": {}}


def _yf(entry):
    """Yahoo symbol for a core/branch entry (defaults to its display sym)."""
    return entry.get("yf") or entry["sym"]


# ── quotes (one batched fetch for the whole tree) ──

def _unique_holdings(config, core):
    seen = {}
    for h in core:
        seen[h["sym"]] = {"sym": h["sym"], "yf": _yf(h)}
    for branches in config.get("branches", {}).values():
        for b in branches:
            seen.setdefault(b["sym"], {"sym": b["sym"], "yf": _yf(b)})
    return list(seen.values())


def fetch_quotes_map(config=None, core=None):
    config = config or load_config()
    core = core if core is not None else portfolio.all_holdings()
    holdings = _unique_holdings(config, core)
    return portfolio.fetch_all_quotes(holdings)  # keyed by sym


# ── formatting helpers ──

def _pct(quote):
    return quote["pct"] if quote else None


def _line(sym, quote, suffix=""):
    marker = portfolio._marker(_pct(quote))
    if not quote:
        return f"{marker} **{sym}** · *n/a*"
    price = portfolio._money(quote["price"])
    pct = portfolio._pct(quote["pct"])
    base = f"{marker} **{sym}** · {price} · `{pct}`"
    return base + (f" · {suffix}" if suffix else "")


def _headline(sym):
    news = portfolio.fetch_holding_news(sym)
    if news and news.get("title"):
        return f"[{news['title'][:90]}]({news['link']})"
    return ""


# ── tree build ──

def build_tree(news=True, news_scope="core"):
    """Return one entry per core holding with its branches resolved.

    news_scope: "core" = headline per core holding (fast, for the brief),
                "all"  = headline per branch node too (for the /tree drilldown).
    """
    config = load_config()
    core = portfolio.all_holdings()
    quotes = fetch_quotes_map(config, core)
    theme_of = config.get("theme_of", {})
    branches_cfg = config.get("branches", {})

    # headlines (parallel) for the symbols we want news on
    headline_syms = [h["sym"] for h in core]
    if news_scope == "all":
        for branches in branches_cfg.values():
            headline_syms += [b["sym"] for b in branches]
    headlines = {}
    if news:
        uniq = list(dict.fromkeys(headline_syms))
        with ThreadPoolExecutor(max_workers=8) as pool:
            for sym, hl in zip(uniq, pool.map(_headline, uniq)):
                headlines[sym] = hl

    tree = []
    for h in core:
        sym = h["sym"]
        q = quotes.get(sym)
        qty = h.get("qty") or 0
        value = (q["price"] * qty) if (q and qty) else 0.0
        spark = portfolio.fetch_series(_yf(h)) if news else []
        node = {
            "sym": sym,
            "theme": theme_of.get(sym, "—"),
            "quote": q,
            "qty": qty,
            "value": value,
            "spark_url": charts.sparkline(spark) if spark else "",
            "headline": headlines.get(sym, ""),
            "branches": [],
        }
        for b in branches_cfg.get(sym, []):
            bq = quotes.get(b["sym"])
            node["branches"].append({
                "rel": b.get("rel", "🧩"),
                "sym": b["sym"],
                "note": b.get("note", ""),
                "quote": bq,
                "headline": headlines.get(b["sym"], "") if news_scope == "all" else "",
            })
        tree.append(node)
    return tree


# ── renderers ──

def compact_tree_text(tree, max_branches=3):
    """Tight tree for the brief page (stays under the 4096 desc limit)."""
    lines = []
    for node in tree:
        qty = node["qty"]
        suffix = f"{qty:g} sh → **{portfolio._money(node['value'])}**" if qty else node["theme"]
        lines.append(_line(node["sym"], node["quote"], suffix))
        # show the biggest-moving branches first
        ranked = sorted(
            node["branches"],
            key=lambda b: abs(b["quote"]["pct"]) if b["quote"] else -1,
            reverse=True,
        )
        for b in ranked[:max_branches]:
            mk = portfolio._marker(_pct(b["quote"]))
            pct = portfolio._pct(b["quote"]["pct"]) if b["quote"] else " n/a "
            lines.append(f"  {b['rel']} {mk} **{b['sym']}** `{pct}` · {b['note']}")
        if node["headline"]:
            lines.append(f"  📰 {node['headline']}")
        lines.append("")
    return "\n".join(lines).rstrip()


def full_tree_text(tree, chunk_limit=1800):
    """Full tree (every branch), chunked into <=chunk_limit blocks for /tree."""
    blocks, cur = [], []
    size = 0

    def flush():
        nonlocal cur, size
        if cur:
            blocks.append("\n".join(cur).rstrip())
            cur, size = [], 0

    for node in tree:
        seg = [f"__**{node['sym']}**__  ·  {node['theme']}", _line(node["sym"], node["quote"])]
        for b in node["branches"]:
            mk = portfolio._marker(_pct(b["quote"]))
            pct = portfolio._pct(b["quote"]["pct"]) if b["quote"] else " n/a "
            seg.append(f"  {b['rel']} {mk} **{b['sym']}** `{pct}` · {b['note']}")
        if node["headline"]:
            seg.append(f"  📰 {node['headline']}")
        seg.append("")
        seg_text = "\n".join(seg)
        if size + len(seg_text) > chunk_limit:
            flush()
        cur.append(seg_text)
        size += len(seg_text)
    flush()
    return blocks


def theme_pulse(tree):
    """Average % move per theme (the whole branch, core + branches)."""
    buckets = {}
    for node in tree:
        theme = node["theme"]
        pcts = []
        if node["quote"]:
            pcts.append(node["quote"]["pct"])
        for b in node["branches"]:
            if b["quote"]:
                pcts.append(b["quote"]["pct"])
        if pcts:
            buckets.setdefault(theme, []).extend(pcts)
    out = []
    for theme, pcts in buckets.items():
        avg = sum(pcts) / len(pcts)
        out.append((theme, avg, portfolio._marker(avg)))
    out.sort(key=lambda t: t[1], reverse=True)
    return out


def theme_pulse_text(tree):
    rows = theme_pulse(tree)
    if not rows:
        return "No theme data."
    return "\n".join(f"{emoji} **{theme}** · `{avg:+.2f}%`" for theme, avg, emoji in rows)


def allocation_nodes(tree):
    """Position sizes for charts.allocation (core holdings with a $ value)."""
    nodes = []
    for node in tree:
        if node["value"] > 0:
            pct = node["quote"]["pct"] if node["quote"] else 0
            color = charts.GREEN if pct >= 0 else charts.RED
            nodes.append({"name": node["sym"], "value": round(node["value"], 2), "color": color})
    return nodes


if __name__ == "__main__":
    t = build_tree(news=True, news_scope="core")
    print(compact_tree_text(t))
    print("\n— THEME PULSE —")
    print(theme_pulse_text(t))
    print("\n— ALLOCATION NODES —")
    print(allocation_nodes(t))
