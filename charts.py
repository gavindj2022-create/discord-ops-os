"""Keyless QuickChart image-URL builders for the Limitless market brief.

QuickChart.io renders Chart.js configs to PNGs over a plain GET request — no key,
no local rendering deps. We just build the URL and drop it into a Discord embed's
`image`/`thumbnail` field. This is how the brief gets "pictures over words":
fear gauges, sparklines, indicator bars, and a portfolio treemap.

Configs are kept compact so the encoded GET URL stays well under Discord/QuickChart
length limits. Everything degrades gracefully — the brief always has an emoji/text
form too, so a chart that fails to render never breaks the message.

Public API:
    sparkline(values, color=None)        -> png url
    gauge(value, lo=0, hi=100, ...)      -> png url (radial gauge, e.g. Fear & Greed)
    bar(labels, values, colors=None)     -> png url
    allocation(nodes)                    -> png url   (nodes: [{"name","value","color"}])
"""

import json
import sys
import urllib.parse

BASE = "https://quickchart.io/chart"

# Brand-ish palette (matches the green/gold market embeds).
GREEN = "#27ae60"
RED = "#e74c3c"
YELLOW = "#f1c40f"
BLUE = "#2f80ed"
GOLD = "#d4af37"
GREY = "#7f8c8d"

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _url(config, width=160, height=48, bkg="transparent"):
    """Encode a Chart.js config into a QuickChart GET URL."""
    c = json.dumps(config, separators=(",", ":"))
    params = {
        "c": c,
        "w": width,
        "h": height,
        "bkg": bkg,
        "devicePixelRatio": 2,
    }
    return f"{BASE}?{urllib.parse.urlencode(params)}"


def zone_color(value, lo=0, hi=100):
    """Red (low) → yellow (mid) → green (high), scaled to [lo, hi]."""
    if value is None:
        return GREY
    span = (hi - lo) or 1
    pct = (value - lo) / span * 100
    if pct <= 33:
        return RED
    if pct <= 66:
        return YELLOW
    return GREEN


def sparkline(values, color=None, width=160, height=48):
    """Tiny axis-less trend line for a series of numbers."""
    values = [v for v in (values or []) if v is not None]
    if not values:
        return ""
    if color is None:
        color = GREEN if values[-1] >= values[0] else RED
    config = {
        "type": "line",
        "data": {
            "labels": [""] * len(values),
            "datasets": [{
                "data": values,
                "borderColor": color,
                "backgroundColor": color + "22",
                "fill": True,
                "pointRadius": 0,
                "borderWidth": 2,
            }],
        },
        "options": {
            "legend": {"display": False},
            "scales": {
                "xAxes": [{"display": False}],
                "yAxes": [{"display": False}],
            },
            "elements": {"line": {"tension": 0.35}},
            "layout": {"padding": 2},
        },
    }
    return _url(config, width, height)


def gauge(value, lo=0, hi=100, label=None, color=None, width=180, height=180):
    """Radial gauge — used for Fear & Greed style 0-100 readings."""
    if value is None:
        value = 0
    if color is None:
        color = zone_color(value, lo, hi)
    center = str(int(round(value)))
    if label:
        center = f"{center}"
    config = {
        "type": "radialGauge",
        "data": {"datasets": [{"data": [value], "backgroundColor": color}]},
        "options": {
            "domain": [lo, hi],
            "trackColor": "#2b2b2b",
            "centerPercentage": 82,
            "centerArea": {
                "text": center,
                "fontColor": color,
                "fontSize": 44,
            },
        },
    }
    return _url(config, width, height, bkg="transparent")


def bar(labels, values, colors=None, width=420, height=180, horizontal=False):
    """Compact bar chart for indicator snapshots."""
    if colors is None:
        colors = [GREEN if (v or 0) >= 0 else RED for v in values]
    config = {
        "type": "horizontalBar" if horizontal else "bar",
        "data": {
            "labels": labels,
            "datasets": [{"data": values, "backgroundColor": colors,
                          "borderWidth": 0}],
        },
        "options": {
            "legend": {"display": False},
            "scales": {
                "xAxes": [{"ticks": {"fontColor": "#cccccc"},
                           "gridLines": {"color": "#333"}}],
                "yAxes": [{"ticks": {"fontColor": "#cccccc"},
                           "gridLines": {"color": "#333"}}],
            },
            "layout": {"padding": 4},
        },
    }
    return _url(config, width, height)


def allocation(nodes, width=440, height=260):
    """Position-size snapshot as a horizontal bar (biggest position on top).

    nodes: [{"name","value","color"}]. Replaces a treemap — QuickChart's treemap
    plugin needs a per-datum color callback that can't ride along a GET URL, so a
    colored horizontal bar conveys the same "how big is each position" read and
    always renders. Callers also have the emoji-text tree.
    """
    nodes = [n for n in (nodes or []) if (n.get("value") or 0) > 0]
    if not nodes:
        return ""
    nodes = sorted(nodes, key=lambda n: n["value"], reverse=True)
    labels = [n["name"] for n in nodes]
    values = [round(n["value"], 2) for n in nodes]
    colors = [n.get("color", BLUE) for n in nodes]
    return bar(labels, values, colors=colors, width=width, height=height,
               horizontal=True)


if __name__ == "__main__":
    print("sparkline:", sparkline([10, 12, 11, 14, 18, 17, 20]))
    print()
    print("gauge(72):", gauge(72, label="Fear & Greed"))
    print()
    print("bar:", bar(["VIX", "10Y", "DXY"], [14.2, 4.3, 104.1]))
    print()
    print("allocation:", allocation([
        {"name": "NVDA", "value": 312, "color": GREEN},
        {"name": "MSFT", "value": 120, "color": GREEN},
        {"name": "CVX", "value": 95, "color": RED},
    ]))
