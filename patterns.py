"""Pattern recognition for the main tracker — classic technical reads, explained.

Every detected pattern carries a plain-English `meaning` line so the brief and
dashboard never show a label Gav has to google. Detection is deliberately simple
and transparent (no ML): these are the patterns traders actually name.

  ✝️ Golden / Death Cross   50-day SMA crossing the 200-day (long-term regime flip)
  🎯 52-week high/low       within 2% of the extreme (breakout / capitulation zone)
  🗜️ Bollinger Squeeze      20-day band width in its tightest decile — big move loads
  📊 RSI extreme            RSI(14) ≥ 70 overbought / ≤ 30 oversold
  📈 Trend structure        higher-highs & higher-lows (or lower-lower) over ~6 weeks
  🔊 Volume spike           latest volume ≥ 2× its 20-day average
  🕳️ Gap                    open ≥ 1.5% away from prior close (unfinished business)

Keyless — daily candles via trade_signals.fetch_candles.
"""

import statistics
import sys

import trade_signals

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TRACKER = [
    {"sym": "SPY", "label": "S&P 500", "emoji": "🇺🇸"},
    {"sym": "QQQ", "label": "Nasdaq 100", "emoji": "🤖"},
    {"sym": "BTC-USD", "label": "Bitcoin", "emoji": "₿"},
    {"sym": "GC=F", "label": "Gold", "emoji": "🥇"},
    {"sym": "CL=F", "label": "Oil (WTI)", "emoji": "🛢️"},
]


def _pattern(inst, name, emoji, bias, detail, meaning):
    return {"sym": inst["sym"], "label": inst["label"], "inst_emoji": inst["emoji"],
            "name": name, "emoji": emoji, "bias": bias, "detail": detail,
            "meaning": meaning}


