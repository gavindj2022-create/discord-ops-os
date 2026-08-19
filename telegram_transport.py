"""Minimal secret-safe Telegram transport for Olivia Brand OS mirrors."""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path


ENV_FILE = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain\OLIVIA\.env")


def _env_values(path: Path = ENV_FILE) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def send_telegram(text: str, *, timeout: int = 12) -> bool:
    """Send one plain-text mirror; never log or return credential material."""
    values = _env_values()
    token = os.getenv("TELEGRAM_BOT_TOKEN") or values.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = (
        os.getenv("TELEGRAM_CHAT_ID")
        or values.get("TELEGRAM_CHAT_ID", "")
        or os.getenv("TELEGRAM_ALLOWED_USER_ID")
        or values.get("TELEGRAM_ALLOWED_USER_ID", "")
    )
    if not token or not chat_id:
        return False
    payload = json.dumps({"chat_id": chat_id, "text": str(text)[:4096]}).encode("utf-8")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        return bool(body.get("ok"))
    except Exception:
        return False
