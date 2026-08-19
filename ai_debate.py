"""AI Boom-vs-Crash thesis monitor — the two-sided argument, scored live.

Gav's framing: the BOJ break today is one big "AI boom or crash" tell — find the
others, put the bull and bear cases side by side, and give one glanceable verdict.

Every factor is classified to a side (🐂 bull / 🐻 bear) with a 0–1 strength from
live data. The net tilt runs 🐻 −100 (crash) ↔ +100 🐂 (boom):

  🐻 BEAR / crash                         🐂 BULL / boom
  ─────────────────────                   ─────────────────────
  🇯🇵 Carry unwind (Japan stress)         🏗️ Hyperscaler capex momentum
  🫧 Froth (Buffett/concentration/semis)  💧 Liquidity (M2 growth)
  📊 Narrow breadth                        🟢 Broadening breadth
  😱 Extreme greed                         😀 Fear = contrarian fuel
  💳 Credit stress (HY vs IG)              ⚙️ Semis leadership intact
  📈 Rate shock (10Y spiking)              💰 GPU demand > supply*
  🔄 Circular AI financing*                📈 Earnings/revenue accel*
                                           (* = best-effort headline flags)

Everything reuses the existing keyless stack (ai_bubble, market_indicators,
japan_monitor, macro_indicators, portfolio). Missing data is skipped, never raised.
"""

import statistics
import sys

import ai_bubble
import charts
import japan_monitor
import macro_indicators
import market_indicators
import portfolio

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def factor(key, side, strength, emoji, label, detail, link=None):
    return {"key": key, "side": side, "strength": _clamp(strength),
            "emoji": emoji, "label": label, "detail": detail, "link": link}


def _series_chg(symbol, rng="1mo"):
    s = portfolio.fetch_series(symbol, range=rng, interval="1d")
    if len(s) < 2:
        return None
    return (s[-1] / s[0] - 1) * 100


# ── factor builders (each returns a factor dict or None) ──

def f_carry():
    s = japan_monitor.carry_stress()
    if s["score"] is None:
        return None
    if s["score"] >= 30:
        return factor("carry", "bear", s["score"] / 100, "🇯🇵",
                      "Carry unwind risk", f"Japan carry stress {s['score']}/100 — {s['detail']}")
    return factor("carry", "bull", (30 - s["score"]) / 60, "🇯🇵",
                  "Carry calm", f"Japan carry stress only {s['score']}/100 — funding stable")


def f_froth():
    score, label, _ = ai_bubble.froth_score()
    if score >= 50:
        return factor("froth", "bear", score / 100, "🫧",
                      "Valuation froth", f"Froth score {score}/100 — late-cycle risk")
    return factor("froth", "bull", (50 - score) / 50, "🫧",
                  "Valuations reasonable", f"Froth score {score}/100 — not stretched")


def f_breadth():
    b = market_indicators.breadth()
    val = b.get("value")
    if val is None:
        return None
    if val <= -0.5:
        return factor("breadth", "bear", _clamp(-val / 4), "📊",
                      "Narrow breadth", f"RSP−SPY {val:+.1f}% — mega-cap-led, fragile")
    if val >= 0.5:
        return factor("breadth", "bull", _clamp(val / 4), "🟢",
                      "Broadening breadth", f"RSP−SPY {val:+.1f}% — healthy participation")
    return None


def f_sentiment():
    fg = market_indicators.fear_greed()
    score = fg.get("score")
    if score is None:
        return None
    if score >= 75:
        return factor("sentiment", "bear", (score - 75) / 25, "😱",
                      "Extreme greed", f"Fear & Greed {score} — crowded, caution")
    if score <= 30:
        return factor("sentiment", "bull", (30 - score) / 30, "😀",
                      "Fear = fuel", f"Fear & Greed {score} — contrarian upside")
    return None


def f_credit():
    hy = _series_chg("HYG", "1mo")
    ig = _series_chg("LQD", "1mo")
    if hy is None or ig is None:
        return None
    rel = hy - ig  # HY underperforming IG = spreads widening = stress
    if rel <= -1.0:
        return factor("credit", "bear", _clamp(-rel / 4), "💳",
                      "Credit stress", f"HY−IG {rel:+.1f}% (1mo) — spreads widening")
    if rel >= 0.5:
        return factor("credit", "bull", _clamp(rel / 3), "💵",
                      "Credit calm", f"HY−IG {rel:+.1f}% (1mo) — risk appetite firm")
    return None


def f_rates():
    s = portfolio.fetch_series("^TNX", range="5d", interval="1d")
    if len(s) < 2:
        return None
    chg = s[-1] - s[0]  # change in 10Y yield (points) over the week
    if chg >= 0.20:
        return factor("rates", "bear", _clamp(chg / 0.6), "📈",
                      "Rate shock", f"10Y +{chg:.2f}pts in a week — pressure on multiples")
    return None


def f_liquidity():
    m2 = macro_indicators.m2_yoy()
    val = m2.get("value")
    if val is None:
        return None
    if val >= 2.0:
        return factor("liquidity", "bull", _clamp(val / 8), "💧",
                      "Liquidity rising", f"M2 {val:+.1f}% YoY — money supply expanding")
    if val <= -1.0:
        return factor("liquidity", "bear", _clamp(-val / 6), "🏜️",
                      "Liquidity draining", f"M2 {val:+.1f}% YoY — tightening")
    return None


