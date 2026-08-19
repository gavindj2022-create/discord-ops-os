"""Japan / carry-trade crash radar for the Limitless brief — all keyless.

Gav flagged the BOJ rate path as a leading "AI boom or crash" trigger: when Japan
hikes and the yen strengthens, yen-funded carry trades unwind and risk assets sell
off worldwide (the Aug-2024 flash crash is the template). This module turns that
into live, glanceable reads:

  💴 USD/JPY        carry-trade core — sharp yen STRENGTH (USD/JPY falling) = unwind
  🗾 Nikkei 225     the canary — fell ~12% in a day during the Aug-24 unwind
  📈 10Y JGB yield  rising JGB yields pull Japanese capital home (FRED, monthly)
  ⚖️ Carry spread   US 10Y − JP 10Y — a compressing spread = carry pressure building
  🎢 Carry Stress   composite 🟢/🟡/🔴 read folding the above into one verdict

Sources: Yahoo (portfolio.fetch_quote/fetch_series) + FRED (macro_indicators). No keys.
Everything degrades to "n/a" rather than raising, so a dead feed never breaks a brief.
"""

import statistics
import sys

import charts
import macro_indicators
import portfolio

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

USDJPY = "JPY=X"      # USD/JPY spot (rising = yen weaker = carry calm)
NIKKEI = "^N225"      # Nikkei 225 index
US10Y = "^TNX"        # CBOE 10Y note yield (×10 → already in %)
JGB10Y_FRED = "IRLTLT01JPM156N"   # Japan 10Y govt bond yield, % (monthly, keyless)


def _clamp(x, lo=0.0, hi=100.0):
    return max(lo, min(hi, x))


def _series_pct(symbol, rng="5d"):
    """% change of a Yahoo symbol over the lookback window, or None."""
    s = portfolio.fetch_series(symbol, range=rng, interval="1d")
    if len(s) < 2:
        return None
    return (s[-1] / s[0] - 1) * 100


# ── individual reads ──

def usdjpy():
    """USD/JPY spot. Note pct is the daily move; a NEGATIVE move = yen strength."""
    q = portfolio.fetch_quote(USDJPY)
    if not q:
        return {"label": "USD/JPY", "text": "⚪ **USD/JPY** · n/a", "value": None, "pct": None}
    pct = q["pct"]
    # yen strengthening (USD/JPY down) is the stress direction → flip the marker
    marker = portfolio._marker(-pct)
    return {
        "label": "USD/JPY",
        "value": q["price"],
        "pct": pct,
        "text": f"{marker} **USD/JPY** · {q['price']:.2f} · `{pct:+.2f}%`",
    }


def nikkei():
    q = portfolio.fetch_quote(NIKKEI)
    if not q:
        return {"label": "Nikkei 225", "text": "⚪ **Nikkei 225** · n/a", "value": None, "pct": None}
    return {
        "label": "Nikkei 225",
        "value": q["price"],
        "pct": q["pct"],
        "text": f"{portfolio._marker(q['pct'])} **Nikkei 225** · {q['price']:,.0f} · `{q['pct']:+.2f}%`",
    }


def jgb_yield():
    """Japan 10Y govt bond yield from FRED (monthly). Returns latest %, or None."""
    s = macro_indicators.fetch_series(JGB10Y_FRED)
    if not s:
        return {"label": "10Y JGB", "text": "⚪ **10Y JGB Yield** · n/a", "value": None}
    latest = s[-1][1]
    prior = s[-2][1] if len(s) > 1 else None
    arrow = "🔺" if (prior is not None and latest > prior) else ("🔻" if (prior is not None and latest < prior) else "▪️")
    return {"label": "10Y JGB", "value": latest,
            "text": f"{arrow} **10Y JGB Yield** · {latest:.2f}%"}


