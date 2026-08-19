import json
import re
from datetime import date
from pathlib import Path

from alfred_security import Redactor


def _session_dir(vault_root: Path) -> Path:
    return Path(vault_root) / "Private" / "Limitless Founder OS" / "Alfred Live"


def _safe_session_id(session_id) -> str:
    value = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(session_id or "session")).strip(".-")
    return value or "session"


def _redact_text(text: str, redactor=None) -> str:
    return (redactor or Redactor()).redact_text(str(text or "")).text


def _event_payload_text(payload, redactor=None) -> str:
    text = json.dumps(payload or {}, sort_keys=True, default=str)
    return _redact_text(text, redactor=redactor)


def append_session_note(vault_root: Path, session, summary: str) -> Path:
    redactor = Redactor()
    folder = _session_dir(Path(vault_root))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{date.today().isoformat()}-{_safe_session_id(session.session_id)}.md"
    lines = [
        f"# Alfred Live Session {session.session_id}",
        "",
        "## Summary",
        "",
        _redact_text(summary, redactor=redactor).strip(),
        "",
        "## Transcript",
    ]
    for item in session.transcript:
        speaker = _redact_text(item.get("speaker", ""), redactor=redactor)
        text = _redact_text(item.get("text", ""), redactor=redactor)
        lines.append(f"- {speaker}: {text}")
    if session.events:
        lines.extend(["", "## Events"])
        for event in session.events[-50:]:
            name = _redact_text(event.get("event", ""), redactor=redactor)
            payload = _event_payload_text(event.get("payload", {}), redactor=redactor)
            lines.append(f"- {name}: {payload}")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return path


def build_mirror_embed(event: str, description: str, color: int = 0xD4AF37) -> dict:
    redactor = Redactor()
    return {
        "title": f"Alfred Live: {str(event)}",
        "description": _redact_text(description, redactor=redactor)[:1800],
        "color": int(color),
        "footer": {"text": "Limitless - Alfred Live"},
    }


def update_hud_status(status_path: Path, session) -> dict:
    path = Path(status_path)
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
    else:
        data = {}
    data["discord_live"] = (
        session.status_payload()
        if session
        else {
            "active": False,
            "listening": False,
            "muted": True,
            "speaking": False,
            "watching": False,
            "meeting_mode": False,
            "session_id": "",
            "voice_channel_id": "",
            "last_event": "",
            "cost_today": {},
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data
