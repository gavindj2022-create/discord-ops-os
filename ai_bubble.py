"""AI-bubble watch — is the market (and AI in particular) overheating?

Gav asked specifically for valid charts/indicators to watch for "the AI bubble."
This module assembles the classic froth signals into a single 0-100 "Froth Score"
gauge plus a 🟢🟡🔴 chip per signal:

  🫧 Buffett Indicator   total US market cap ÷ GDP   (>180% rich, >200% frothy)
  🎯 Concentration       cap-weight vs equal-weight S&P (SPY vs RSP, 6mo)
  ⚙️ Semis Heat          SOXX % above its 200-day average (AI leadership extension)
  🏗️ Hyperscaler Capex   MSFT/GOOGL/AMZN/META 6-mo momentum (the AI spenders)
  😱 Greed               CNN Fear & Greed (sentiment extreme)

Keyless: Yahoo (portfolio.fetch_series/quote) + FRED + market_indicators. Each signal
is mapped to a 0-100 risk score; the average is the Froth Score.
"""

import statistics
import sys

import charts
import macro_indicators
import market_indicators
import portfolio

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HYPERSCALERS = ["MSFT", "GOOGL", "AMZN", "META"]


def _chip(risk):
    """0-100 risk → traffic-light chip."""
    if risk is None:
        return "⚪"
    if risk >= 66:
        return "🔴"
    if risk >= 40:
        return "🟡"
    return "🟢"


def _clamp(x):
    return max(0.0, min(100.0, x))


def _pct_vs_sma(symbol, window=200, rng="1y"):
    series = portfolio.fetch_series(symbol, range=rng, interval="1d")
    if len(series) < window // 2:
        return None
    sma = statistics.mean(series[-window:]) if len(series) >= window else statistics.mean(series)
    return (series[-1] / sma - 1) * 100


# ── individual signals → {label, detail, risk, chip} ──

def buffett_indicator():
    # Wilshire 5000 full-cap index ≈ total US market cap in $B (live, Yahoo).
    cap = portfolio.fetch_quote("^FTW5000")
    gdp = macro_indicators.fetch_series("GDP")            # nominal GDP ($B)
    if not cap or not gdp:
        return {"label": "Buffett Indicator", "detail": "n/a", "risk": None, "chip": "⚪"}
    ratio = cap["price"] / gdp[-1][1] * 100
    # ~120% baseline → 0 risk, ~220% → 100 risk
    risk = _clamp((ratio - 120) / (220 - 120) * 100)
    return {"label": "Buffett Indicator", "detail": f"{ratio:.0f}% mkt-cap/GDP (approx)",
            "risk": risk, "chip": _chip(risk)}


def concentration():
    rsp = portfolio.fetch_series("RSP", range="6mo")
    spy = portfolio.fetch_series("SPY", range="6mo")
    if len(rsp) < 2 or len(spy) < 2:
        return {"label": "Concentration", "detail": "n/a", "risk": None, "chip": "⚪"}
    diff = (rsp[-1] / rsp[0] - 1) * 100 - (spy[-1] / spy[0] - 1) * 100
    # SPY beating RSP (diff negative) = narrow, mega-cap-led = higher risk
    risk = _clamp(50 - diff * 8)
    read = "narrow / mega-cap-led" if diff < -0.5 else ("broad" if diff > 0.5 else "mixed")
    return {"label": "Concentration", "detail": f"SPY−RSP {(-diff):+.1f}% 6mo · {read}",
            "risk": risk, "chip": _chip(risk)}


def semis_heat():
    pct = _pct_vs_sma("SOXX")
    if pct is None:
        return {"label": "Semis Heat (SOXX)", "detail": "n/a", "risk": None, "chip": "⚪"}
    # 0% above 200d = neutral(40), +25% = hot(100)
    risk = _clamp(40 + pct * 2.4)
    return {"label": "Semis Heat (SOXX)", "detail": f"{pct:+.1f}% vs 200-day avg",
            "risk": risk, "chip": _chip(risk)}


def hyperscaler_capex():
    moves = []
    for sym in HYPERSCALERS:
        s = portfolio.fetch_series(sym, range="6mo")
        if len(s) >= 2:
            moves.append((s[-1] / s[0] - 1) * 100)
    if not moves:
        return {"label": "Hyperscaler Momentum", "detail": "n/a", "risk": None, "chip": "⚪"}
    avg = statistics.mean(moves)
    risk = _clamp(40 + avg * 1.5)
    return {"label": "Hyperscaler Momentum", "detail": f"MSFT/GOOGL/AMZN/META {avg:+.1f}% 6mo",
            "risk": risk, "chip": _chip(risk)}


def greed_signal():
    fg = market_indicators.fear_greed()
    score = fg["score"]
    return {"label": "Sentiment (F&G)", "detail": f"{score} · {fg['rating']}",
            "risk": float(score), "chip": _chip(float(score))}


# ── assembly ──

def signals():
    return [buffett_indicator(), concentration(), semis_heat(),
            hyperscaler_capex(), greed_signal()]


def froth_score(sigs=None):
    sigs = sigs or signals()
    risks = [s["risk"] for s in sigs if s["risk"] is not None]
    score = round(statistics.mean(risks)) if risks else 0
    if score >= 66:
        label = "🔴 HIGH froth — late-cycle / bubble-risk"
    elif score >= 40:
        label = "🟡 ELEVATED — extended but not extreme"
    else:
        label = "🟢 LOW — reasonable valuations"
    return score, label, sigs


def gauge_url(score):
    # invert color: high froth = red, so pass a reversed zone
    color = charts.RED if score >= 66 else (charts.YELLOW if score >= 40 else charts.GREEN)
    return charts.gauge(score, color=color)


def bubble_field():
    score, label, sigs = froth_score()
    lines = [f"{s['chip']} **{s['label']}** · {s['detail']}" for s in sigs]
    body = f"**Froth Score: {score}/100** — {label}\n\n" + "\n".join(lines)
    return {"name": "🫧 AI Bubble Watch", "value": body[:1024], "inline": False}, score


if __name__ == "__main__":
    score, label, sigs = froth_score()
    print(f"FROTH SCORE: {score}/100 — {label}\n")
    for s in sigs:
        print(f"{s['chip']} {s['label']}: {s['detail']}  (risk {s['risk']})")
    print("\ngauge:", gauge_url(score)[:90], "…")
