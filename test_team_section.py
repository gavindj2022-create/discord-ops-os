from pathlib import Path

from discord_structure import (
    APPLICATION_COMMANDS,
    DEV_CHANNELS,
    FOUNDER_ALLOW,
    SALES_CHANNELS,
    SEND,
    TEAM_READONLY_DENY,
    TEAM_ROLES,
    VIEW,
    command_scopes,
    team_overwrites,
)

BOT_FILE = Path(__file__).parent / "alfred_bot.py"


def test_team_roles_defined():
    assert TEAM_ROLES["dev"]["name"] == "Dev Team"
    assert TEAM_ROLES["sales"]["name"] == "Sales Team"


def test_team_channel_specs():
    for channels in (DEV_CHANNELS, SALES_CHANNELS):
        readonly = [c["name"] for c in channels if c["mode"] == "readonly"]
        assert any("onboarding" in name for name in readonly)
        assert any("handbook" in name for name in readonly)
    sales_names = {c["name"] for c in SALES_CHANNELS}
    assert {"sales", "sales-leads", "sales-pipeline", "sales-wins"}.issubset(sales_names)


def test_team_overwrites_hide_from_everyone_and_gate_team():
    ow = team_overwrites("g1", "f1", "t1", "b1", read_only=False)
    by_id = {entry["id"]: entry for entry in ow}
    assert int(by_id["g1"]["deny"]) & VIEW  # @everyone can't see
    assert int(by_id["f1"]["allow"]) == FOUNDER_ALLOW
    assert int(by_id["t1"]["allow"]) & SEND  # read-write channel
    assert "b1" in by_id


def test_team_readonly_overwrites_block_send():
    ow = team_overwrites("g1", "f1", "t1", read_only=True)
    team = next(entry for entry in ow if entry["id"] == "t1")
    assert int(team["allow"]) & VIEW
    assert not int(team["allow"]) & SEND
    assert int(team["deny"]) == TEAM_READONLY_DENY


def test_every_declared_command_has_a_scope():
    scopes = command_scopes()
    assert len(scopes) == len(APPLICATION_COMMANDS)
    assert all(scope in ("founder", "dev", "sales", "team", "public")
               for scope in scopes.values())
    assert scopes["demoroom"] == "sales"


def test_scope_gate_is_wired_into_the_command_tree():
    text = BOT_FILE.read_text(encoding="utf-8")
    assert "bot.tree.interaction_check = _command_scope_check" in text
    assert "COMMAND_SCOPES.get(name, \"founder\")" in text  # unknown cmds stay founder-only
    assert "_member_has_team_role" in text
    assert "default_permissions = discord.Permissions(administrator=True)" in text
