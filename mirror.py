"""Discord-to-Telegram formatting seam with an injected transport.

This module never reads tokens and makes no direct network calls. The running
Olivia process supplies its existing Telegram sender callable.
"""

from __future__ import annotations

from typing import Any, Callable


def embed_to_telegram_text(embed: dict[str, Any], content: str | None = None) -> str:
    parts: list[str] = []
    if content:
        parts.append(str(content).strip())
    if embed.get("title"):
        parts.append(f"*{embed['title']}*")
    if embed.get("description"):
        parts.append(str(embed["description"]).strip())
    for field in embed.get("fields", []) or []:
        name, value = field.get("name"), field.get("value")
        if name or value:
            parts.append(f"*{name or 'Update'}*\n{value or '—'}")
    footer = (embed.get("footer") or {}).get("text")
    if footer:
        parts.append(f"_{footer}_")
    text = "\n\n".join(part for part in parts if part).strip() or "Olivia update"
    return text[:4096]


def mirror_embed(
    sender: Callable[[str], Any],
    embed: dict[str, Any],
    content: str | None = None,
) -> Any:
    """Format then hand off to Olivia's existing Telegram transport."""
    return sender(embed_to_telegram_text(embed, content))
