"""Macro dashboard for the Limitless brief — keyless FRED data.

FRED's `fredgraph.csv?id=<series>` endpoint serves the raw series with no API key.
We curate the handful of macro reads that actually move markets (fewer, better):

  🏦 Fed Funds        FEDFUNDS         (policy rate, the master dial)
  📈 GDP Growth       A191RL1Q225SBEA  (real GDP, annualized %)
  🔮 GDPNow           GDPNOW           (Atlanta Fed live nowcast)
  🔥 Inflation (CPI)  CPIAUCSL         (computed YoY %)
  👷 Unemployment     UNRATE           (%)
  💵 M2 Supply        M2SL             (computed YoY %, liquidity)

Each read shows the latest value, a trend arrow vs the prior print, and a sparkline.
"""

import csv
import io
import sys
import urllib.request

import charts

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}"
UA = {"User-Agent": "Mozilla/5.0 (Alfred-Founder-OS)"}


def fetch_series(series_id):
    """Return [(date_str, float)] oldest→newest, dropping FRED's '.' gaps."""
    url = FRED_CSV.format(id=series_id)
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=20) as resp:
            text = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return []
    rows = []
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    for row in reader:
        if len(row) < 2 or row[1] in (".", "", "NaN"):
            continue
        try:
            rows.append((row[0], float(row[1])))
        except ValueError:
            continue
    return rows


def _arrow(latest, prior):
    if prior is None:
        return "⚪"
    if latest > prior:
        return "🔺"
    if latest < prior:
        return "🔻"
    return "▪️"


def _spark(values, up_is_good=True):
    if len(values) < 2:
        return ""
    color = charts.GREEN if (values[-1] >= values[0]) == up_is_good else charts.RED
    return charts.sparkline(values, color=color)


def _direct(series_id, label, fmt="{:.2f}%", up_is_good=False, tail=18):
    """A series whose latest value is already the number we want."""
    s = fetch_series(series_id)
    if not s:
        return {"label": label, "text": f"⚪ **{label}** · n/a", "value": None, "spark": ""}
    latest = s[-1][1]
    prior = s[-2][1] if len(s) > 1 else None
    arrow = _arrow(latest, prior)
    vals = [v for _, v in s[-tail:]]
    return {
        "label": label,
        "value": latest,
        "text": f"{arrow} **{label}** · {fmt.format(latest)}",
        "spark": _spark(vals, up_is_good),
    }


def _yoy(series_id, label, up_is_good=False, tail=24):
    """Year-over-year % change for a monthly index series (CPI, M2)."""
    s = fetch_series(series_id)
    if len(s) < 13:
        return {"label": label, "text": f"⚪ **{label}** · n/a", "value": None, "spark": ""}
    latest = s[-1][1]
    yoy = (latest / s[-13][1] - 1) * 100
    prior_yoy = (s[-2][1] / s[-14][1] - 1) * 100 if len(s) >= 14 else None
    arrow = _arrow(yoy, prior_yoy)
    yoy_series = [(s[i][1] / s[i - 12][1] - 1) * 100 for i in range(12, len(s))][-tail:]
    return {
        "label": label,
        "value": yoy,
        "text": f"{arrow} **{label}** · {yoy:+.2f}% YoY",
        "spark": _spark(yoy_series, up_is_good),
    }


# ── public reads ──

def fed_funds():
    return _direct("FEDFUNDS", "Fed Funds Rate", "{:.2f}%")


def gdp_growth():
    return _direct("A191RL1Q225SBEA", "GDP Growth (annualized)", "{:+.1f}%", up_is_good=True)


def gdpnow():
    return _direct("GDPNOW", "GDPNow (Atlanta Fed)", "{:+.1f}%", up_is_good=True, tail=12)


def cpi_yoy():
    return _yoy("CPIAUCSL", "Inflation (CPI)")


def unemployment():
    return _direct("UNRATE", "Unemployment", "{:.1f}%")


def m2_yoy():
    return _yoy("M2SL", "M2 Money Supply", up_is_good=True)


def build_macro():
    return [fed_funds(), gdp_growth(), gdpnow(), cpi_yoy(), unemployment(), m2_yoy()]


def macro_field():
    rows = build_macro()
    return {"name": "🏦 Macro", "value": "\n".join(r["text"] for r in rows)[:1024], "inline": False}, rows


if __name__ == "__main__":
    for r in build_macro():
        print(r["text"], "  ", r["spark"][:60] + "…" if r["spark"] else "(no spark)")