def detect_for(inst, candles):
    """All pattern hits for one instrument's daily candles."""
    hits = []
    closes, highs, lows, vols, opens = (candles["close"], candles["high"],
                                        candles["low"], candles["volume"],
                                        candles["open"])
    last = closes[-1]

    # golden / death cross (needs ~1y of data)
    if len(closes) >= 205:
        sma50 = [statistics.mean(closes[i - 50:i]) for i in range(len(closes) - 5, len(closes) + 1)]
        sma200 = [statistics.mean(closes[i - 200:i]) for i in range(len(closes) - 5, len(closes) + 1)]
        if sma50[-1] > sma200[-1] and sma50[0] <= sma200[0]:
            hits.append(_pattern(inst, "Golden Cross", "✝️", "bull",
                                 "50-day avg just crossed ABOVE the 200-day",
                                 "A long-term regime flip to bullish — historically strong forward returns."))
        elif sma50[-1] < sma200[-1] and sma50[0] >= sma200[0]:
            hits.append(_pattern(inst, "Death Cross", "💀", "bear",
                                 "50-day avg just crossed BELOW the 200-day",
                                 "Long-term momentum has rolled over — caution on new longs."))

    # 52-week high / low proximity
    lookback = min(len(closes), 252)
    hi52, lo52 = max(highs[-lookback:]), min(lows[-lookback:])
    if hi52 and (hi52 - last) / hi52 <= 0.02:
        hits.append(_pattern(inst, "At 52-week High", "🎯", "bull",
                             f"price ${last:,.0f} within 2% of ${hi52:,.0f}",
                             "Strength begets strength — breakouts from 52-week highs tend to continue, but chase with the 1% stop."))
    elif lo52 and (last - lo52) / lo52 <= 0.02:
        hits.append(_pattern(inst, "At 52-week Low", "🩸", "bear",
                             f"price ${last:,.0f} within 2% of ${lo52:,.0f}",
                             "Falling knife zone — either capitulation (bounce) or breakdown. Let a snapback signal confirm."))

    # Bollinger squeeze — 20d bandwidth in its tightest decile of the last 6 months
    if len(closes) >= 120:
        widths = []
        for i in range(20, len(closes) + 1):
            window = closes[i - 20:i]
            m = statistics.mean(window)
            sd = statistics.pstdev(window)
            widths.append((4 * sd / m) if m else 0)
        current = widths[-1]
        rank = sorted(widths[-120:])
        if current <= rank[max(0, len(rank) // 10 - 1)]:
            hits.append(_pattern(inst, "Bollinger Squeeze", "🗜️", "neutral",
                                 "20-day volatility bands at their tightest in months",
                                 "Compression precedes expansion — a big move is loading; direction unknown until it breaks."))

    # RSI extreme
    r = trade_signals.rsi(closes, 14)
    if r is not None:
        if r >= 70:
            hits.append(_pattern(inst, "RSI Overbought", "🔥", "bear",
                                 f"RSI(14) {r:.0f}",
                                 "Short-term overheated — pullback risk elevated; don't chase, wait for the reset."))
        elif r <= 30:
            hits.append(_pattern(inst, "RSI Oversold", "🧊", "bull",
                                 f"RSI(14) {r:.0f}",
                                 "Washed out — bounce candidate, especially if the bigger trend is still up."))

    # trend structure over ~6 weeks: split 30 bars into 3 windows of highs/lows
    if len(closes) >= 30:
        w = 10
        hi3 = [max(highs[-30:-20]), max(highs[-20:-10]), max(highs[-10:])]
        lo3 = [min(lows[-30:-20]), min(lows[-20:-10]), min(lows[-10:])]
        if hi3[0] < hi3[1] < hi3[2] and lo3[0] < lo3[1] < lo3[2]:
            hits.append(_pattern(inst, "Higher Highs + Higher Lows", "📈", "bull",
                                 "clean upward staircase over ~6 weeks",
                                 "Textbook uptrend structure — buy dips beats chase; trend-following signals carry more weight."))
        elif hi3[0] > hi3[1] > hi3[2] and lo3[0] > lo3[1] > lo3[2]:
            hits.append(_pattern(inst, "Lower Highs + Lower Lows", "📉", "bear",
                                 "downward staircase over ~6 weeks",
                                 "Textbook downtrend — rallies are for selling until the structure breaks."))

    # volume spike
    if len(vols) >= 21:
        avg = statistics.mean(vols[-21:-1])
        if avg and vols[-1] >= 2 * avg:
            hits.append(_pattern(inst, "Volume Spike", "🔊", "neutral",
                                 f"{vols[-1] / avg:.1f}× the 20-day average volume",
                                 "Someone big is active — volume validates whatever price is doing today."))

    # gap
    if len(closes) >= 2 and opens[-1] and closes[-2]:
        gap = (opens[-1] - closes[-2]) / closes[-2] * 100
        if abs(gap) >= 1.5:
            direction = "up" if gap > 0 else "down"
            hits.append(_pattern(inst, f"Gap {direction}", "🕳️", "bull" if gap > 0 else "bear",
                                 f"opened {gap:+.1f}% vs prior close",
                                 "Gaps often get 'filled' — a magnet back to the prior close; unfilled gaps signal real strength."))
    return hits


def detect_all(fetch=None):
    """Pattern hits across the whole tracker. Never raises."""
    fetch = fetch or trade_signals.fetch_candles
    hits = []
    for inst in TRACKER:
        try:
            candles = fetch(inst["sym"], range="1y", interval="1d")
            if candles:
                hits.extend(detect_for(inst, candles))
        except Exception:
            continue
    return hits


BIAS_CHIP = {"bull": "🟢", "bear": "🔴", "neutral": "🟡"}


def pattern_lines(hits=None, limit=10):
    hits = detect_all() if hits is None else hits
    if not hits:
        return ["⚪ No notable patterns on the tracker right now."]
    lines = []
    for h in hits[:limit]:
        lines.append(f"{BIAS_CHIP.get(h['bias'], '⚪')} {h['inst_emoji']} **{h['label']}** · "
                     f"{h['emoji']} **{h['name']}** — {h['detail']}\n"
                     f"   ↳ *{h['meaning']}*")
    return lines


def patterns_field(hits=None, limit=6):
    return {"name": "🧩 Patterns recognized",
            "value": "\n".join(pattern_lines(hits, limit))[:1024],
            "inline": False}


if __name__ == "__main__":
    for line in pattern_lines():
        print(line)
