"""Routing + fallback tests for model_router. No real model calls."""

import model_router as mr


def setup_function():
    mr.reset_circuits()


# ── route() heuristics ──

def test_code_prompt_routes_claude():
    assert mr.route("help me debug this python function") == "claude"


def test_vault_prompt_routes_claude():
    assert mr.route("what's the status on the Studio B project in my vault") == "claude"


def test_writing_prompt_routes_codex():
    assert mr.route("draft a cold email to an auto repair shop") == "codex"


def test_brainstorm_prompt_routes_codex():
    assert mr.route("brainstorm some ideas for a blog post") == "codex"


def test_neutral_prompt_uses_default():
    # no keywords → global default (claude in shipped rules)
    assert mr.route("hey there") == mr.rules().get("default", "claude")


def test_forced_overrides_everything():
    assert mr.route("draft an email", forced="claude") == "claude"
    assert mr.route("debug this code", forced="codex") == "codex"


def test_channel_default_wins_over_heuristic(monkeypatch):
    base = mr.rules()
    base = {**base, "channel_defaults": {"trade-log": "gpt"}}
    monkeypatch.setattr(mr, "rules", lambda: base)
    # a writing prompt that would normally go codex, but channel forces gpt
    assert mr.route("draft an email", channel="trade-log") == "gpt"


# ── ask() with mocked providers ──

def _stub(ok_map):
    """Build a _CALLERS stub from {provider: (ok, text)}."""
    def make(name):
        def caller(prompt, system):
            return ok_map[name]
        return caller
    return {name: make(name) for name in ok_map}


def test_ask_returns_chosen_provider(monkeypatch):
    monkeypatch.setattr(mr, "_CALLERS", _stub({
        "claude": (True, "claude answer"),
        "codex": (True, "codex answer"),
        "gpt": (True, "gpt answer"),
    }))
    text, used = mr.ask("debug this code")
    assert used == "claude" and text == "claude answer"


def test_ask_falls_through_on_failure(monkeypatch):
    monkeypatch.setattr(mr, "_CALLERS", _stub({
        "claude": (False, "claude down"),
        "codex": (True, "codex saved it"),
        "gpt": (True, "gpt answer"),
    }))
    text, used = mr.ask("debug this code")  # would pick claude, it fails
    assert used == "codex" and text == "codex saved it"


def test_circuit_opens_after_threshold(monkeypatch):
    monkeypatch.setattr(mr, "_CALLERS", _stub({
        "claude": (False, "down"),
        "codex": (True, "ok"),
        "gpt": (True, "ok"),
    }))
    for _ in range(mr.FAIL_THRESHOLD):
        mr.ask("debug this code")
    assert "claude" in mr.status()["circuit_open"]


def test_all_down_returns_none(monkeypatch):
    monkeypatch.setattr(mr, "_CALLERS", _stub({
        "claude": (False, "x"), "codex": (False, "y"), "gpt": (False, "z"),
    }))
    text, used = mr.ask("anything")
    assert used is None and "unavailable" in text
