"""Trade Signals engine — Gav's main tracker + three rule-based strategies.

Instruments (the "main tracker"):
  🇺🇸 S&P 500 (SPY)      mean reversion · 15-minute candles
  🤖 Nasdaq 100 (QQQ)    mean reversion · 15-minute candles
  ₿  Bitcoin (BTC-USD)   momentum breakout · 1-hour candles
  🥇 Gold (GC=F)          trend following · daily candles
  🛢️ Oil WTI (CL=F)       trend following · daily candles

Strategies (classic retail-proven baselines, tunable in signals_config.json):
  Mean reversion  — 20-bar Bollinger z-score ≤ −2 AND RSI(3) ≤ 20 → LONG snapback
                    (mirror for shorts). Target = the 20-bar average (the snap).
  Breakout        — close crosses the prior 24-bar Donchian high/low with volume
                    ≥ 1.3× its 20-bar average. Target = entry ± 2×ATR(14).
  Trend following — EMA20 vs EMA50 with ADX(14) ≥ 20 filter. A fresh cross is the
                    signal; otherwise the state (uptrend/downtrend/chop) is shown.

Risk rules (non-negotiable, applied to every card):
  · HARD STOP 1% from entry. No exceptions, ever.
  · Position size scales with volatility: quiet tape = bigger, wild tape = smaller.
    notional = account × (risk% ÷ stop%) × vol_scalar, capped at the account size.
    vol_scalar = clamp(target_ATR% ÷ current_ATR%, 0.25 … 1.50)

Keyless (Yahoo v8 chart API, same as portfolio.py). State in signals_state.json
prevents the same bar from being posted twice — no spam.
"""

import json
import statistics
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
CONFIG_FILE = HERE / "signals_config.json"
STATE_FILE = HERE / "signals_state.json"

CANDLES_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
               "?range={range}&interval={interval}")
UA = {"User-Agent": "Mozilla/5.0 (Alfred-Founder-OS)"}

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


DEFAULT_CONFIG = {
    "_comment": "Gav's signals engine settings. Edit numbers here — no code change needed.",
    "account_size": 10000,
    "risk_pct": 1.0,          # % of account at risk per trade
    "stop_pct": 1.0,          # HARD stop distance from entry, % — no exceptions
    "vol_scalar_min": 0.25,
    "vol_scalar_max": 1.5,
    "mean_reversion": {
        "instruments": [
            {"sym": "SPY", "label": "S&P 500 (SPY)", "emoji": "🇺🇸"},
            {"sym": "QQQ", "label": "Nasdaq 100 (QQQ)", "emoji": "🤖"},
        ],
        "interval": "15m", "range": "5d",
        "boll_window": 20, "z_entry": 2.0,
        "rsi_period": 3, "rsi_long": 20, "rsi_short": 80,
        "target_atr_pct": 0.30,
    },
    "breakout": {
        "instruments": [
            {"sym": "BTC-USD", "label": "Bitcoin", "emoji": "₿"},
        ],
        "interval": "1h", "range": "10d",
        "donchian": 24, "vol_confirm": 1.3, "atr_target_mult": 2.0,
        "target_atr_pct": 0.80,
    },
    "trend": {
        "instruments": [
            {"sym": "GC=F", "label": "Gold", "emoji": "🥇"},
            {"sym": "CL=F", "label": "Oil (WTI)", "emoji": "🛢️"},
        ],
        "interval": "1d", "range": "6mo",
        "ema_fast": 20, "ema_slow": 50, "adx_min": 20,
        "target_atr_pct": 1.50,
    },
}


def load_config():
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        cfg = {}
    merged = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
    for key, value in cfg.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = value
    return merged


def _load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


# ── candles ──

def fetch_candles(sym, range="5d", interval="15m"):
    """OHLCV dict of aligned lists (Nones dropped), oldest→newest, or None."""
    url = CANDLES_URL.format(sym=urllib.parse.quote(sym), range=range, interval=interval)
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        result = data["chart"]["result"][0]
        quote = result["indicators"]["quote"][0]
        ts = result.get("timestamp") or []
        rows = [
            (t, o, h, l, c, v)
            for t, o, h, l, c, v in zip(ts, quote["open"], quote["high"],
                                        quote["low"], quote["close"], quote["volume"])
            if c is not None and h is not None and l is not None
        ]
        if not rows:
            return None
        t, o, h, l, c, v = zip(*rows)
        return {"ts": list(t), "open": list(o), "high": list(h),
                "low": list(l), "close": list(c),
                "volume": [x or 0 for x in v]}
    except Exception:
        return None


