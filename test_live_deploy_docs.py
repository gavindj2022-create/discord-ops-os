from pathlib import Path


ROOT = Path(__file__).parent


def test_requirements_include_live_runtime_dependencies():
    text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    for package in ("discord-ext-voice-recv", "faster-whisper", "mss", "Pillow", "edge-tts"):
        assert package in text


def test_deploy_runbook_mentions_snapshot_smoke_and_rollback():
    text = (ROOT / "docs" / "live-voice-vision-deploy.md").read_text(encoding="utf-8")
    for phrase in ("Snapshot", "Smoke Test", "Rollback", "Do not copy config.json"):
        assert phrase in text


def test_deploy_runbook_blocks_secret_and_capture_artifact_sync():
    text = (ROOT / "docs" / "live-voice-vision-deploy.md").read_text(encoding="utf-8")
    for phrase in (
        "Do not copy ids.json",
        "Do not copy webhooks.json",
        "runtime state JSON",
        "audio, screenshots, or capture folders",
        "git status --short",
    ):
        assert phrase in text
