import re
from datetime import datetime

import chart_state


def parse_personal_data(text):
    parsed = {
        "health": {},
        "trade": [],
        "money": {},
        "note": [],
    }

    for segment in _segments(text):
        lowered = segment.lower()
        if lowered.startswith("note"):
            note = re.sub(r"^note\s*:?\s*", "", segment, flags=re.IGNORECASE).strip()
            if note:
                parsed["note"].append(note)
            continue

        sleep = re.search(r"\b(?:slept|sleep)\s*:?\s*(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)?\b", segment, re.IGNORECASE)
        if sleep:
            parsed["health"]["sleep_hours"] = _number(sleep.group(1))

        workout = re.search(r"\b(?:workout|lift|run|bike|trained|training)\s*:?\s*(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes)?\b", segment, re.IGNORECASE)
        if workout:
            parsed["health"]["workout_minutes"] = int(float(workout.group(1)))

        mood = re.search(r"\bmood\s*:?\s*(\d+(?:\.\d+)?)\b", segment, re.IGNORECASE)
        if mood:
            parsed["health"]["mood"] = int(float(mood.group(1)))

        weight = re.search(r"\bweight\s*:?\s*(\d+(?:\.\d+)?)\b", segment, re.IGNORECASE)
        if weight:
            parsed["health"]["weight"] = _number(weight.group(1))

        trade = re.search(r"\b(bought|buy|sold|sell)\s+([A-Za-z]{1,6})\b", segment, re.IGNORECASE)
        if trade:
            parsed["trade"].append(
                {
                    "action": _normalize_trade_action(trade.group(1)),
                    "symbol": trade.group(2).upper(),
                }
            )

        revenue = re.search(r"\brevenue\s*:?\s*\$?(\d+(?:\.\d+)?)\b", segment, re.IGNORECASE)
        if revenue:
            parsed["money"]["revenue"] = _number(revenue.group(1))

        expense = re.search(r"\b(?:expense|spent|cost)\s*:?\s*\$?(\d+(?:\.\d+)?)\b", segment, re.IGNORECASE)
        if expense:
            parsed["money"]["expense"] = _number(expense.group(1))

    return parsed


def record_personal_data(parsed, base_dir, timestamp=None):
    timestamp = timestamp or datetime.now().isoformat(timespec="seconds")
    return chart_state.append_personal_entries(base_dir, parsed, timestamp)


def _segments(text):
    return [part.strip() for part in re.split(r"[,;]", text) if part.strip()]


def _number(value):
    number = float(value)
    if number.is_integer():
        return int(number)
    return number


def _normalize_trade_action(action):
    normalized = action.lower()
    if normalized == "buy":
        return "bought"
    if normalized == "sell":
        return "sold"
    return normalized