# ── indicators (pure functions on lists) ──

def sma(values, window):
    if len(values) < window:
        return None
    return statistics.mean(values[-window:])


def ema_series(values, window):
    if len(values) < window:
        return []
    k = 2 / (window + 1)
    out = [statistics.mean(values[:window])]
    for value in values[window:]:
        out.append(value * k + out[-1] * (1 - k))
    return out


def rsi(values, period=14):
    if len(values) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(values)):
        chg = values[i] - values[i - 1]
        gains.append(max(chg, 0.0))
        losses.append(max(-chg, 0.0))
    avg_gain = statistics.mean(gains[:period])
    avg_loss = statistics.mean(losses[:period])
    for g, l in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - 100 / (1 + rs)


def atr(candles, period=14):
    h, l, c = candles["high"], candles["low"], candles["close"]
    if len(c) < period + 1:
        return None
    trs = []
    for i in range(1, len(c)):
        trs.append(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])))
    value = statistics.mean(trs[:period])
    for tr in trs[period:]:
        value = (value * (period - 1) + tr) / period
    return value


def adx(candles, period=14):
    """Wilder ADX. Returns None with insufficient data."""
    h, l, c = candles["high"], candles["low"], candles["close"]
    if len(c) < period * 2 + 1:
        return None
    plus_dm, minus_dm, trs = [], [], []
    for i in range(1, len(c)):
        up, down = h[i] - h[i - 1], l[i - 1] - l[i]
        plus_dm.append(up if (up > down and up > 0) else 0.0)
        minus_dm.append(down if (down > up and down > 0) else 0.0)
        trs.append(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])))

    def _wilder(seq):
        smoothed = [sum(seq[:period])]
        for value in seq[period:]:
            smoothed.append(smoothed[-1] - smoothed[-1] / period + value)
        return smoothed

    tr_s, pdm_s, mdm_s = _wilder(trs), _wilder(plus_dm), _wilder(minus_dm)
    dxs = []
    for tr_v, p, m in zip(tr_s, pdm_s, mdm_s):
        if not tr_v:
            continue
        pdi, mdi = 100 * p / tr_v, 100 * m / tr_v
        if pdi + mdi:
            dxs.append(100 * abs(pdi - mdi) / (pdi + mdi))
    if len(dxs) < period:
        return None
    value = statistics.mean(dxs[:period])
    for dx in dxs[period:]:
        value = (value * (period - 1) + dx) / period
    return value


def zscore(values, window=20):
    if len(values) < window:
        return None
    sample = values[-window:]
    mean = statistics.mean(sample)
    stdev = statistics.pstdev(sample)
    if not stdev:
        return 0.0
    return (values[-1] - mean) / stdev


# ── risk / position sizing ──

def position_size(entry, atr_pct, cfg=None, target_atr_pct=1.0):
    """Volatility-adjusted size honoring the hard 1% stop.

    Risking risk% of the account with a stop stop% away implies a baseline
    notional of account × (risk% ÷ stop%). The vol scalar then shrinks size when
    the tape is wilder than normal (ATR% above target) and grows it (capped)
    when it's quieter. Notional is finally capped at the account size (no
    implicit leverage)."""
    cfg = cfg or load_config()
    account = float(cfg["account_size"])
    risk_pct = float(cfg["risk_pct"])
    stop_pct = float(cfg["stop_pct"])
    if atr_pct and atr_pct > 0:
        scalar = target_atr_pct / atr_pct
    else:
        scalar = 1.0
    scalar = max(cfg["vol_scalar_min"], min(cfg["vol_scalar_max"], scalar))
    notional = min(account * (risk_pct / stop_pct) * scalar, account)
    units = notional / entry if entry else 0.0
    return {
        "notional": round(notional, 2),
        "units": round(units, 6),
        "risk_usd": round(notional * stop_pct / 100, 2),
        "vol_scalar": round(scalar, 2),
    }


def stops_for(entry, side, stop_pct):
    if side == "long":
        return entry * (1 - stop_pct / 100)
    return entry * (1 + stop_pct / 100)


