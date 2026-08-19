"""High-impact economic-event radar (ForexFactory feed) for Founder OS.

Gav wants (a) a heads-up the morning a Fed meeting / big print lands, with a live
link + time, and (b) an @here ping to his phone the moment it goes off. Source is
ForexFactory's public calendar JSON (no key):

  https://nfs.faireconomy.media/ff_calendar_thisweek.json
  https://nfs.faireconomy.media/ff_calendar_nextweek.json

Each event: {title, country, date(ISO+offset), impact, forecast, previous}.
We keep the ones that move US markets and Gav's book — High-impact USD prints
(FOMC, CPI, PCE, NFP, GDP…) plus a short global watchlist (BOJ/ECB/China/OPEC)
that spills into US risk. Times are shown in Central (Gav is in Peoria, IL).

All times are timezone-aware; the feed is US Eastern, and Central = Eastern − 1h
(both observe DST together), so we derive Central from the feed's own offset and
never need a tz database.
"""

import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

from discord_lib import embed

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FEEDS = [
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "https://nfs.faireconomy.media/ff_calendar_nextweek.json",
]
UA = {"User-Agent": "Alfred-Founder-OS/1.0 (you@example.com)"}

# Fed / FOMC events — the headline act.
FED_KEYS = ("fomc", "federal funds rate", "fed chair", "fed interest rate",
            "fed monetary", "powell", "federal reserve")

# Non-USD central-bank / macro events that still move US markets → worth a ping.
GLOBAL_WATCH = ("boj policy rate", "boj press", "ecb", "boe", "snb",
                "china gdp", "caixin", "opec")

# Live-stream / source links per category.
FED_LIVE = "https://www.federalreserve.gov/live-broadcast.htm"
FF_CALENDAR = "https://www.forexfactory.com/calendar"


# ── parsing ──

def fetch_raw(url):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return []


def _default_fetch():
    out = []
    for url in FEEDS:
        out.extend(fetch_raw(url))
    return out


def _parse_dt(value):
    """ISO 8601 w/ offset → aware datetime, or None."""
    try:
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def to_central(dt):
    """Convert an aware (US Eastern) datetime to US Central wall time."""
    if dt.tzinfo is None:
        return dt
    central = timezone(dt.utcoffset() - timedelta(hours=1))
    return dt.astimezone(central)


def parse_event(raw):
    dt = _parse_dt(raw.get("date"))
    if not raw.get("title") or dt is None:
        return None
    return {
        "title": raw.get("title", "").strip(),
        "country": (raw.get("country") or "").strip().upper(),
        "impact": (raw.get("impact") or "").strip(),
        "dt": dt,                       # aware, feed-local (Eastern)
        "forecast": (raw.get("forecast") or "").strip(),
        "previous": (raw.get("previous") or "").strip(),
    }


def all_events(fetch=None):
    fetch = fetch or _default_fetch
    parsed = [parse_event(r) for r in (fetch() or [])]
    events = [e for e in parsed if e]
    events.sort(key=lambda e: e["dt"])
    return events


# ── classification ──

def is_fed(ev):
    t = ev["title"].lower()
    return any(k in t for k in FED_KEYS)


def is_high_us(ev):
    return ev["impact"].lower() == "high" and ev["country"] == "USD"


def should_notify(ev):
    """Events worth a custom notification for Gav's US book."""
    if is_high_us(ev):
        return True
    t = ev["title"].lower()
    if ev["impact"].lower() in ("high", "medium") and any(k in t for k in GLOBAL_WATCH):
        return True
    return False


def live_link(ev):
    return FED_LIVE if is_fed(ev) else FF_CALENDAR


# ── time helpers ──

def _now(now=None):
    return now or datetime.now(timezone.utc)


def _fmt_time(dt):
    c = to_central(dt)
    hour = c.strftime("%I").lstrip("0") or "12"
    return f"{c.strftime('%a %b %d')} · {hour}:{c.strftime('%M %p')} CT"


def _when_word(ev, now=None):
    """TODAY / TOMORROW / in Nd, by Central calendar date."""
    days = (to_central(ev["dt"]).date() - to_central(_now(now)).date()).days
    if days <= 0:
        return "TODAY"
    if days == 1:
        return "TOMORROW"
    return f"in {days}d"


# ── selectors ──