def carry_spread():
    """US 10Y − JP 10Y. A wide spread funds the carry; compression unwinds it."""
    us = portfolio.fetch_quote(US10Y)
    jp = jgb_yield()
    us_val = us["price"] if us else None
    jp_val = jp["value"]
    if us_val is None or jp_val is None:
        return {"label": "Carry Spread", "value": None, "us": us_val, "jp": jp_val,
                "text": "⚪ **US10Y−JP10Y Carry Spread** · n/a"}
    spread = us_val - jp_val
    # wider spread = calmer carry; <2.0 is getting tight historically
    emoji = "🟢" if spread >= 2.5 else ("🟡" if spread >= 1.5 else "🔴")
    return {"label": "Carry Spread", "value": spread, "us": us_val, "jp": jp_val,
            "text": f"{emoji} **US10Y−JP10Y Carry Spread** · `{spread:+.2f}` pts"}


def carry_stress():
    """Composite 0-100 carry-unwind stress + a 🟢/🟡/🔴 verdict.

    Higher = more unwind risk. Built from three legs (each missing leg is skipped):
      • yen strength over 5d (USD/JPY falling)  → up to ~45 pts
      • Nikkei weakness over 5d                 → up to ~30 pts
      • carry-spread compression (US10Y−JP10Y)  → up to ~25 pts
    """
    parts = []
    detail = []

    jpy_5d = _series_pct(USDJPY, "5d")
    if jpy_5d is not None:
        # USD/JPY down 3% in a week ≈ max stress on this leg
        leg = _clamp(-jpy_5d / 3.0 * 45.0, 0, 45)
        parts.append(leg)
        detail.append(f"yen {(-jpy_5d):+.1f}% 5d")

    nky_5d = _series_pct(NIKKEI, "5d")
    if nky_5d is not None:
        leg = _clamp(-nky_5d / 6.0 * 30.0, 0, 30)
        parts.append(leg)
        detail.append(f"Nikkei {nky_5d:+.1f}% 5d")

    spread = carry_spread()["value"]
    if spread is not None:
        # spread 2.5+ = 0 stress, 0.5 = full 25
        leg = _clamp((2.5 - spread) / 2.0 * 25.0, 0, 25)
        parts.append(leg)
        detail.append(f"spread {spread:+.2f}")

    if not parts:
        return {"score": None, "emoji": "⚪", "label": "n/a", "detail": ""}
    score = round(sum(parts))
    if score >= 60:
        emoji, label = "🔴", "UNWIND RISK — carry under pressure"
    elif score >= 30:
        emoji, label = "🟡", "WATCH — carry tightening"
    else:
        emoji, label = "🟢", "CALM — carry stable"
    return {"score": score, "emoji": emoji, "label": label, "detail": " · ".join(detail)}


# ── assembly ──

def build_japan_rows():
    return [usdjpy(), nikkei(), jgb_yield(), carry_spread()]


def japan_sparkline_url():
    """USD/JPY 1-month sparkline (down = yen strength = red)."""
    s = portfolio.fetch_series(USDJPY, range="1mo", interval="1d")
    if len(s) < 2:
        return ""
    color = charts.RED if s[-1] < s[0] else charts.GREEN
    return charts.sparkline(s, color=color)


def japan_field():
    """Discord embed field summarising the Japan/carry reads + the stress verdict."""
    rows = build_japan_rows()
    stress = carry_stress()
    head = (f"{stress['emoji']} **Carry Stress: {stress['score']}/100** — {stress['label']}"
            if stress["score"] is not None else "⚪ **Carry Stress** · n/a")
    body = head
    if stress.get("detail"):
        body += f"\n*{stress['detail']}*"
    body += "\n\n" + "\n".join(r["text"] for r in rows)
    return {"name": "💴 Japan / Carry", "value": body[:1024], "inline": False}, stress


if __name__ == "__main__":
    for r in build_japan_rows():
        print(r["text"])
    s = carry_stress()
    print(f"\nCarry Stress: {s['score']} {s['emoji']} {s['label']} ({s['detail']})")
