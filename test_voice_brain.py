from alfred_security import BudgetDecision, Redactor
from live_session import LiveSessionManager
from voice_brain import (
    VoiceTurnResult,
    answer_voice_turn,
    detect_live_intent,
    format_voice_reply,
    has_wake_phrase,
    normalize_transcript,
    should_respond,
    summarize_session,
)


class FakeBudget:
    def __init__(self, status="allowed"):
        self.status = status
        self.charges = []

    def charge(self, kind, units=1):
        self.charges.append((kind, units))
        used = units if self.status != "blocked" else 0
        return BudgetDecision(self.status, kind, used, 1)


class FakeRouter:
    def __init__(self, answer="**answer** to {prompt}", provider="claude"):
        self.answer = answer
        self.provider = provider
        self.calls = []

    def ask(self, prompt, channel=None, forced=None, system=None):
        self.calls.append(
            {
                "prompt": prompt,
                "channel": channel,
                "forced": forced,
                "system": system,
            }
        )
        return self.answer.format(prompt=prompt), self.provider


def make_session():
    manager = LiveSessionManager(now=lambda: 100.0, id_factory=lambda: "s1")
    return manager.start("gav", "voice")


def test_normalize_transcript_strips_wake_phrase_and_collapses_whitespace():
    assert normalize_transcript("Hey Alfred,   look   at this") == "look at this"
    assert normalize_transcript("alfred stop") == "stop"
    assert normalize_transcript("  no   wake   here  ") == "no wake here"


def test_has_wake_phrase_and_should_respond_requires_wake_or_meeting_mode():
    assert has_wake_phrase("Hey Alfred, summarize this") is True
    assert has_wake_phrase("summarize this") is False
    assert should_respond("Hey Alfred, summarize this", meeting_mode=False) is True
    assert should_respond("summarize this", meeting_mode=False) is False
    assert should_respond("summarize this", meeting_mode=True) is True


def test_detect_live_intents_from_planned_word_lists():
    assert detect_live_intent("Alfred stop") == "stop"
    assert detect_live_intent("Alfred mute") == "mute"
    assert detect_live_intent("Alfred unmute") == "unmute"
    assert detect_live_intent("Alfred look at this") == "look"
    assert detect_live_intent("Alfred remember this as a note") == "note"
    assert detect_live_intent("Alfred how is my schedule") == "ask"
    assert detect_live_intent("Alfred commute time?") == "ask"
    assert detect_live_intent("Alfred open outlook") == "ask"
    assert detect_live_intent("Alfred this is unstoppable") == "ask"


def test_format_voice_reply_strips_markdown_collapses_whitespace_caps_and_falls_back():
    assert format_voice_reply(" **hello**\n\n`there` #friend ") == "hello there friend"
    assert format_voice_reply("", limit=20) == "I do not have a spoken answer for that."

    capped = format_voice_reply("word " * 20, limit=25)

    assert len(capped) <= 25
    assert capped.endswith(".")


def test_answer_voice_turn_routes_ask_through_budget_redaction_and_records_transcript_cost():
    session = make_session()
    router = FakeRouter()
    budget = FakeBudget()

    result = answer_voice_turn(
        "Hey Alfred, summarize OPENAI_API_KEY=sk-test",
        session=session,
        router=router,
        budget=budget,
        redactor=Redactor(),
    )

    assert isinstance(result, VoiceTurnResult)
    assert result.intent == "ask"
    assert result.provider == "claude"
    assert "answer to summarize OPENAIAPIKEY=REDACTED:apikey" in result.reply
    assert result.prompt == "summarize OPENAI_API_KEY=[REDACTED:api_key]"
    assert router.calls == [
        {
            "prompt": "summarize OPENAI_API_KEY=[REDACTED:api_key]",
            "channel": "alfred-live",
            "forced": None,
            "system": "You are Alfred speaking in a Discord voice call. Be brief, useful, and safe.",
        }
    ]
    assert budget.charges == [("model", 1)]
    assert session.transcript[-2]["speaker"] == "gav"
    assert session.transcript[-2]["text"] == "summarize OPENAI_API_KEY=[REDACTED:api_key]"
    assert session.transcript[-1]["speaker"] == "alfred"
    assert session.costs["model"] == 1
    assert "sk-test" not in summarize_session(session)


def test_answer_voice_turn_ignores_ambient_text_without_wake_or_meeting_mode():
    session = make_session()
    router = FakeRouter()
    budget = FakeBudget()

    result = answer_voice_turn(
        "summarize OPENAI_API_KEY=sk-test",
        session=session,
        router=router,
        budget=budget,
        redactor=Redactor(),
    )

    assert result == VoiceTurnResult(
        intent="ignored",
        reply="",
        prompt="summarize OPENAI_API_KEY=sk-test",
    )
    assert router.calls == []
    assert budget.charges == []
    assert len(session.transcript) == 0


def test_answer_voice_turn_allows_meeting_mode_without_wake():
    session = make_session()
    session.meeting_mode = True
    router = FakeRouter()

    result = answer_voice_turn(
        "summarize the plan",
        session=session,
        router=router,
        budget=FakeBudget(),
        redactor=Redactor(),
    )

    assert result.intent == "ask"
    assert router.calls[0]["prompt"] == "summarize the plan"


def test_answer_voice_turn_blocks_when_budget_blocks_without_router_or_model_cost():
    session = make_session()
    router = FakeRouter()

    result = answer_voice_turn(
        "Hey Alfred, summarize the plan",
        session=session,
        router=router,
        budget=FakeBudget(status="blocked"),
        redactor=Redactor(),
    )

    assert result.intent == "blocked"
    assert "budget" in result.reply.lower()
    assert result.prompt == "summarize the plan"
    assert router.calls == []
    assert "model" not in session.costs
    assert session.transcript[-1]["speaker"] == "gav"


def test_answer_voice_turn_returns_canned_replies_for_live_control_intents():
    expected = {
        "stop": "Stopping Alfred live mode.",
        "mute": "Muted. I will stay in the call but stop listening.",
        "unmute": "Unmuted. I am listening again.",
        "look": "I will take one approved look at the screen.",
        "note": "I captured that as a live-session note.",
    }

    for phrase, intent in [
        ("Alfred stop", "stop"),
        ("Alfred mute", "mute"),
        ("Alfred unmute", "unmute"),
        ("Alfred look at this", "look"),
        ("Alfred remember this as a note", "note"),
    ]:
        session = make_session()
        router = FakeRouter()
        budget = FakeBudget()

        result = answer_voice_turn(
            phrase,
            session=session,
            router=router,
            budget=budget,
            redactor=Redactor(),
        )

        assert result == VoiceTurnResult(intent=intent, reply=expected[intent], prompt=normalize_transcript(phrase))
        assert router.calls == []
        assert budget.charges == []
        assert session.transcript[-1]["speaker"] == "gav"


def test_summarize_session_keeps_plain_text_with_recent_transcript_and_costs():
    session = make_session()
    session.add_transcript("gav", "summarize this")
    session.add_transcript("alfred", "short answer")
    session.record_cost("model", 2)
    session.record_cost("vision", 1)

    summary = summarize_session(session)

    assert "# Alfred Live Session s1" in summary
    assert "- gav: summarize this" in summary
    assert "- alfred: short answer" in summary
    assert "## Cost Counters" in summary
    assert "- model: 2" in summary
    assert "- vision: 1" in summary
