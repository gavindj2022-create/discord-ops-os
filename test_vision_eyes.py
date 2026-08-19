import pytest

from alfred_security import BudgetDecision, ConsentGate, Redactor
from live_session import LiveSessionManager
from vision_eyes import CaptureResult, MssCapture, VisionAnalyzer, VisionRuntime


class FakeBudget:
    def __init__(self, status="allowed"):
        self.status = status
        self.charges = []

    def charge(self, kind, units=1):
        self.charges.append((kind, units))
        used = units if self.status != "blocked" else 0
        return BudgetDecision(self.status, kind, used, 1)


class FakeCapture:
    def __init__(self, text="safe screen"):
        self.text = text
        self.calls = []

    def capture(self, region="primary"):
        self.calls.append(region)
        return CaptureResult(
            image_bytes=b"image",
            extracted_text=self.text,
            region=region,
        )


class FakeVision:
    def __init__(self, summary="A harmless app window is visible."):
        self.summary = summary
        self.calls = []

    def describe(self, image_bytes, prompt):
        self.calls.append((image_bytes, prompt))
        return self.summary


def make_session(active=True):
    manager = LiveSessionManager(now=lambda: 100.0, id_factory=lambda: "s1")
    session = manager.start("gav", "voice")
    session.active = active
    return session


def grant_look_token(gate=None):
    gate = gate or ConsentGate(now=lambda: 100.0)
    return gate, gate.grant("look", ttl_seconds=30)


def test_placeholders_raise_deployment_phase_runtime_errors():
    with pytest.raises(RuntimeError, match="deployment phase"):
        MssCapture().capture()

    with pytest.raises(RuntimeError, match="deployment phase"):
        VisionAnalyzer().describe(b"image", "prompt")


def test_look_refuses_without_consent_before_capture_or_budget():
    session = make_session()
    capture = FakeCapture()
    analyzer = FakeVision()
    budget = FakeBudget()
    runtime = VisionRuntime(
        capture=capture,
        analyzer=analyzer,
        redactor=Redactor(),
        budget=budget,
    )

    result = runtime.look(session=session, consent_gate=ConsentGate(), token="missing")

    assert result.allowed is False
    assert result.region == "primary"
    assert "consent" in result.summary.lower()
    assert result.raw_image_stored is False
    assert capture.calls == []
    assert analyzer.calls == []
    assert budget.charges == []


def test_look_returns_summary_with_valid_consent_records_cost_and_event():
    session = make_session()
    gate, token = grant_look_token()
    capture = FakeCapture()
    analyzer = FakeVision()
    budget = FakeBudget()
    runtime = VisionRuntime(
        capture=capture,
        analyzer=analyzer,
        redactor=Redactor(),
        budget=budget,
    )

    result = runtime.look(
        session=session,
        consent_gate=gate,
        token=token,
        region="secondary",
    )

    assert result.allowed is True
    assert "harmless app" in result.summary
    assert result.region == "secondary"
    assert result.redaction_findings == ()
    assert result.raw_image_stored is False
    assert capture.calls == ["secondary"]
    assert analyzer.calls == [
        (b"image", "Describe this screen briefly for Alfred.")
    ]
    assert budget.charges == [("vision", 1)]
    assert session.costs["vision"] == 1
    assert session.events[-1]["event"] == "vision.summary"
    assert session.events[-1]["payload"] == {
        "summary": "A harmless app window is visible.",
        "region": "secondary",
        "redaction_findings": [],
    }


def test_look_consumes_consent_token_one_shot():
    session = make_session()
    gate, token = grant_look_token()
    runtime = VisionRuntime(
        capture=FakeCapture(),
        analyzer=FakeVision(),
        redactor=Redactor(),
        budget=FakeBudget(),
    )

    first = runtime.look(session=session, consent_gate=gate, token=token)
    second = runtime.look(session=session, consent_gate=gate, token=token)

    assert first.allowed is True
    assert second.allowed is False
    assert "consent" in second.summary.lower()
    assert session.costs["vision"] == 1


def test_look_blocks_secret_like_extracted_text_without_analyzing_or_storing_raw_image():
    session = make_session()
    gate, token = grant_look_token()
    analyzer = FakeVision()
    budget = FakeBudget()
    runtime = VisionRuntime(
        capture=FakeCapture(text="OPENAI_API_KEY=sk-secret"),
        analyzer=analyzer,
        redactor=Redactor(),
        budget=budget,
    )

    result = runtime.look(session=session, consent_gate=gate, token=token)

    assert result.allowed is False
    assert "redacted" in result.summary.lower()
    assert result.redaction_findings == ("api_key",)
    assert result.raw_image_stored is False
    assert analyzer.calls == []
    assert "vision" not in session.costs
    assert session.events[-1]["event"] == "vision.blocked"
    assert session.events[-1]["payload"] == {"findings": ["api_key"]}


def test_look_redacts_secret_like_analyzer_summary_before_returning_or_logging():
    session = make_session()
    gate, token = grant_look_token()
    runtime = VisionRuntime(
        capture=FakeCapture(text="safe screen"),
        analyzer=FakeVision(summary="Visible token OPENAI_API_KEY=sk-secret"),
        redactor=Redactor(),
        budget=FakeBudget(),
    )

    result = runtime.look(session=session, consent_gate=gate, token=token)

    assert result.allowed is True
    assert result.summary == "Visible token OPENAI_API_KEY=[REDACTED:api_key]"
    assert result.redaction_findings == ("api_key",)
    assert "sk-secret" not in str(session.events[-1]["payload"])
    assert session.events[-1]["payload"] == {
        "summary": "Visible token OPENAI_API_KEY=[REDACTED:api_key]",
        "region": "primary",
        "redaction_findings": ["api_key"],
    }


def test_look_blocks_when_budget_blocks_before_capture_or_analyzer():
    session = make_session()
    gate, token = grant_look_token()
    capture = FakeCapture()
    analyzer = FakeVision()
    runtime = VisionRuntime(
        capture=capture,
        analyzer=analyzer,
        redactor=Redactor(),
        budget=FakeBudget("blocked"),
    )

    result = runtime.look(session=session, consent_gate=gate, token=token)

    assert result.allowed is False
    assert "budget" in result.summary.lower()
    assert capture.calls == []
    assert analyzer.calls == []
    assert "vision" not in session.costs


def test_look_refuses_inactive_or_missing_session_before_consuming_consent():
    gate, token = grant_look_token()
    runtime = VisionRuntime(
        capture=FakeCapture(),
        analyzer=FakeVision(),
        redactor=Redactor(),
        budget=FakeBudget(),
    )

    missing = runtime.look(session=None, consent_gate=gate, token=token)
    inactive = runtime.look(session=make_session(active=False), consent_gate=gate, token=token)
    active_after_denials = runtime.look(session=make_session(), consent_gate=gate, token=token)

    assert missing.allowed is False
    assert inactive.allowed is False
    assert "active" in missing.summary.lower()
    assert "active" in inactive.summary.lower()
    assert active_after_denials.allowed is True
