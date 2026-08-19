import copy
import time
import uuid
from dataclasses import dataclass, field


@dataclass
class LiveSession:
    session_id: str
    owner_id: str
    voice_channel_id: str
    started_at: float
    active: bool = True
    listening: bool = True
    muted: bool = False
    speaking: bool = False
    watching: bool = False
    meeting_mode: bool = False
    capture_consent_token: str | None = None
    stopped_at: float | None = None
    stop_reason: str = ""
    transcript: list[dict[str, object]] = field(default_factory=list)
    events: list[dict[str, object]] = field(default_factory=list)
    costs: dict[str, int] = field(default_factory=dict)

    def add_transcript(self, speaker, text, created_at=None):
        item = {
            "speaker": str(speaker),
            "text": str(text),
            "created_at": time.time() if created_at is None else created_at,
        }
        self.transcript.append(item)
        self.transcript = self.transcript[-200:]
        return item

    def add_event(self, event, payload=None, created_at=None):
        item = {
            "event": str(event),
            "payload": copy.deepcopy(dict(payload or {})),
            "created_at": time.time() if created_at is None else created_at,
        }
        self.events.append(item)
        self.events = self.events[-300:]
        return item

    def record_cost(self, kind, units):
        if isinstance(units, bool):
            raise ValueError("units must be a positive integer")
        if isinstance(units, int):
            amount = units
        elif isinstance(units, str) and units.strip().isdigit():
            amount = int(units)
        else:
            raise ValueError("units must be a positive integer")
        if amount <= 0:
            raise ValueError("units must be a positive integer")
        key = str(kind)
        self.costs[key] = int(self.costs.get(key, 0)) + amount
        return self.costs[key]

    def set_muted(self, muted):
        self.muted = bool(muted)
        self.listening = self.active and not self.muted

    def stop(self, reason, stopped_at=None):
        if not self.active and self.stopped_at is not None:
            return
        self.active = False
        self.listening = False
        self.muted = True
        self.speaking = False
        self.watching = False
        self.meeting_mode = False
        self.capture_consent_token = None
        self.stop_reason = str(reason or "stopped")
        self.stopped_at = time.time() if stopped_at is None else stopped_at

    def status_payload(self):
        return {
            "active": self.active,
            "listening": self.listening,
            "muted": self.muted,
            "speaking": self.speaking,
            "watching": self.watching,
            "meeting_mode": self.meeting_mode,
            "session_id": self.session_id,
            "voice_channel_id": self.voice_channel_id,
            "last_event": self.events[-1]["event"] if self.events else "",
            "cost_today": dict(self.costs),
        }


class LiveSessionManager:
    def __init__(self, now=time.time, id_factory=None):
        self._now = now
        self._id_factory = id_factory or (lambda: f"live-{uuid.uuid4().hex[:12]}")
        self._session = None

    def start(self, owner_id, voice_channel_id):
        if self._session and self._session.active:
            self._session.stop("replaced", stopped_at=self._now())
        session = LiveSession(
            session_id=self._id_factory(),
            owner_id=str(owner_id),
            voice_channel_id=str(voice_channel_id),
            started_at=self._now(),
        )
        session.add_event(
            "session.start",
            {"voice_channel_id": str(voice_channel_id)},
            created_at=self._now(),
        )
        self._session = session
        return session

    def active_session(self):
        if self._session and self._session.active:
            return self._session
        return None

    def active(self):
        return self.active_session()

    def stop(self, reason):
        session = self.active_session()
        if session is None:
            return None
        stopped_at = self._now()
        session.stop(reason, stopped_at=stopped_at)
        session.add_event("session.stop", {"reason": reason}, created_at=stopped_at)
        return session
