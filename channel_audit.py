"""Read-only Discord channel audit with founder-approved reversible archiving."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from brand_store import load_state, save_state
from discord_lib import api, load_json


DISCORD_EPOCH_MS = 1420070400000
PROTECTED_KEYS = {
    "command", "daily", "money", "capture", "alerts",
    "olivia", "alerts", "alfred", "founder-command", "alpha-chat",
    "personal-brief", "market-brief", "watchlist", "content-pipeline",
    "welcome", "announcements", "leads", "clients", "trade-log", "money",
    "ai-training", "ideas-inbox", "video-queue", "published",
}


def _slug(name: str) -> str:
    clean = re.sub(r"[^a-z0-9-]", "", str(name or "").lower()).strip("-")
    return re.sub(r"^(archive-?|archived-?)", "", clean)


def _snowflake_time(value: str | int | None) -> datetime | None:
    try:
        millis = (int(value) >> 22) + DISCORD_EPOCH_MS
        return datetime.fromtimestamp(millis / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _guild_id() -> str:
    configured = load_json("ids.json") or {}
    guild = configured.get("guild")
    if guild:
        return str(guild)
    rows = api("GET", "/users/@me/guilds")
    if not rows:
        raise RuntimeError("Bot is not connected to a Discord guild")
    return str(rows[0]["id"])


def generate(*, now: datetime | None = None, stale_days: int = 30) -> dict:
    """Fetch channel metadata only and save a proposal; never mutates Discord."""
    now = now or datetime.now(timezone.utc)
    guild_id = _guild_id()
    channels = api("GET", f"/guilds/{guild_id}/channels")
    ids_state = load_json("ids.json") or {}
    configured = {
        str(channel_id): key
        for key, channel_id in (ids_state.get("channels") or {}).items()
        if channel_id
    }
    archive = next(
        (row for row in channels if row.get("type") == 4
         and "archive" in re.sub(r"[^a-z0-9]", "", str(row.get("name", "")).lower())),
        None,
    )
    text_rows = [row for row in channels if row.get("type") in {0, 5}]
    slug_counts: dict[str, int] = {}
    for row in text_rows:
        slug_counts[_slug(row.get("name", ""))] = slug_counts.get(
            _slug(row.get("name", "")), 0
        ) + 1
    audited = []
    candidates = []
    for row in text_rows:
        last_at = _snowflake_time(row.get("last_message_id")) or _snowflake_time(row.get("id"))
        age = (now - last_at).days if last_at else None
        source_key = configured.get(str(row.get("id")))
        protected = bool(source_key in PROTECTED_KEYS or row.get("parent_id") == (archive or {}).get("id"))
        duplicate = slug_counts.get(_slug(row.get("name", "")), 0) > 1
        reasons = []
        if age is not None and age > stale_days:
            reasons.append(f"no post for {age} days")
        if duplicate:
            reasons.append("name duplicates another feed")
        item = {
            "id": str(row["id"]),
            "name": row.get("name", "unknown"),
            "parent_id": str(row.get("parent_id") or ""),
            "position": row.get("position"),
            "topic": row.get("topic") or "",
            "last_post_at": last_at.isoformat(timespec="seconds") if last_at else None,
            "last_post_age_days": age,
            "source": f"ids.json:{source_key}" if source_key else "unmapped/manual-or-webhook",
            "protected": protected,
            "reasons": reasons,
        }
        audited.append(item)
        if reasons and not protected:
            candidates.append(item)
    audit_id = "audit-" + now.strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6]
    proposal = {
        "schema_version": 1,
        "id": audit_id,
        "guild_id": guild_id,
        "created_at": now.isoformat(timespec="seconds"),
        "stale_days": stale_days,
        "archive_category_id": str((archive or {}).get("id") or ""),
        "status": "proposed",
        "proposal_message_id": None,
        "channel_count": len(audited),
        "candidate_count": len(candidates),
        "channels": audited,
        "candidates": candidates,
    }
    save_state("channel_audit", proposal)
    return proposal


def latest() -> dict:
    return load_state("channel_audit", {})


def mark_proposal_posted(message_id: str) -> dict:
    data = latest()
    data["proposal_message_id"] = str(message_id)
    data["proposal_posted_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return save_state("channel_audit", data)


def dismiss(audit_id: str) -> dict:
    data = latest()
    if data.get("id") != audit_id:
        raise ValueError("This channel audit is no longer current")
    data["status"] = "dismissed"
    data["resolved_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return save_state("channel_audit", data)


def apply(audit_id: str) -> dict:
    """Move approved candidates into Archive; save exact restore metadata first."""
    data = latest()
    if data.get("id") != audit_id:
        raise ValueError("This channel audit is no longer current")
    if data.get("status") == "applied":
        return data
    if data.get("status") != "proposed":
        raise ValueError(f"Channel audit is {data.get('status', 'unavailable')}")
    archive_id = data.get("archive_category_id")
    if not archive_id:
        raise RuntimeError("No Discord archive category is available")
    backup_name = "channel_audit_backup_" + re.sub(r"[^a-z0-9_-]", "", audit_id.lower())
    save_state(backup_name, {
        "audit_id": audit_id,
        "guild_id": data["guild_id"],
        "channels": data.get("candidates", []),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    moved = []
    for item in data.get("candidates", []):
        name = item["name"]
        raw_name = re.sub(r"[^a-z0-9-]", "", str(name).lower()).strip("-")
        new_name = name if raw_name.startswith("archive") else f"archive-{_slug(name)}"
        api("PATCH", f"/channels/{item['id']}", json={
            "name": new_name[:100],
            "parent_id": archive_id,
            "topic": (
                "Reversibly archived by approved Olivia audit. " + item.get("topic", "")
            )[:1024],
        })
        moved.append(item["id"])
    data.update(
        status="applied",
        applied_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        backup_state=backup_name,
        moved_channel_ids=moved,
    )
    return save_state("channel_audit", data)


def proposal_embed(data: dict) -> dict:
    candidates = data.get("candidates", [])
    lines = [
        f"â€¢ #{row.get('name')} â€” {', '.join(row.get('reasons') or ['low signal'])}"
        for row in candidates[:12]
    ]
    if len(candidates) > 12:
        lines.append(f"â€¢ +{len(candidates) - 12} more in the saved audit")
    return {
        "title": "Olivia Â· Channel Quiet-House Proposal",
        "description": (
            f"Scanned {data.get('channel_count', 0)} channels. "
            f"{len(candidates)} can be moved to Archive. Nothing is deleted, and an exact backup "
            "is saved before any move."
        ),
        "color": 0x56CFE1,
        "fields": [{
            "name": "Reversible archive candidates",
            "value": "\n".join(lines)[:1000] if lines else "No archive candidates found.",
            "inline": False,
        }],
        "footer": {"text": f"Audit {data.get('id')} Â· founder approval required"},
    }
