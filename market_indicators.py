"""Professional market indicators for the Limitless brief — all keyless.

Pulls the handful of cross-asset gauges that actually move markets and frames each
with an emoji status + an optional chart image:

  😱 Sentiment   — CNN Fear & Greed (equity) + crypto Fear & Greed + VIX
  🏦 Rates       — 10Y, 2Y, the 10Y-2Y curve (inversion flag) + DXY dollar
  🛢️ Commodities — gold, WTI oil, copper (Dr. Copper)
  📊 Breadth     — equal-weight vs cap-weight S&P (RSP/SPY) = concentration read

Sources: Yahoo Finance v8 (via portfolio.fetch_quote/fetch_series) and CNN's public
Fear & Greed JSON (browser headers required) + alternative.me crypto index. No keys.
"""

import json
import statistics
import sys
import urllib.request

import charts
import portfolio

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CNN_FNG = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
CRYPTO_FNG = "https://api.alternative.me/fng/?limit=1"

# CNN returns 418 for non-browser clients; these headers make it serve JSON.
BROWSER = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Origin": "https://edition.cnn.com",
    "Referer": "https://edition.cnn.com/",
}


def _get_json(url, headers):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


# ── sentiment ──

def _fng_emoji(score):
    if score is None:
        return "⚪"
    if score >= 75:
        return "🤑"   # extreme greed
    if score >= 55:
        return "🟢"   # greed
    if score >= 45:
        return "🟡"   # neutral
    if score >= 25:
        return "🟠"   # fear
    return "😱"        # extreme fear


def fear_greed():
    """CNN equity Fear & Greed {score, rating, emoji, source}. Falls back to a
    VIX-derived proxy if CNN is unreachable."""
    try:
        data = _get_json(CNN_FNG, BROWSER)
        fg = data.get("fear_and_greed", {})
        score = round(float(fg.get("score")))
        rating = str(fg.get("rating", "")).title()
        return {"score": score, "rating": rating, "emoji": _fng_emoji(score), "source": "CNN"}
    except Exception:
        q = portfolio.fetch_quote("^VIX")
        vix = q["price"] if q else 20
        score = max(0, min(100, round(110 - vix * 2.5)))
        return {"score": score, "rating": "VIX-derived", "emoji": _fng_emoji(score), "source": "VIX"}


def crypto_fear_greed():
    try:
        data = _get_json(CRYPTO_FNG, {"User-Agent": "Alfred-Founder-OS/1.0"})
        item = data["data"][0]
        score = int(item["value"])
        return {"score": score, "rating": item.get("value_classification", ""), "emoji": _fng_emoji(score)}
    except Exception:
        return {"score": None, "rating": "n/a", "emoji": "⚪"}


# ── generic quote row ──

def _row(label, sym, fmt="{:.2f}", invert=False, show_pct=True):
    q = portfolio.fetch_quote(sym)
    if not q:
        return {"label": label, "text": f"⚪ **{label}** · n/a", "value": None, "pct": None}
    pct = q["pct"]
    # invert=True → a drop is "good" (e.g. VIX falling), flip the marker
    marker = portfolio._marker(-pct if invert else pct)
    val = fmt.format(q["price"])
    text = f"{marker} **{label}** · {val}"
    if show_pct:
        text += f" · `{pct:+.2f}%`"
    return {"label": label, "text": text, "value": q["price"], "pct": pct}


# ── rates & curve ──

def rates():
    ten = portfolio.fetch_quote("^TNX")
    two = portfolio.fetch_quote("2YY=F")
    spread = (ten["price"] - two["price"]) if (ten and two) else None
    inv = (spread is not None and spread < 0)
    rows = [
        _row("10Y Yield", "^TNX", "{:.2f}%"),
        _row("2Y Yield", "2YY=F", "{:.2f}%"),
        _row("DXY Dollar", "DX-Y.NYB", "{:.2f}"),
    ]
    if spread is not None:
        flag = "🚩 INVERTED" if inv else "🟢 normal"
        rows.insert(2, {"label": "10Y-2Y Curve",
                        "text": f"{'🔴' if inv else '🟢'} **10Y-2Y Curve** · `{spread:+.2f}` · {flag}",
                        "value": spread, "pct": None})
    return rows


def commodities():
    return [
        _row("Gold", "GC=F", "${:,.0f}"),
        _row("WTI Oil", "CL=F", "${:.2f}"),
        _row("Copper", "HG=F", "${:.2f}"),
    ]


