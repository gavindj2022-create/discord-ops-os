import json
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SecurityConfig:
    owner_user_id: str
    guild_id: str = ""
    allowed_voice_channel_ids: set[str] = field(default_factory=set)
    allowed_text_channel_ids: set[str] = field(default_factory=set)
    audit_path: Path = Path("live_audit.jsonl")
    budget_path: Path = Path("live_budget.json")
    caps: dict[str, int] = field(
        default_factory=lambda: {"voice_minutes": 120, "vision": 20, "model": 200}
    )
    capture_ttl_seconds: int = 30


@dataclass
class SecurityContext:
    session_id: str
    actor_id: str
    channel_id: str = ""
    guild_id: str = ""
    trigger: str = ""
    created_at: Any = field(default_factory=time.time)


@dataclass(frozen=True)
class StopState:
    reason: str
    created_at: Any


@dataclass
class RedactionResult:
    text: str
    changed: bool
    findings: list[str]


@dataclass(frozen=True)
class BudgetDecision:
    status: str
    kind: str
    used: int
    cap: int | None


class OwnerLock:
    def __init__(self, config):
        self.config = config

    def allow(self, user_id):
        return user_id == self.config.owner_user_id


class KillSwitch:
    def __init__(self, now=time.time):
        self._now = now
        self._state = None

    @property
    def state(self):
        return self._state

    def trigger(self, reason):
        if self._state is None:
            self._state = StopState(reason=reason, created_at=self._now())
        return self._state

    def reset(self):
        self._state = None

    def is_tripped(self):
        return self._state is not None


class ConsentGate:
    def __init__(self, now=time.time):
        self._now = now
        self._tokens = {}

    def grant(self, purpose, ttl_seconds):
        token = uuid.uuid4().hex
        self._tokens[token] = {
            "purpose": purpose,
            "expires_at": self._now() + ttl_seconds,
        }
        return token

    def consume(self, token, purpose):
        grant = self._tokens.get(token)
        if not grant or grant["purpose"] != purpose:
            return False
        if grant["expires_at"] <= self._now():
            self._tokens.pop(token, None)
            return False
        self._tokens.pop(token, None)
        return True

    def clear(self):
        self._tokens.clear()


class Redactor:
    _PATTERNS = (
        ("discord_webhook", re.compile(r"https://(?:canary\.|ptb\.)?discord(?:app)?\.com/api/webhooks/[^\s\"']+", re.I)),
        ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.I)),
        ("password", re.compile(r"(\bpassword\s*[:=]\s*)[^\s,;]+", re.I)),
        (
            "api_key",
            re.compile(
                r"(\b[A-Z0-9_]*(?:API[_-]?KEY|TOKEN|SECRET)[A-Z0-9_]*\s*[:=]\s*)[^\s,;]+",
                re.I,
            ),
        ),
        ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]+")),
    )

    def redact_text(self, text):
        findings = []
        redacted = str(text)
        for finding, pattern in self._PATTERNS:
            if finding in {"password", "api_key"}:
                redacted, count = pattern.subn(lambda match: f"{match.group(1)}[REDACTED:{finding}]", redacted)
            else:
                redacted, count = pattern.subn(f"[REDACTED:{finding}]", redacted)
            if count:
                findings.append(finding)
        return RedactionResult(
            text=redacted,
            changed=redacted != str(text),
            findings=findings,
        )


class BudgetLedger:
    def __init__(self, path, caps, day=None, day_provider=None):
        self.path = Path(path)
        self.caps = caps
        self.day = day
        self._day_provider = day_provider or (lambda: time.strftime("%Y-%m-%d"))

    def charge(self, kind, units=1):
        if not isinstance(units, int) or units <= 0:
            raise ValueError("units must be a positive integer")
        data = self._read()
        day = self.day or self._day_provider()
        used = data.setdefault(day, {}).get(kind, 0)
        cap = self.caps.get(kind)
        if cap is not None and used + units > cap:
            self._write(data)
            return BudgetDecision("blocked", kind, used, cap)

        used += units
        data[day][kind] = used
        self._write(data)
        if cap is not None and used >= cap:
            return BudgetDecision("warn", kind, used, cap)
        return BudgetDecision("allowed", kind, used, cap)

    def _read(self):
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")


class ConfirmGate:
    def __init__(self, now=time.time):
        self._now = now
        self._tokens = {}

    def request(self, action, ttl_seconds=60):
        token = uuid.uuid4().hex
        self._tokens[token] = {
            "action": action,
            "expires_at": self._now() + ttl_seconds,
        }
        return token

    def consume(self, token, action):
        request = self._tokens.get(token)
        if not request or request["action"] != action:
            return False
        if request["expires_at"] <= self._now():
            self._tokens.pop(token, None)
            return False
        self._tokens.pop(token, None)
        return True


class AuditSink:
    _SENSITIVE_KEY_PARTS = (
        "authorization",
        "api_key",
        "apikey",
        "api-key",
        "token",
        "secret",
        "password",
    )

    def __init__(self, path, redactor=None, now=time.time):
        self.path = Path(path)
        self.redactor = redactor or Redactor()
        self._now = now

    def append(self, ctx, event, payload):
        findings = []
        clean_payload = self._sanitize(payload, findings)

        record = {
            "time": self._now(),
            "event": event,
            "session_id": ctx.session_id,
            "actor_id": ctx.actor_id,
            "channel_id": ctx.channel_id,
            "guild_id": ctx.guild_id,
            "trigger": ctx.trigger,
            "redaction_findings": sorted(set(findings)),
            "payload": clean_payload,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
        return record

    def _is_sensitive_key(self, key):
        lowered = str(key).lower()
        return any(part in lowered for part in self._SENSITIVE_KEY_PARTS)

    def _finding_for_key(self, key):
        lowered = str(key).lower()
        if "authorization" in lowered:
            return "authorization"
        if "password" in lowered:
            return "password"
        if "api_key" in lowered or "api-key" in lowered or "apikey" in lowered:
            return "api_key"
        if "token" in lowered:
            return "token"
        if "secret" in lowered:
            return "secret"
        return lowered

    def _sanitize(self, value, findings, key=None):
        if isinstance(value, dict):
            return {
                item_key: self._sanitize(item_value, findings, key=item_key)
                for item_key, item_value in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self._sanitize(item, findings) for item in value]
        if isinstance(value, str):
            result = self.redactor.redact_text(value)
            text = result.text
            findings.extend(result.findings)
            if key is not None and self._is_sensitive_key(key):
                finding = self._finding_for_key(key)
                if not result.changed:
                    text = f"[REDACTED:{finding}]"
                if finding not in findings:
                    findings.append(finding)
            return text
        return value
