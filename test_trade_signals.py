"""Offline tests for the trade-signals engine (synthetic candles, no network)."""

import math
import unittest

import trade_signals


def make_candles(closes, volumes=None, spread=0.5):
    n = len(closes)
    volumes = volumes or [1000] * n
    return {
        "ts": list(range(1700000000, 1700000000 + n * 60, 60)),
        "open": [c - 0.1 for c in closes],
        "high": [c + spread for c in closes],
        "low": [c - spread for c in closes],
        "close": list(closes),
        "volume": list(volumes),
    }


def flat_then_crash(base=100.0, n=60, crash_pct=3.0):
    """Sideways tape, then a sharp multi-bar dump — a snapback long setup."""
    closes = [base + math.sin(i / 3) * 0.15 for i in range(n - 4)]
    last = closes[-1]
    for step in (0.4, 0.75, 0.95, 1.0):
        closes.append(last * (1 - crash_pct / 100 * step))
    return closes


class TestIndicators(unittest.TestCase):
    def test_rsi_bounds(self):
        up = trade_signals.rsi([float(i) for i in range(1, 40)], 14)
        down = trade_signals.rsi([float(40 - i) for i in range(1, 40)], 14)
        self.assertGreater(up, 90)
        self.assertLess(down, 10)

    def test_zscore_stretch(self):
        closes = flat_then_crash()
        z = trade_signals.zscore(closes, 20)
        self.assertLess(z, -1.5)

    def test_atr_positive(self):
        candles = make_candles([100 + i * 0.1 for i in range(40)])
        self.assertGreater(trade_signals.atr(candles), 0)

    def test_adx_trending_vs_flat(self):
        trend = make_candles([100 + i for i in range(80)])
        flat = make_candles([100 + math.sin(i) * 0.2 for i in range(80)])
        self.assertGreater(trade_signals.adx(trend), 40)
        self.assertLess(trade_signals.adx(flat), 30)


class TestRisk(unittest.TestCase):
    def setUp(self):
        self.cfg = trade_signals.load_config()
        self.cfg["account_size"] = 10000

    def test_hard_stop_is_one_percent(self):
        self.assertAlmostEqual(trade_signals.stops_for(100, "long", 1.0), 99.0)
        self.assertAlmostEqual(trade_signals.stops_for(100, "short", 1.0), 101.0)

    def test_size_shrinks_with_volatility(self):
        calm = trade_signals.position_size(100, 0.15, self.cfg, target_atr_pct=0.30)
        wild = trade_signals.position_size(100, 1.20, self.cfg, target_atr_pct=0.30)
        self.assertGreater(calm["notional"], wild["notional"])
        self.assertLessEqual(calm["notional"], self.cfg["account_size"])

    def test_vol_scalar_clamped(self):
        crazy = trade_signals.position_size(100, 50.0, self.cfg, target_atr_pct=0.30)
        self.assertGreaterEqual(crazy["vol_scalar"], self.cfg["vol_scalar_min"])


class TestStrategies(unittest.TestCase):
    def test_mean_reversion_fires_on_crash(self):
        candles = make_candles(flat_then_crash())

        def fake_fetch(sym, range="5d", interval="15m"):
            return candles

        signals, states = trade_signals.scan_mean_reversion(fetch=fake_fetch)
        self.assertTrue(signals, "crash tape should trigger a snapback long")
        self.assertTrue(all(s["side"] == "long" for s in signals))
        for s in signals:
            self.assertAlmostEqual(s["stop"], s["entry"] * 0.99, places=2)

    def test_breakout_needs_volume(self):
        base = [100 + math.sin(i / 4) for i in range(40)]
        breakout = base + [103.5]
        quiet = make_candles(breakout, volumes=[1000] * 41)
        loud = make_candles(breakout, volumes=[1000] * 40 + [2500])

        def fetch_quiet(sym, **kw):
            return quiet

        def fetch_loud(sym, **kw):
            return loud

        s_quiet, _ = trade_signals.scan_breakout(fetch=fetch_quiet)
        s_loud, _ = trade_signals.scan_breakout(fetch=fetch_loud)
        self.assertFalse(s_quiet, "no volume confirm -> no signal")
        self.assertTrue(s_loud, "volume-confirmed breakout should fire")
        self.assertEqual(s_loud[0]["side"], "long")

    def test_trend_states(self):
        up = make_candles([100 + i * 0.8 for i in range(160)])

        def fetch_up(sym, **kw):
            return up

        _, states = trade_signals.scan_trend(fetch=fetch_up)
        self.assertTrue(all("UPTREND" in s["state"] or "CROSS" in s["state"]
                            for s in states))


class TestAntiSpam(unittest.TestCase):
    def test_same_bar_posts_once(self):
        sig = {"strategy": "breakout", "sym": "BTC-USD", "side": "long", "bar_ts": 123}
        state = {}
        first = trade_signals.fresh_signals([dict(sig)], state=state, persist=False)
        second = trade_signals.fresh_signals([dict(sig)], state=state, persist=False)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)


class TestPresentation(unittest.TestCase):
    def test_signals_embed_batches(self):
        cfg = trade_signals.load_config()
        candles = make_candles([100.0] * 30)
        sig = trade_signals._signal("mean_reversion",
                                    {"sym": "SPY", "label": "S&P 500 (SPY)", "emoji": "🇺🇸"},
                                    "long", 100.0, 101.0, candles, 0.3,
                                    "test", cfg, 0.3)
        e = trade_signals.signals_embed([sig, sig])
        self.assertIn("TRADE SIGNALS", e["title"])
        self.assertIn("hard", e["description"].lower())


if __name__ == "__main__":
    unittest.main()