def breadth():
    """RSP/SPY 1-month relative move. RSP outperforming = broadening (healthy);
    SPY outperforming = narrow, mega-cap-led market (concentration risk)."""
    rsp = portfolio.fetch_series("RSP")
    spy = portfolio.fetch_series("SPY")
    if len(rsp) < 2 or len(spy) < 2:
        return {"text": "⚪ **Breadth** · n/a", "value": None}
    rsp_chg = (rsp[-1] / rsp[0] - 1) * 100
    spy_chg = (spy[-1] / spy[0] - 1) * 100
    diff = rsp_chg - spy_chg
    if diff >= 0.5:
        emoji, read = "🟢", "broadening (healthy)"
    elif diff <= -0.5:
        emoji, read = "🔴", "narrow / mega-cap-led"
    else:
        emoji, read = "🟡", "mixed"
    return {"text": f"{emoji} **Breadth (RSP vs SPY, 1mo)** · `{diff:+.2f}%` · {read}",
            "value": diff}


# ── volatility ──

def _vix_regime(vix):
    if vix is None:
        return "⚪", "n/a"
    if vix < 13:
        return "🟢", "calm"
    if vix < 20:
        return "🟡", "normal"
    if vix < 30:
        return "🟠", "elevated"
    return "🔴", "high stress"


def realized_vol(yf_symbol, lookback=21):
    """Annualized realized volatility (%) from the last ~month of daily moves."""
    s = portfolio.fetch_series(yf_symbol, range="3mo", interval="1d")
    if len(s) < lookback + 1:
        return None
    window = s[-(lookback + 1):]
    rets = [window[i] / window[i - 1] - 1 for i in range(1, len(window))]
    if len(rets) < 2:
        return None
    return statistics.pstdev(rets) * (252 ** 0.5) * 100


def volatility(top_n=3):
    """Market VIX regime + the most volatile of Gav's holdings."""
    q = portfolio.fetch_quote("^VIX")
    vix = q["price"] if q else None
    emoji, regime = _vix_regime(vix)
    ranked = []
    for h in portfolio.all_holdings():
        rv = realized_vol(h.get("yf") or h["sym"])
        if rv is not None:
            ranked.append((h["sym"], rv))
    ranked.sort(key=lambda t: t[1], reverse=True)
    return {"vix": vix, "emoji": emoji, "regime": regime, "top": ranked[:top_n]}


def volatility_field():
    v = volatility()
    vix_txt = f"{v['emoji']} **VIX {v['vix']:.1f}** · {v['regime']}" if v["vix"] else "⚪ VIX n/a"
    movers = " · ".join(f"**{s}** {rv:.0f}%" for s, rv in v["top"]) or "—"
    body = f"{vix_txt}\n🎢 **Most volatile holdings (annualized):** {movers}"
    return {"name": "📉 Volatility", "value": body[:1024], "inline": False}


# ── assembly ──

def fear_gauge_url():
    fg = fear_greed()
    return charts.gauge(fg["score"])


def build_indicators():
    """Return a dict of grouped rows + the equity F&G for the brief."""
    fg = fear_greed()
    cfg = crypto_fear_greed()
    vix = _row("VIX", "^VIX", "{:.2f}", invert=True)
    sentiment = [
        f"{fg['emoji']} **Fear & Greed (stocks)** · **{fg['score']}** · {fg['rating']} ({fg['source']})",
        f"{cfg['emoji']} **Fear & Greed (crypto)** · **{cfg['score']}** · {cfg['rating']}",
        vix["text"],
    ]
    return {
        "fear_greed": fg,
        "sentiment": sentiment,
        "rates": [r["text"] for r in rates()],
        "commodities": [r["text"] for r in commodities()],
        "breadth": breadth()["text"],
    }


def indicator_fields():
    """Discord embed fields for the indicators page."""
    data = build_indicators()
    return [
        {"name": "😱 Sentiment", "value": "\n".join(data["sentiment"])[:1024], "inline": False},
        {"name": "🏦 Rates & Dollar", "value": "\n".join(data["rates"])[:1024], "inline": False},
        {"name": "🛢️ Commodities", "value": "\n".join(data["commodities"])[:1024], "inline": False},
        {"name": "📊 Breadth", "value": data["breadth"][:1024], "inline": False},
    ], data["fear_greed"]


if __name__ == "__main__":
    data = build_indicators()
    print("F&G gauge:", fear_gauge_url())
    print("\n😱 Sentiment\n" + "\n".join(data["sentiment"]))
    print("\n🏦 Rates\n" + "\n".join(data["rates"]))
    print("\n🛢️ Commodities\n" + "\n".join(data["commodities"]))
    print("\n📊 " + data["breadth"])
