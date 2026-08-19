import json
import pathlib


STATE_DIR = "personal_state"
CATEGORY_FILES = {
    "health": "health.jsonl",
    "trade": "trade.jsonl",
    "money": "money.jsonl",
    "note": "note.jsonl",
}


def append_personal_entries(base_dir, parsed, timestamp):
    state_dir = pathlib.Path(base_dir) / STATE_DIR
    state_dir.mkdir(parents=True, exist_ok=True)
    written = {}

    for category, filename in CATEGORY_FILES.items():
        value = parsed.get(category)
        if not value:
            continue
        path = state_dir / filename
        records = value if isinstance(value, list) else [value]
        with path.open("a", encoding="utf-8") as handle:
            for record in records:
                payload = {"timestamp": timestamp}
                if isinstance(record, dict):
                    payload.update(record)
                else:
                    payload["text"] = str(record)
                handle.write(json.dumps(payload, sort_keys=True) + "\n")
        written[category] = path

    return written


def read_records(base_dir, category, limit=None):
    filename = CATEGORY_FILES[category]
    path = pathlib.Path(base_dir) / STATE_DIR / filename
    if not path.exists():
        return []

    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    if limit is None:
        return records
    return records[-limit:]


def summarize_recent_health(base_dir, limit=7):
    records = read_records(base_dir, "health", limit=limit)
    if not records:
        return "Health: no data"

    parts = []
    sleep = [record["sleep_hours"] for record in records if "sleep_hours" in record]
    mood = [record["mood"] for record in records if "mood" in record]
    workout = [record["workout_minutes"] for record in records if "workout_minutes" in record]
    weight = [record["weight"] for record in records if "weight" in record]

    if sleep:
        parts.append(f"Sleep {_fmt(sleep[0])}->{_fmt(sleep[-1])}h {_sparkline(sleep)}")
    if mood:
        parts.append(f"Mood {_fmt(mood[0])}->{_fmt(mood[-1])} {_sparkline(mood)}")
    if workout:
        parts.append(f"Workout {_fmt(workout[0])}->{_fmt(workout[-1])}m {_sparkline(workout)}")
    if weight:
        parts.append(f"Weight {_fmt(weight[0])}->{_fmt(weight[-1])} {_sparkline(weight)}")
    return " | ".join(parts) if parts else "Health: no chartable data"


def summarize_recent_market(base_dir, limit=7):
    records = read_records(base_dir, "trade", limit=limit)
    if not records:
        return "Market: no trades"

    tokens = []
    for record in records:
        action = str(record.get("action", "?")).upper()[:1]
        symbol = record.get("symbol", "?")
        tokens.append(f"{action}:{symbol}")
    return "Trades " + " ".join(tokens)


def summarize_recent_money(base_dir, limit=7):
    records = read_records(base_dir, "money", limit=limit)
    if not records:
        return "Money: no data"

    parts = []
    revenue = [record["revenue"] for record in records if "revenue" in record]
    expense = [record["expense"] for record in records if "expense" in record]
    if revenue:
        parts.append(f"Revenue ${_fmt(revenue[0])}->${_fmt(revenue[-1])} {_sparkline(revenue)}")
    if expense:
        parts.append(f"Expense ${_fmt(expense[0])}->${_fmt(expense[-1])} {_sparkline(expense)}")
    return " | ".join(parts) if parts else "Money: no chartable data"


def append_health_record(base_dir, record, timestamp=None):
    """Append a single structured health record (used by the modal check-in)."""
    import datetime as _dt
    timestamp = timestamp or _dt.datetime.now().isoformat(timespec="seconds")
    return append_personal_entries(base_dir, {"health": record}, timestamp)


# ── visual charts (Unicode, render everywhere incl. Apple Watch) ──

HEALTH_METRICS = [
    ("sleep_hours", "Sleep", "h"),
    ("mood", "Mood", "/10"),
    ("energy", "Energy", "/10"),
    ("stress", "Stress", "/10"),
    ("workout_minutes", "Workout", "m"),
    ("weight", "Weight", ""),
]


def _day_label(ts):
    return ts[5:10] if isinstance(ts, str) and len(ts) >= 10 else str(ts)[:5]


def block_sparkline(values):
    """Compact ▁▂▃▄▅▆▇█ trend line."""
    if not values:
        return ""
    blocks = "▁▂▃▄▅▆▇█"
    low, high = min(values), max(values)
    if high == low:
        return blocks[3] * len(values)
    span = high - low
    return "".join(blocks[round((v - low) / span * (len(blocks) - 1))] for v in values)


def _bar_chart(records, key, label, unit, width=10):
    series = [(r.get("timestamp", ""), r[key]) for r in records if key in r]
    if not series:
        return ""
    vals = [v for _, v in series]
    hi = max(vals) or 1
    lines = [f"{label} ({_fmt(vals[0])}{unit} → {_fmt(vals[-1])}{unit})  {block_sparkline(vals)}"]
    for ts, v in series:
        filled = max(1, round(v / hi * width)) if hi else 0
        bar = "█" * filled + "░" * (width - filled)
        lines.append(f"{_day_label(ts):<6} {bar} {_fmt(v)}{unit}")
    return "\n".join(lines)


def build_health_chart(base_dir, limit=10):
    """Block bar charts for every health metric that has data, newest last."""
    records = read_records(base_dir, "health", limit=limit)
    if not records:
        return "No health data logged yet. Try `/dump slept 7h, mood 8, workout 45m` or the Health button."
    blocks = []
    for key, label, unit in HEALTH_METRICS:
        chart = _bar_chart(records, key, label, unit)
        if chart:
            blocks.append("```\n" + chart + "\n```")
    return "\n".join(blocks) if blocks else "No chartable health metrics yet."


def build_notes_digest(base_dir, limit=8):
    """Recent notes with dates so you can see what you've been logging."""
    records = read_records(base_dir, "note", limit=limit)
    if not records:
        return "No notes logged yet."
    lines = []
    for r in records:
        ts = r.get("timestamp", "")
        text = r.get("text") or r.get("note") or ""
        date_label = ts[:10] if len(ts) >= 10 else ts
        lines.append(f"**{date_label}** — {str(text)[:160]}")
    return "\n".join(reversed(lines))  # newest first


def _fmt(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, float):
        return f"{value:.1f}"
    return str(value)


def _sparkline(values):
    if not values:
        return ""
    if len(values) == 1:
        return "#"

    low = min(values)
    high = max(values)
    chars = "._-=+*#"
    if low == high:
        return chars[len(chars) // 2] * len(values)

    width = len(chars) - 1
    marks = []
    for value in values:
        index = round((value - low) / (high - low) * width)
        marks.append(chars[index])
    return "".join(marks)