def upcoming(events=None, now=None, days=8, predicate=should_notify):
    events = events if events is not None else all_events()
    now_dt = _now(now)
    horizon = now_dt + timedelta(days=days)
    return [e for e in events if predicate(e) and now_dt <= e["dt"].astimezone(timezone.utc) <= horizon]


def next_fed(events=None, now=None, count=4):
    events = events if events is not None else all_events()
    now_utc = _now(now)
    feds = [e for e in events if is_fed(e) and e["dt"].astimezone(timezone.utc) >= now_utc]
    return feds[:count]


def fed_tomorrow(events=None, now=None):
    return [e for e in next_fed(events, now, count=12) if _when_word(e, now) == "TOMORROW"]


def live_now(events=None, now=None, window_min=6):
    """Notify-worthy events firing within the next `window_min` minutes
    (or that just fired within that window). Used by the live @here ping."""
    events = events if events is not None else all_events()
    now_utc = _now(now)
    lo = now_utc - timedelta(minutes=window_min)
    hi = now_utc + timedelta(minutes=window_min)
    return [e for e in events if should_notify(e) and lo <= e["dt"].astimezone(timezone.utc) <= hi]


def event_id(ev):
    """Stable per-event id for fire-once state."""
    return f"{to_central(ev['dt']).date().isoformat()}|{ev['title']}"


# ── presentation ──

def format_event_line(ev, now=None):
    impact_dot = {"high": "🔴", "medium": "🟠", "low": "🟡"}.get(ev["impact"].lower(), "⚪")
    star = "🏦 " if is_fed(ev) else ""
    when = _when_word(ev, now)
    line = f"{impact_dot} {star}**{ev['title']}** · {_fmt_time(ev['dt'])} · *{when}*"
    extras = []
    if ev["forecast"]:
        extras.append(f"fc {ev['forecast']}")
    if ev["previous"]:
        extras.append(f"prev {ev['previous']}")
    if extras:
        line += f" · `{' / '.join(extras)}`"
    line += f" · [live ▶]({live_link(ev)})"
    return line


def agenda_embed(events=None, now=None, days=8):
    items = upcoming(events, now, days=days)
    if not items:
        body = "No high-impact US events on the radar this week. 🟢"
    else:
        body = "\n".join(format_event_line(e, now) for e in items[:12])
    feds = next_fed(events, now, count=1)
    title = "📅 HIGH-IMPACT EVENTS · this week"
    if feds and _when_word(feds[0], now) in ("TODAY", "TOMORROW"):
        title = f"📅 FED {_when_word(feds[0], now)} + high-impact events"
    return embed(
        title=title,
        description=body[:4000],
        color=0xE74C3C if feds and _when_word(feds[0], now) in ("TODAY", "TOMORROW") else 0x2F80ED,
        footer="Limitless · Alfred · ForexFactory high-impact · US/portfolio",
        timestamp=True,
    )


def fed_embed(events=None, now=None):
    feds = next_fed(events, now, count=5)
    if not feds:
        body = "No scheduled FOMC events in the current feed window."
    else:
        body = "\n".join(format_event_line(e, now) for e in feds)
        body += f"\n\n▶ **[Watch the Fed live broadcast]({FED_LIVE})** when it airs."
    return embed(
        title="🏦 FED MEETINGS · upcoming",
        description=body[:4000],
        color=0xD4AF37,
        footer="Limitless · Alfred · FOMC schedule + live link",
        timestamp=True,
    )


def live_alert_embed(ev, now=None):
    head = "🏦 FED MEETING LIVE" if is_fed(ev) else "🚨 HIGH-IMPACT EVENT"
    body = (f"**{ev['title']}** is going off now ({_fmt_time(ev['dt'])}).\n\n"
            f"▶ **[Watch / track it live]({live_link(ev)})**")
    extras = []
    if ev["forecast"]:
        extras.append(f"forecast **{ev['forecast']}**")
    if ev["previous"]:
        extras.append(f"previous **{ev['previous']}**")
    if extras:
        body += "\n" + " · ".join(extras)
    return embed(
        title=head,
        description=body,
        color=0xE74C3C,
        footer="Limitless · Alfred · live event alert",
        timestamp=True,
    )


if __name__ == "__main__":
    evs = all_events()
    print(f"{len(evs)} events parsed")
    for e in upcoming(evs)[:10]:
        print(format_event_line(e))
    print("\nNext Fed:")
    for e in next_fed(evs):
        print(" ", format_event_line(e))