def f_semis():
    pct = ai_bubble._pct_vs_sma("SOXX")
    if pct is None:
        return None
    if 0 <= pct <= 15:
        return factor("semis", "bull", _clamp(pct / 15), "⚙️",
                      "Semis leadership intact", f"SOXX {pct:+.1f}% vs 200d — trend healthy")
    return None


# best-effort headline flags (optional; off by default in tests)

def _headline(query):
    import news_brief
    url = f"https://news.google.com/rss/search?q={query.replace(' ', '+')}+when:3d&hl=en-US&gl=US&ceid=US:en"
    try:
        xml = news_brief.fetch_text(url, timeout=12)
        items = news_brief.parse_rss_items(xml, "Google News", "markets", limit=1)
        return items[0] if items else None
    except Exception:
        return None


def f_circular_financing():
    hit = _headline("AI circular financing OR vendor financing Nvidia OpenAI Oracle CoreWeave")
    if not hit:
        return None
    return factor("circular", "bear", 0.4, "🔄", "Circular AI financing",
                  hit["title"][:120], link=hit.get("link"))


def f_gpu_demand():
    hit = _headline("AI chip demand shortage GPU sold out capacity")
    if not hit:
        return None
    return factor("gpu", "bull", 0.4, "💰", "GPU demand > supply",
                  hit["title"][:120], link=hit.get("link"))


BUILDERS = [f_carry, f_froth, f_breadth, f_sentiment, f_credit, f_rates,
            f_liquidity, f_semis]
HEADLINE_BUILDERS = [f_circular_financing, f_gpu_demand]


# ── assembly ──

def collect_factors(include_headlines=True):
    factors = []
    for b in BUILDERS:
        try:
            f = b()
        except Exception:
            f = None
        if f:
            factors.append(f)
    if include_headlines:
        for b in HEADLINE_BUILDERS:
            try:
                f = b()
            except Exception:
                f = None
            if f:
                factors.append(f)
    return factors


def tilt(factors):
    """Net boom/crash tilt in [-100, 100] + emoji + label."""
    bull = sum(f["strength"] for f in factors if f["side"] == "bull")
    bear = sum(f["strength"] for f in factors if f["side"] == "bear")
    total = bull + bear
    net = round((bull - bear) / total * 100) if total else 0
    if net >= 40:
        emoji, label = "🟢", "BOOM tilt — risk-on"
    elif net >= 15:
        emoji, label = "🟢", "lean boom, fragile"
    elif net > -15:
        emoji, label = "🟡", "balanced / coin-flip"
    elif net > -40:
        emoji, label = "🟠", "lean crash, defensive"
    else:
        emoji, label = "🔴", "CRASH tilt — risk-off"
    return net, emoji, label


def _side(factors, side):
    return sorted([f for f in factors if f["side"] == side],
                  key=lambda f: f["strength"], reverse=True)


def _line(f):
    txt = f"{f['emoji']} **{f['label']}** · {f['detail']}"
    if f.get("link"):
        txt += f" · [link]({f['link']})"
    return txt


def case_text(factors, side):
    rows = _side(factors, side)
    if not rows:
        return "*no strong signals*"
    return "\n".join(_line(f) for f in rows)


def swing_factor(factors):
    """The single dominant signal right now — what's driving the tape."""
    if not factors:
        return "no live signals"
    top = max(factors, key=lambda f: f["strength"])
    arrow = "🐂" if top["side"] == "bull" else "🐻"
    return f"{arrow} {top['detail']}"


def tilt_gauge_url(net):
    # map [-100,100] → [0,100] for the radial gauge
    g = (net + 100) / 2
    color = charts.GREEN if net >= 15 else (charts.RED if net <= -15 else charts.YELLOW)
    return charts.gauge(round(g), color=color)


def debate_summary(include_headlines=True):
    factors = collect_factors(include_headlines=include_headlines)
    net, emoji, label = tilt(factors)
    bulls, bears = _side(factors, "bull"), _side(factors, "bear")
    return {
        "tilt": net, "emoji": emoji, "label": label,
        "factors": factors, "bull": bulls, "bear": bears,
        "top_bull": bulls[0] if bulls else None,
        "top_bear": bears[0] if bears else None,
        "swing": swing_factor(factors),
    }


def mini_section_lines(summary=None):
    """Compact 4-line block for the morning brief."""
    s = summary or debate_summary()
    tb = s["top_bull"]["detail"] if s["top_bull"] else "—"
    tr = s["top_bear"]["detail"] if s["top_bear"] else "—"
    return [
        f"⚖️ **AI BOOM vs CRASH:** {s['emoji']} {s['tilt']:+d} · {s['label']}",
        f"🐂 Top bull: {tb}",
        f"🐻 Top bear: {tr}",
        f"⚡ Swing: {s['swing']}",
    ]


if __name__ == "__main__":
    s = debate_summary(include_headlines=False)
    print("\n".join(mini_section_lines(s)))
    print("\n🐂 BULL CASE\n" + case_text(s["factors"], "bull"))
    print("\n🐻 BEAR CASE\n" + case_text(s["factors"], "bear"))
