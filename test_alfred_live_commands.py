from pathlib import Path


BOT_FILE = Path(__file__).parent / "alfred_bot.py"


def test_live_commands_are_registered():
    text = BOT_FILE.read_text(encoding="utf-8")
    for command in ("join", "leave", "mute", "voice", "look", "meeting", "killalfred"):
        assert f'@bot.tree.command(name="{command}"' in text


def test_existing_core_commands_remain_registered():
    text = BOT_FILE.read_text(encoding="utf-8")
    for command in (
        "brief",
        "status",
        "market",
        "ask",
        "vault",
        "mission",
        "watchtower",
        "deploy",
        "airbnb",
    ):
        assert f'@bot.tree.command(name="{command}"' in text


def test_live_security_modules_are_wired():
    text = BOT_FILE.read_text(encoding="utf-8")
    for symbol in (
        "SecurityConfig",
        "SecurityContext",
        "LiveSessionManager",
        "VoiceRuntime",
        "VisionRuntime",
        "LIVE_KILL",
        "LIVE_CONSENT",
    ):
        assert symbol in text


def test_live_commands_use_founder_gate_and_kill_switch():
    text = BOT_FILE.read_text(encoding="utf-8")
    assert "async def killalfred_command" in text
    assert "LIVE_KILL.trigger" in text
    assert "LIVE_CONSENT.clear()" in text
    assert text.count("if not await require_founder(interaction):") >= 7
