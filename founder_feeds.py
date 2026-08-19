"""Founder-only feed builders for the Limitless Discord server."""

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discord_lib import embed, load_json, post_webhook, syslog
from founder_actions import make_reminder
from market_intel import build_market_intel_text
from news_brief import news_brief_embed
import portfolio


VAULT = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain")
WORK_OS_STATE = VAULT / "Work_OS" / "rpg_state.live.json"
PROJECT_INDEX = VAULT / "Projects" / "_command_center_project_index.json"
REMINDERS = VAULT / "Reminders.md"
OLIVIA_STATUS = VAULT / "OLIVIA_STATUS.json"
TRADING_HUB = VAULT / "Trading" / "000 - Trading Hub.md"
STOCKS_NOTE = VAULT / "Trading" / "Stocks and Investment.md"
FEAR_INDEX = VAULT / "ALFRED" / "Fear_Index.md"

THUMBNAILS = {
    "brief": "https://images.unsplash.com/photo-1497366754035-f200968a6e72?auto=format&fit=crop&w=300&q=80",
    "market": "https://images.unsplash.com/photo-1520607162513-77705c0f0d4a?auto=format&fit=crop&w=300&q=80",
}


def read_json(path, default=None):
    if default is None:
        default = {}
    try:
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def read_text(path, default=""):
    try:
        if not path.exists():
            return default
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return default


def trim(text, limit=1800):
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def open_reminders(limit=5):
    text = read_text(REMINDERS)
    items = re.findall(r"^- \[ \] (.+)$", text, re.M)
    clean = [re.sub(r"\s*\(added [^)]*\)\s*$", "", item).strip() for item in items]
    return clean[:limit]


def work_os_state():
    return read_json(WORK_OS_STATE, {})


def active_projects(limit=5):
    state = work_os_state()
    projects = state.get("projects") or []
    if not projects:
        projects = read_json(PROJECT_INDEX, {}).get("projects", [])
    visible = [
        project
        for project in projects
        if project.get("status") in {"active", "blocked", "early", "todo"}
    ]
    visible.sort(key=lambda project: (project.get("status") == "blocked", project.get("progress", 0)), reverse=True)
    return visible[:limit]


def open_tasks(limit=5):
    tasks = work_os_state().get("tasks") or []
    visible = [
        task
        for task in tasks
        if task.get("status") in {"active", "blocked", "todo"} and not task.get("shipped")
    ]
    priority = {"boss": 0, "high": 1, "medium": 2, "low": 3}
    visible.sort(key=lambda task: (priority.get(task.get("priority"), 9), task.get("deadline") or "9999"))
    return visible[:limit]


def olivia_summary():
    status = read_json(OLIVIA_STATUS, {})
    if not status:
        return "Olivia status unavailable."
    system = status.get("system", "unknown")
    update = status.get("last_update_human") or status.get("last_query") or "No recent update."
    active = status.get("active_projects") or []
    active_line = active[0].get("name") if active and isinstance(active[0], dict) else "none"
    return f"Olivia: {system}. Last: {update}. Active: {active_line}."


def project_status_text(limit=8):
    projects = active_projects(limit)
    if not projects:
        return "No active projects found."
    lines = []
    for project in projects:
        status = project.get("status", "unknown")
        progress = project.get("progress", 0)
        name = project.get("name", "Unnamed project")
        note = project.get("notes") or project.get("pitch") or ""
        lines.append(f"- {name}: {status}, {progress}% - {trim(note, 90)}")
    return "\n".join(lines)


def task_status_text(limit=6):
    tasks = open_tasks(limit)
    if not tasks:
        return "No open Work OS tasks found."
    lines = []
    for task in tasks:
        title = task.get("title", "Untitled task")
        priority = task.get("priority", "normal")
        status = task.get("status", "todo")
        deadline = task.get("deadline") or "no deadline"
        blocker = f" Blocker: {task['blocker']}" if task.get("blocker") else ""
        lines.append(f"- {title}: {priority}/{status}, due {deadline}.{blocker}")
    return "\n".join(lines)


TILT_EXPLAIN = {
    "🟢": "risk-on: the weight of evidence favors the AI boom continuing",
    "🟡": "mixed tape: bull and bear evidence roughly balanced — trade smaller",
    "🟠": "defensive: crash-side evidence is winning — protect gains",
    "🔴": "risk-off: multiple crash signals firing together — capital preservation mode",
}