# ── strategies ──

def _signal(strategy, inst, side, entry, target, candles, atr_pct, note, cfg,
            target_atr_pct):
    stop_pct = float(cfg["stop_pct"])
    size = position_size(entry, atr_pct, cfg, target_atr_pct)
    return {
        "strategy": strategy,
        "sym": inst["sym"],
        "label": inst["label"],
        "emoji": inst.get("emoji", "📈"),
        "side": side,
        "entry": round(entry, 4),
        "stop": round(stops_for(entry, side, stop_pct), 4),
        "target": round(target, 4) if target else None,
        "atr_pct": round(atr_pct, 3) if atr_pct else None,
        "size": size,
        "note": note,
        "bar_ts": candles["ts"][-1],
        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def scan_mean_reversion(cfg=None, fetch=fetch_candles):
    """SPY/QQQ 15-minute snapback: stretched + washed-out short-term = fade it."""
    cfg = cfg or load_config()
    p = cfg["mean_reversion"]
    signals, states = [], []
    for inst in p["instruments"]:
        candles = fetch(inst["sym"], range=p["range"], interval=p["interval"])
        if not candles or len(candles["close"]) < p["boll_window"] * 2:
            states.append({**inst, "state": "no data", "z": None, "rsi": None})
            continue
        closes = candles["close"]
        z = zscore(closes, p["boll_window"])
        r = rsi(closes, p["rsi_period"])
        a = atr(candles, 14)
        atr_pct = (a / closes[-1] * 100) if a else None
        mid = sma(closes, p["boll_window"])
        state = {**inst, "state": "in range", "z": round(z, 2) if z is not None else None,
                 "rsi": round(r, 1) if r is not None else None, "price": closes[-1],
                 "atr_pct": round(atr_pct, 3) if atr_pct else None}
        if z is not None and r is not None:
            if z <= -p["z_entry"] and r <= p["rsi_long"]:
                state["state"] = "LONG snapback"
                signals.append(_signal(
                    "mean_reversion", inst, "long", closes[-1], mid, candles, atr_pct,
                    f"15m stretch: z {z:+.2f}, RSI({p['rsi_period']}) {r:.0f} — washed out, "
                    f"snapback target is the 20-bar average", cfg, p["target_atr_pct"]))
            elif z >= p["z_entry"] and r >= p["rsi_short"]:
                state["state"] = "SHORT fade"
                signals.append(_signal(
                    "mean_reversion", inst, "short", closes[-1], mid, candles, atr_pct,
                    f"15m stretch: z {z:+.2f}, RSI({p['rsi_period']}) {r:.0f} — overheated, "
                    f"fade back to the 20-bar average", cfg, p["target_atr_pct"]))
            elif abs(z) >= p["z_entry"] * 0.75:
                state["state"] = "stretching…"
        states.append(state)
    return signals, states


def scan_breakout(cfg=None, fetch=fetch_candles):
    """BTC 1-hour momentum breakout of the prior 24-bar Donchian channel."""
    cfg = cfg or load_config()
    p = cfg["breakout"]
    signals, states = [], []
    for inst in p["instruments"]:
        candles = fetch(inst["sym"], range=p["range"], interval=p["interval"])
        n = p["donchian"]
        if not candles or len(candles["close"]) < n + 2:
            states.append({**inst, "state": "no data"})
            continue
        closes, highs, lows, vols = (candles["close"], candles["high"],
                                     candles["low"], candles["volume"])
        prior_high = max(highs[-(n + 1):-1])
        prior_low = min(lows[-(n + 1):-1])
        last = closes[-1]
        vol_avg = statistics.mean(vols[-21:-1]) if len(vols) >= 21 else None
        vol_ok = bool(vol_avg and vols[-1] >= p["vol_confirm"] * vol_avg)
        a = atr(candles, 14)
        atr_pct = (a / last * 100) if a else None
        state = {**inst, "price": last, "hi": prior_high, "lo": prior_low,
                 "vol_ok": vol_ok, "atr_pct": round(atr_pct, 3) if atr_pct else None,
                 "state": "inside channel"}
        room_up = (prior_high - last) / last * 100
        if last > prior_high:
            state["state"] = "BREAKOUT ↑" + ("" if vol_ok else " (weak volume)")
            if vol_ok:
                target = last + (a or 0) * p["atr_target_mult"]
                signals.append(_signal(
                    "breakout", inst, "long", last, target, candles, atr_pct,
                    f"1h close above the 24-bar high ${prior_high:,.0f} on "
                    f"{vols[-1] / vol_avg:.1f}× volume — momentum long", cfg,
                    p["target_atr_pct"]))
        elif last < prior_low:
            state["state"] = "BREAKDOWN ↓" + ("" if vol_ok else " (weak volume)")
            if vol_ok:
                target = last - (a or 0) * p["atr_target_mult"]
                signals.append(_signal(
                    "breakout", inst, "short", last, target, candles, atr_pct,
                    f"1h close below the 24-bar low ${prior_low:,.0f} on "
                    f"{vols[-1] / vol_avg:.1f}× volume — momentum short", cfg,
                    p["target_atr_pct"]))
        elif 0 <= room_up <= 0.5:
            state["state"] = "coiled near highs"
        states.append(state)
    return signals, states


def scan_trend(cfg=None, fetch=fetch_candles):
    """Gold/oil daily trend following: EMA20/EMA50 cross with ADX strength filter."""
    cfg = cfg or load_config()
    p = cfg["trend"]
    signals, states = [], []
    for inst in p["instruments"]:
        candles = fetch(inst["sym"], range=p["range"], interval=p["interval"])
        if not candles or len(candles["close"]) < p["ema_slow"] + 5:
            states.append({**inst, "state": "no data"})
            continue
        closes = candles["close"]
        fast = ema_series(closes, p["ema_fast"])
        slow = ema_series(closes, p["ema_slow"])
        k = min(len(fast), len(slow))
        fast, slow = fast[-k:], slow[-k:]
        strength = adx(candles, 14)
        a = atr(candles, 14)
        atr_pct = (a / closes[-1] * 100) if a else None
        above_now, above_prev = fast[-1] > slow[-1], fast[-2] > slow[-2]
        trending = bool(strength and strength >= p["adx_min"])
        if above_now and trending:
            trend_state = "UPTREND"
        elif not above_now and trending:
            trend_state = "DOWNTREND"
        else:
            trend_state = "chop (no trend)"
        state = {**inst, "price": closes[-1], "state": trend_state,
                 "adx": round(strength, 1) if strength else None,
                 "atr_pct": round(atr_pct, 3) if atr_pct else None}
        if above_now != above_prev and trending:
            side = "long" if above_now else "short"
            arrow = "↑" if above_now else "↓"
            state["state"] = f"FRESH CROSS {arrow}"
            signals.append(_signal(
                "trend", inst, side, closes[-1], None, candles, atr_pct,
                f"EMA{p['ema_fast']} crossed {'above' if above_now else 'below'} "
                f"EMA{p['ema_slow']} with ADX {strength:.0f} — ride the trend, "
                f"trail the stop", cfg, p["target_atr_pct"]))
        states.append(state)
    return signals, states


# ── orchestration ──

def scan_all(cfg=None, fetch=fetch_candles):
    """All strategies → (signals, states). Never raises."""
    cfg = cfg or load_config()
    signals, states = [], []
    for scanner in (scan_mean_reversion, scan_breakout, scan_trend):
        try:
            s, st = scanner(cfg, fetch)
            signals.extend(s)
            states.extend(st)
        except Exception:
            continue
    return signals, states


def fresh_signals(signals, state=None, persist=True):
    """Drop signals already posted for the same bar (anti-spam)."""
    state = _load_state() if state is None else state
    fresh = []
    for sig in signals:
        key = f"{sig['strategy']}:{sig['sym']}:{sig['side']}"
        if state.get(key) == sig["bar_ts"]:
            continue
        state[key] = sig["bar_ts"]
        fresh.append(sig)
    if persist and fresh:
        _save_state(state)
    return fresh


def due_scans(now=None, tick_state=None):
    """Which strategy groups are due at `now`. Called every minute by the bot.

    mean_reversion → every 15 min during US cash session
    breakout       → every hour, 24/7 (crypto never sleeps)
    trend          → once per day after the close (16:15 local)"""
    from founder_scheduler import is_market_hours
    now = now or datetime.now()
    tick_state = tick_state if tick_state is not None else {}
    due = []
    stamp15 = now.strftime("%Y-%m-%d %H:") + f"{(now.minute // 15) * 15:02d}"
    if is_market_hours(now) and tick_state.get("mr") != stamp15 and now.minute % 15 == 0:
        tick_state["mr"] = stamp15
        due.append("mean_reversion")
    stamp1h = now.strftime("%Y-%m-%d %H")
    if tick_state.get("bo") != stamp1h and now.minute < 2:
        tick_state["bo"] = stamp1h
        due.append("breakout")
    stamp1d = now.strftime("%Y-%m-%d")
    if (now.hour, now.minute) >= (16, 15) and tick_state.get("tr") != stamp1d and now.weekday() < 5:
        tick_state["tr"] = stamp1d
        due.append("trend")
    return due


SCANNERS = {
    "mean_reversion": scan_mean_reversion,
    "breakout": scan_breakout,
    "trend": scan_trend,
}


# ── presentation ──

STRATEGY_NAMES = {
    "mean_reversion": "Mean Reversion · 15m snapback",
    "breakout": "Momentum Breakout · 1h",
    "trend": "Trend Following · daily",
}

RISK_FOOTER = ("Every card: HARD 1% stop from entry — no exceptions. "
               "Size is volatility-adjusted (wilder tape = smaller size).")


def signal_lines(sig):
    side = "🟢 LONG" if sig["side"] == "long" else "🔴 SHORT"
    money = "${:,.2f}".format
    lines = [
        f"{sig['emoji']} **{sig['label']}** · {side} · *{STRATEGY_NAMES[sig['strategy']]}*",
        f"→ {sig['note']}",
        f"**Entry** {money(sig['entry'])} · **Stop** {money(sig['stop'])} (−1% hard) · "
        + (f"**Target** {money(sig['target'])}" if sig["target"] else "**Target** trail the trend"),
        f"**Size** {money(sig['size']['notional'])} ({sig['size']['units']:g} units) · "
        f"risk ${sig['size']['risk_usd']:,.0f} · vol scalar ×{sig['size']['vol_scalar']}",
    ]
    return lines


def signals_embed(signals):
    """One embed for a batch of fresh signals (never one post per signal)."""
    from discord_lib import embed
    body = "\n\n".join("\n".join(signal_lines(s)) for s in signals)
    return embed(
        title=f"⚡ TRADE SIGNAL{'S' if len(signals) != 1 else ''}",
        description=body[:3900],
        color=0x22D3EE,
        fields=[{"name": "🛡️ Risk rules", "value": RISK_FOOTER, "inline": False}],
        footer="Limitless · Alfred · signals engine — not financial advice",
        timestamp=True,
    )


def _state_chip(state_text):
    text = state_text or ""
    if any(k in text for k in ("LONG", "BREAKOUT", "UPTREND", "FRESH CROSS ↑")):
        return "🟢"
    if any(k in text for k in ("SHORT", "BREAKDOWN", "DOWNTREND", "FRESH CROSS ↓")):
        return "🔴"
    if any(k in text for k in ("stretch", "coiled")):
        return "🟡"
    return "⚪"


def tracker_lines(states=None):
    """Main-tracker block: one line per instrument with live strategy state."""
    if states is None:
        _, states = scan_all()
    lines = []
    for st in states:
        price = st.get("price")
        price_txt = f"${price:,.2f}" if price else "n/a"
        extra = ""
        if st.get("z") is not None:
            extra = f" · z `{st['z']:+.2f}` RSI `{st.get('rsi')}`"
        elif st.get("adx") is not None:
            extra = f" · ADX `{st['adx']}`"
        elif "hi" in st:
            extra = f" · channel ${st['lo']:,.0f}–${st['hi']:,.0f}"
        lines.append(f"{_state_chip(st.get('state'))} {st.get('emoji', '📈')} "
                     f"**{st['label']}** · {price_txt} · {st['state']}{extra}")
    return lines


def tracker_field(states=None):
    return {"name": "🎛️ Main Tracker — strategy state",
            "value": "\n".join(tracker_lines(states))[:1024] or "no data",
            "inline": False}


if __name__ == "__main__":
    signals, states = scan_all()
    print("MAIN TRACKER")
    for line in tracker_lines(states):
        print(" ", line)
    print(f"\nSIGNALS NOW: {len(signals)}")
    for sig in signals:
        print()
        for line in signal_lines(sig):
            print(" ", line)
