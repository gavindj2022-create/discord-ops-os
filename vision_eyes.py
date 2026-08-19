from dataclasses import dataclass


@dataclass(frozen=True)
class CaptureResult:
    image_bytes: bytes
    extracted_text: str = ""
    region: str = "primary"


@dataclass(frozen=True)
class VisionResult:
    allowed: bool
    summary: str
    region: str = "primary"
    redaction_findings: tuple[str, ...] = ()
    raw_image_stored: bool = False


class MssCapture:
    def capture(self, region="primary"):
        raise RuntimeError("live mss capture is enabled only in the deployment phase")


class VisionAnalyzer:
    def describe(self, image_bytes, prompt):
        raise RuntimeError("live vision analyzer is enabled only in the deployment phase")


class VisionRuntime:
    def __init__(self, *, capture=None, analyzer=None, redactor=None, budget=None):
        self.capture = capture or MssCapture()
        self.analyzer = analyzer or VisionAnalyzer()
        self.redactor = redactor
        self.budget = budget

    def look(self, *, session, consent_gate, token, region="primary"):
        if not session or not session.active:
            return VisionResult(False, "No active Alfred live session.", region)

        if not consent_gate.consume(token, "look"):
            return VisionResult(
                False,
                "Screen capture refused because consent is missing or expired.",
                region,
            )

        decision = self.budget.charge("vision", 1) if self.budget else None
        if decision and decision.status == "blocked":
            return VisionResult(False, "The vision budget is capped for today.", region)

        capture = self.capture.capture(region)
        redacted = (
            self.redactor.redact_text(capture.extracted_text or "")
            if self.redactor
            else None
        )
        if redacted and redacted.findings:
            findings = tuple(redacted.findings)
            session.add_event("vision.blocked", {"findings": list(findings)})
            return VisionResult(
                False,
                "Capture was blocked because sensitive text was redacted.",
                capture.region,
                findings,
                raw_image_stored=False,
            )

        summary = self.analyzer.describe(
            capture.image_bytes,
            "Describe this screen briefly for Alfred.",
        )
        summary_redacted = self.redactor.redact_text(summary) if self.redactor else None
        safe_summary = summary_redacted.text if summary_redacted else summary
        summary_findings = tuple(summary_redacted.findings) if summary_redacted else ()
        session.record_cost("vision", 1)
        session.add_event(
            "vision.summary",
            {
                "summary": safe_summary,
                "region": capture.region,
                "redaction_findings": list(summary_findings),
            },
        )
        return VisionResult(
            True,
            safe_summary,
            capture.region,
            summary_findings,
            raw_image_stored=False,
        )
