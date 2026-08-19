"""Tests for the health/notes charts and portfolio formatting (no network)."""

import chart_state
import portfolio


def test_block_sparkline_scales():
    assert chart_state.block_sparkline([1, 2, 3]).endswith("█")
    assert chart_state.block_sparkline([5, 5, 5]) == "▄▄▄"
    assert chart_state.block_sparkline([]) == ""


def test_health_chart_renders_bars(tmp_path):
    base = tmp_path
    chart_state.append_personal_entries(
        base, {"health": {"sleep_hours": 6.5, "mood": 7}}, "2026-06-11T08:00:00")
    chart_state.append_personal_entries(
        base, {"health": {"sleep_hours": 7.5, "mood": 8}}, "2026-06-12T08:00:00")
    out = chart_state.build_health_chart(base)
    assert "Sleep" in out and "Mood" in out
    assert "█" in out          # bar chart present
    assert "06-11" in out and "06-12" in out  # dated rows


def test_health_chart_empty(tmp_path):
    assert "No health data" in chart_state.build_health_chart(tmp_path)


def test_notes_digest(tmp_path):
    chart_state.append_personal_entries(
        tmp_path, {"note": ["closed a deal"]}, "2026-06-12T10:00:00")
    out = chart_state.build_notes_digest(tmp_path)
    assert "closed a deal" in out and "2026-06-12" in out


def test_append_health_record(tmp_path):
    chart_state.append_health_record(tmp_path, {"sleep_hours": 8, "energy": 9})
    records = chart_state.read_records(tmp_path, "health")
    assert records and records[-1]["energy"] == 9


def test_portfolio_line_bolds_price_and_marks_direction():
    up = portfolio.format_holding_line(
        {"sym": "NVDA", "qty": 1.5}, {"price": 205.0, "prev_close": 200.0, "pct": 2.5})
    assert "**NVDA**" in up and "**$205.00**" in up and up.startswith("🟢")

    down = portfolio.format_holding_line(
        {"sym": "ADBE", "qty": 1}, {"price": 204.0, "prev_close": 218.0, "pct": -6.7})
    assert down.startswith("🔴")


def test_portfolio_line_handles_missing_quote():
    line = portfolio.format_holding_line({"sym": "VU", "qty": 0}, None)
    assert "VU" in line and "unavailable" in line