def markets_pulse_lines():
    """AI Boom-vs-Crash verdict (with plain-English read), froth, tracker states,
    and a couple of portfolio headlines. Best-effort: any failure degrades to a
    neutral line, never raises."""
    lines = []
    try:
        import ai_debate
        s = ai_debate.debate_summary(include_headlines=False)
        lines.extend(ai_debate.mini_section_lines(s))
        lines.append(f"↳ *What {s['tilt']:+d} means:* {TILT_EXPLAIN.get(s['emoji'], 'balanced')}"
                     " — full bull/bear breakdown on the ⚖️ page of `/marketbrief`.")
    except Exception:
        lines.append("⚖️ AI Boom vs Crash: signal unavailable")
    try:
        import ai_bubble
        score, label, _ = ai_bubble.froth_score()
        lines.append(f"🫧 Froth {score}/100 · {label}")
    except Exception:
        pass
    try:
        import trade_signals
        _, states = trade_signals.scan_all()
        lines.append("")
        lines.extend(trade_signals.tracker_lines(states))
    except Exception:
        pass
    try:
        import news_brief
        items, _ = news_brief.fetch_news_items()
        hits = news_brief.portfolio_hits(items)[:2]
        for h in hits:
            it = h["item"]
            title = (it.get("title") or "")[:90]
            link = it.get("link")
            lines.append(f"🎯 {h['sym']}: [{title}]({link})" if link else f"🎯 {h['sym']}: {title}")
    except Exception:
        pass
    return lines


def build_personal_brief_text():
    reminders = open_reminders()
    reminder_text = "\n".join(f"- {item}" for item in reminders) or "No open reminders found."
    parts = [
        f"Founder Brief - {date.today().isoformat()}",
        "",
        olivia_summary(),
        "",
        "📊 Markets pulse:",
        "\n".join(markets_pulse_lines()),
        "",
        "Projects:",
        project_status_text(limit=5),
        "",
        "Tasks:",
        task_status_text(limit=5),
        "",
        "Reminders:",
        reminder_text,
    ]
    return trim("\n".join(parts), 3500)


def trading_links():
    text = read_text(TRADING_HUB) + "\n" + read_text(STOCKS_NOTE)
    links = re.findall(r"\[\[([^\]]+)\]\]", text)
    cleaned = []
    for link in links:
        label = link.split("|")[-1].strip()
        if label and label not in cleaned:
            cleaned.append(label)
    return cleaned[:8]


def fear_index_hint():
    text = read_text(FEAR_INDEX)
    lines = [line.strip("- ").strip() for line in text.splitlines() if "fear" in line.lower() or "crypto" in line.lower()]
    return trim(" ".join(lines[:3]), 300) or "Fear index note is available in the Alfred vault."


def _top_movers(quotes, limit=4):
    """Symbols with the biggest absolute % move today (for news)."""
    ranked = sorted(
        (s for s, q in quotes.items() if q),
        key=lambda s: abs(quotes[s]["pct"]), reverse=True,
    )
    return ranked[:limit]


def build_market_brief_text():
    """Plain-text market brief (for the /market command)."""
    quotes = portfolio.fetch_all_quotes()
    section = portfolio.build_portfolio_section(quotes)
    movers = _top_movers(quotes)
    news = portfolio.build_portfolio_news(movers) if movers else "No headlines."
    parts = [
        f"Market Brief - {date.today().isoformat()}",
        "",
        section,
        "",
        "Portfolio news:",
        news,
        "",
        "Fear index:",
        fear_index_hint(),
    ]
    return trim("\n".join(parts), 3800)


def personal_brief_embed():
    return embed(
        title="☀️ FOUNDER BRIEF",
        description=build_personal_brief_text(),
        color=0xD4AF37,
        thumbnail=THUMBNAILS["brief"],
        footer="Limitless · Alfred · founder command",
        timestamp=True,
    )


def market_brief_embed():
    """Single-embed market brief (used by the webhook CLI path, which can't carry
    interactive buttons). The bot path posts the full paged brief instead — see
    alfred_bot.MarketBriefView."""
    import market_pages  # lazy: pulls the indicator stack only when actually posting
    return market_pages.overview_embed()


def add_reminder(text):
    return make_reminder(text)["text"]


def post_personal_brief():
    hooks = load_json("webhooks.json")
    post_webhook(hooks["personal_brief"], embeds=[personal_brief_embed()])
    syslog("founder personal brief posted")


def post_market_brief():
    hooks = load_json("webhooks.json")
    post_webhook(hooks["market_brief"], embeds=[market_brief_embed()])
    syslog("founder market brief posted")


def post_news_brief():
    hooks = load_json("webhooks.json")
    post_webhook(hooks["market_brief"], embeds=[news_brief_embed()])
    syslog("founder news brief posted")


def log_private(message, level="info"):
    hooks = load_json("webhooks.json")
    post_webhook(hooks["private_logs"], content=f"`{datetime.now().strftime('%H:%M')}` {message}", wait=False)
    syslog(f"private log posted: {level}")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Post founder-only Discord feeds.")
    parser.add_argument("feed", choices=["personal", "market", "news", "all"], help="Feed to post.")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.feed in {"personal", "all"}:
        post_personal_brief()
    if args.feed in {"market", "all"}:
        post_market_brief()
    if args.feed in {"news", "all"}:
        post_news_brief()


if __name__ == "__main__":
    main()
