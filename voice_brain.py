import re
from dataclasses import dataclass


WAKE_RE = re.compile(r"^\s*(hey\s+alfred|alfred)[,\s:;-]*", re.I)
STOP_WORDS = ("stop", "kill", "leave", "shutdown", "shut down")
MUTE_WORDS = ("mute", "quiet")
UNMUTE_WORDS = ("unmute", "listen again", "resume listening")
LOOK_WORDS = ("look", "look at this", "what do you see", "screen")
NOTE_WORDS = ("remember", "log this", "save this", "note")


@dataclass(frozen=True)
class VoiceTurnResult:
    intent: str
    reply: str
    provider: str | None = None
    prompt: str = ""


def normalize_transcript(text):
    value = str(text or "").strip()
    value = WAKE_RE.sub("", value).strip()
    return re.sub(r"\s+", " ", value)


def has_wake_phrase(text):
    return bool(WAKE_RE.search(str(text or "")))


def should_respond(text, meeting_mode=False):
    return bool(meeting_mode or has_wake_phrase(text))


def _contains_phrase(value, phrases):
    for phrase in phrases:
        pattern = re.escape(phrase).replace(r"\ ", r"\s+")
        if re.search(rf"(?<!\w){pattern}(?!\w)", value):
            return True
    return False


def detect_live_intent(text):
    normalized = normalize_transcript(text).lower()
    if _contains_phrase(normalized, STOP_WORDS):
        return "stop"
    if _contains_phrase(normalized, UNMUTE_WORDS):
        return "unmute"
    if _contains_phrase(normalized, MUTE_WORDS):
        return "mute"
    if _contains_phrase(normalized, LOOK_WORDS):
        return "look"
    if _contains_phrase(normalized, NOTE_WORDS):
        return "note"
    return "ask"


def format_voice_reply(text, limit=650):
    value = re.sub(r"[*_`#>\[\]]", "", str(text or ""))
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) > limit:
        value = value[: limit - 1].rstrip() + "."
    return value or "I do not have a spoken answer for that."


def answer_voice_turn(text, *, session, router, budget, redactor):
    meeting_mode = bool(getattr(session, "meeting_mode", False))
    if not should_respond(text, meeting_mode=meeting_mode):
        return VoiceTurnResult(
            intent="ignored",
            reply="",
            prompt=normalize_transcript(text),
        )

    prompt = normalize_transcript(text)
    intent = detect_live_intent(text)
    redacted = redactor.redact_text(prompt) if redactor else None
    safe_prompt = redacted.text if redacted else prompt
    session.add_transcript("gav", safe_prompt)

    if intent in {"stop", "mute", "unmute", "look", "note"}:
        replies = {
            "stop": "Stopping Alfred live mode.",
            "mute": "Muted. I will stay in the call but stop listening.",
            "unmute": "Unmuted. I am listening again.",
            "look": "I will take one approved look at the screen.",
            "note": "I captured that as a live-session note.",
        }
        return VoiceTurnResult(intent=intent, reply=replies[intent], prompt=safe_prompt)

    decision = budget.charge("model", 1)
    if decision.status == "blocked":
        return VoiceTurnResult(
            intent="blocked",
            reply="The live model budget is capped for today. Use a slash command to confirm more spend.",
            prompt=safe_prompt,
        )

    answer, provider = router.ask(
        safe_prompt,
        channel="alfred-live",
        forced=None,
        system="You are Alfred speaking in a Discord voice call. Be brief, useful, and safe.",
    )
    reply = format_voice_reply(answer)
    session.record_cost("model", 1)
    session.add_transcript("alfred", reply)
    return VoiceTurnResult(
        intent="ask",
        reply=reply,
        provider=provider,
        prompt=safe_prompt,
    )


def summarize_session(session):
    lines = [f"# Alfred Live Session {session.session_id}", ""]
    for item in session.transcript[-40:]:
        lines.append(f"- {item['speaker']}: {item['text']}")
    if session.costs:
        lines.append("")
        lines.append("## Cost Counters")
        for key, value in sorted(session.costs.items()):
            lines.append(f"- {key}: {value}")
    return "\n".join(lines).strip() + "\n"
