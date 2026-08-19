"""Live portfolio tracker for Founder OS.

Fetches live quotes from Yahoo Finance (stdlib only, no API key) for Gav's
holdings in portfolio.json, and formats a bold, spread-out, color-marked
section for the market brief. Also pulls fresh news per holding.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
PORTFOLIO_FILE = HERE / "portfolio.json"

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1d&interval=1d"
SERIES_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={range}&interval={interval}"
NEWS_URL = "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
UA = {"User-Agent": "Mozilla/5.0 (Alfred-Founder-OS)"}


# ── holdings ──

def load_portfolio():
    try:
        data = json.loads(PORTFOLIO_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"crypto": [], "stocks": []}
    return {"crypto": data.get("crypto", []), "stocks": data.get("stocks", [])}


def all_holdings():
    p = load_portfolio()
    return list(p["crypto"]) + list(p["stocks"])


# ── live quotes ──

def fetch_quote(yf_symbol):
    """Return {price, prev_close, pct} or None on failure."""
    url = CHART_URL.format(sym=urllib.parse.quote(yf_symbol))
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        meta = data["chart"]["result"][0]["meta"]
        price = meta.get("regularMarketPrice")
        prev = meta.get("chartPreviousClose") or meta.get("previousClose")
        if price is None:
            return None
        pct = ((price - prev) / prev * 100) if prev else 0.0
        return {"price": float(price), "prev_close": float(prev or price), "pct": pct}
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, OSError):
        return None


def fetch_series(yf_symbol, range="1mo", interval="1d"):
    """Return a list of closing prices (oldest→newest) for sparklines, or []."""
    url = SERIES_URL.format(sym=urllib.parse.quote(yf_symbol), range=range, interval=interval)
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        result = data["chart"]["result"][0]
        closes = result["indicators"]["quote"][0]["close"]
        return [float(c) for c in closes if c is not None]
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, OSError, TypeError):
        return []


def fetch_all_quotes(holdings=None):
    holdings = holdings if holdings is not None else all_holdings()
    out = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = pool.map(lambda h: (h["sym"], fetch_quote(h["yf"])), holdings)
        for sym, quote in results:
            out[sym] = quote
    return out


# ── formatting ──

def _marker(pct):
    if pct is None:
        return "⚪"
    if pct >= 2:
        return "🟢"
    if pct > 0:
        return "🟩"
    if pct <= -2:
        return "🔴"
    if pct < 0:
        return "🟥"
    return "⚪"


def _money(value):
    if value is None:
        return "—"
    if value >= 1000:
        return f"${value:,.2f}"
    return f"${value:,.2f}"


def _pct(pct):
    if pct is None:
        return "  n/a "
    return f"{pct:+.2f}%"


def format_holding_line(h, quote):
    """One bold, spread-out line: 🟢 **NVDA**  ·  **$205.42**  ·  `+0.27%`  ·  1.52 sh → $312.24"""
    sym = h["sym"]
    if not quote:
        return f"⚪ **{sym}**  ·  *price unavailable*"
    price = quote["price"]
    pct = quote["pct"]
    qty = h.get("qty") or 0
    value = price * qty
    line = f"{_marker(pct)}  **{sym}**  ·  **{_money(price)}**  ·  `{_pct(pct)}`"
    if qty:
        line += f"  ·  {qty:g} sh → **{_money(value)}**"
    return line


def build_portfolio_section(quotes=None):
    """Full portfolio block for the market brief: crypto + stocks + total."""
    p = load_portfolio()
    quotes = quotes if quotes is not None else fetch_all_quotes()

    total, day_change = 0.0, 0.0
    lines = []

    def section(title, holdings):
        nonlocal total, day_change
        if not holdings:
            return
        lines.append(f"__**{title}**__")
        # sort by current value desc (biggest positions first)
        def val(h):
            q = quotes.get(h["sym"])
            return (q["price"] * (h.get("qty") or 0)) if q else -1
        for h in sorted(holdings, key=val, reverse=True):
            q = quotes.get(h["sym"])
            lines.append(format_holding_line(h, q))
            if q and h.get("qty"):
                value = q["price"] * h["qty"]
                total += value
                prev_value = q["prev_close"] * h["qty"]
                day_change += value - prev_value
        lines.append("")

    section("Crypto", p["crypto"])
    section("Stocks", p["stocks"])

    pct_day = (day_change / (total - day_change) * 100) if (total - day_change) else 0.0
    header = (f"💼  **Portfolio**   **{_money(total)}**   "
              f"{_marker(pct_day)} `{day_change:+,.2f}`  (`{pct_day:+.2f}%` today)")
    return header + "\n\n" + "\n".join(lines).rstrip()


# ── per-holding news ──

def fetch_holding_news(symbol, name_hint="stock"):
    q = urllib.parse.quote(f"{symbol} {name_hint}")
    url = NEWS_URL.format(q=q)
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=12) as resp:
            root = ET.fromstring(resp.read().decode("utf-8", errors="replace"))
        item = root.find(".//item")
        if item is None:
            return None
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        return {"symbol": symbol, "title": title, "link": link}
    except Exception:
        return None


def build_portfolio_news(top_symbols, limit=5):
    """Headlines for the given symbols (e.g. biggest movers/holdings)."""
    syms = top_symbols[:limit]
    lines = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for news in pool.map(lambda s: fetch_holding_news(s), syms):
            if news and news["title"]:
                title = news["title"]
                lines.append(f"• **{news['symbol']}** — [{title[:110]}]({news['link']})")
    return "\n".join(lines) if lines else "No fresh portfolio headlines right now."


# urllib.parse import placed late to keep top clean
import urllib.parse  # noqa: E402
