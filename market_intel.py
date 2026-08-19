"""Offline market/news/IPO signal formatting for Founder OS Discord.

This module intentionally does not fetch market data. It turns caller-provided
signals into Discord-friendly text or embed payloads so the bot can plug in any
future data source without coupling tests to credentials or the network.
"""

from dataclasses import dataclass
from datetime import date
from urllib.parse import quote


PRIORITY_EMOJI = {
    "critical": "🔴",
    "red": "🔴",
    "high": "🔴",
    "warning": "🟡",
    "yellow": "🟡",
    "medium": "🟡",
    "positive": "🟢",
    "green": "🟢",
    "low": "🟢",
    "info": "🔵",
    "blue": "🔵",
    "macro": "🔵",
    "market": "🟡",
    "ipo": "🔵",
    "news": "🔵",
}


DEFAULT_WATCHLIST_SIGNALS = [
    {"symbol": "QQQ", "name": "Nasdaq", "signal": "AI/growth pulse", "severity": "blue"},
    {"symbol": "SPY", "name": "S&P 500", "signal": "broad risk-on/risk-off", "severity": "blue"},
    {"symbol": "BTC-USD", "name": "Bitcoin", "signal": "crypto liquidity", "severity": "yellow"},
    {"symbol": "NVDA", "name": "Nvidia", "signal": "AI/semis leader", "severity": "green"},
    {"symbol": "AMD", "name": "AMD", "signal": "semis watch", "severity": "yellow"},
    {"symbol": "URA", "name": "Uranium/nuclear basket", "signal": "nuclear energy proxy", "severity": "yellow"},
    {"symbol": "XLE", "name": "Energy basket", "signal": "oil/energy proxy", "severity": "blue"},
    {"symbol": "ITA", "name": "Defense/aerospace basket", "signal": "defense proxy", "severity": "blue"},
]


@dataclass(frozen=True)
class IPOWatchItem:
    name: str
    status: str
    ticker: str = ""
    priority: str = "blue"
    thesis: str = ""
    source_url: str = ""


DEFAULT_IPO_WATCHLIST = [
    IPOWatchItem(
        name="SpaceX / Starlink",
        status="private",
        priority="blue",
        thesis="Track tender offers, Starlink spinout chatter, and regulatory signals.",
    ),
    IPOWatchItem(
        name="Stripe",
        status="rumored IPO",
        priority="yellow",
        thesis="Watch fintech multiples, hiring, and banker/reporting signals.",
    ),
    IPOWatchItem(
        name="Databricks",
        status="rumored IPO",
        priority="yellow",
        thesis="AI/data infra read-through for private SaaS valuations.",
    ),
]


def priority_emoji(value=None, fallback="blue"):
    key = str(value or fallback).strip().lower()
    return PRIORITY_EMOJI.get(key, PRIORITY_EMOJI[fallback])


def normalize_symbol(symbol):
    return str(symbol or "").strip().upper().replace("$", "")


def ticker_url(symbol):
    symbol = normalize_symbol(symbol)
    if not symbol:
        return ""
    return f"https://finance.yahoo.com/quote/{quote(symbol, safe='.-=^')}"


def ticker_link(symbol):
    symbol = normalize_symbol(symbol)
    if not symbol:
        return "no public ticker"
    return f"[{symbol}]({ticker_url(symbol)})"


def _dict_get(item, key, default=""):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _parts(*values):
    return " · ".join(str(value).strip() for value in values if str(value or "").strip())


def format_watchlist_signal(signal):
    symbol = _dict_get(signal, "symbol")
    name = _dict_get(signal, "name")
    title = _dict_get(signal, "signal") or _dict_get(signal, "title") or "watch"
    severity = _dict_get(signal, "severity") or _dict_get(signal, "priority")
    note = _dict_get(signal, "note") or _dict_get(signal, "why")
    link = ticker_link(symbol) if symbol else str(name or "Watch item")
    label = _parts(link, name if symbol and name else "", title)
    suffix = f" - {note}" if note else ""
    return f"{priority_emoji(severity)} {label}{suffix}"


def format_ipo_watch_item(item):
    name = _dict_get(item, "name", "Unnamed")
    status = _dict_get(item, "status", "watching")
    ticker = _dict_get(item, "ticker")
    priority = _dict_get(item, "priority") or _dict_get(item, "severity")
    thesis = _dict_get(item, "thesis") or _dict_get(item, "note")
    source_url = _dict_get(item, "source_url") or _dict_get(item, "url")
    ticker_text = ticker_link(ticker) if ticker else "no public ticker"
    base = f"{priority_emoji(priority)} {name} · {status} · {ticker_text}"
    if thesis:
        base = f"{base} - {thesis}"
    if source_url:
        base = f"{base}\n  {source_url}"
    return base


def format_news_signal(item):
    title = _dict_get(item, "title", "Untitled signal")
    url = _dict_get(item, "url") or _dict_get(item, "link")
    source = _dict_get(item, "source")
    signal_type = _dict_get(item, "signal_type") or _dict_get(item, "lane") or "news"
    severity = _dict_get(item, "severity") or signal_type
    why = _dict_get(item, "why") or _dict_get(item, "note")
    title_text = f"[{title}]({url})" if url else str(title)
    line = f"{priority_emoji(severity)} [{signal_type}] {title_text}"
    if source:
        line = f"{line} ({source})"
    if why:
        line = f"{line} - {why}"
    return line


def format_watchlist(watchlist=None, limit=8):
    items = list(DEFAULT_WATCHLIST_SIGNALS if watchlist is None else watchlist)
    if not items:
        return "No watchlist signals configured."
    return "\n".join(format_watchlist_signal(item) for item in items[:limit])


def format_ipo_watchlist(items=None, limit=8):
    items = list(items or DEFAULT_IPO_WATCHLIST)
    return "\n".join(format_ipo_watch_item(item) for item in items[:limit])


def format_news_signals(items=None, limit=8):
    items = list(items or [])
    if not items:
        return "No news signals provided."
    return "\n".join(format_news_signal(item) for item in items[:limit])


def build_market_intel_text(watchlist=None, ipo_watchlist=None, news=None):
    sections = [
        f"Market Intel - {date.today().isoformat()}",
        "",
        "Watchlist:",
        format_watchlist(watchlist),
        "",
        "IPO Watch:",
        format_ipo_watchlist(ipo_watchlist),
        "",
        "News Signals:",
        format_news_signals(news),
    ]
    return "\n".join(sections)


def build_market_intel_embed(watchlist=None, ipo_watchlist=None, news=None):
    return {
        "title": "📈 MARKET INTEL",
        "description": f"Founder OS signal layer · {date.today().isoformat()}",
        "color": 0x2F80ED,
        "fields": [
            {"name": "Watchlist", "value": format_watchlist(watchlist)[:1024], "inline": False},
            {"name": "IPO Watch", "value": format_ipo_watchlist(ipo_watchlist)[:1024], "inline": False},
            {"name": "News Signals", "value": format_news_signals(news)[:1024], "inline": False},
        ],
        "footer": {"text": "Limitless · Alfred · market/news/IPO signals"},
    }
