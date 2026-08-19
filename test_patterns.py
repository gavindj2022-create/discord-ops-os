"""Offline tests for pattern recognition (synthetic daily candles)."""

import math
import unittest

import patterns


def make_candles(closes, volumes=None):
    n = len(closes)
    volumes = volumes or [1_000_000] * n
    return {
        "ts": list(range(n)),
        "open": [c * 0.999 for c in closes],
        "high": [c * 1.005 for c in closes],
        "low": [c * 0.995 for c in closes],
        "close": list(closes),
        "volume": list(volumes),
    }


INST = {"sym": "TEST", "label": "Test", "emoji": "🧪"}


class TestPatterns(unittest.TestCase):
    def test_golden_cross(self):
        # long decline, then a strong recovery sized so the 50d crosses up through
        # the 200d inside the detector's "just crossed" 5-bar window
        closes = [200 - i * 0.25 for i in range(240)] + [140 + i * 1.2 for i in range(45)]
        hits = patterns.detect_for(INST, make_candles(closes))
        self.assertIn("Golden Cross", [h["name"] for h in hits])

    def test_uptrend_structure_and_52w_high(self):
        closes = [100 + i * 0.5 + math.sin(i) for i in range(260)]
        hits = patterns.detect_for(INST, make_candles(closes))
        names = [h["name"] for h in hits]
        self.assertIn("Higher Highs + Higher Lows", names)
        self.assertIn("At 52-week High", names)

    def test_volume_spike(self):
        closes = [100 + math.sin(i) for i in range(60)]
        vols = [1_000_000] * 59 + [3_000_000]
        hits = patterns.detect_for(INST, make_candles(closes, vols))
        self.assertIn("Volume Spike", [h["name"] for h in hits])

    def test_every_hit_has_meaning(self):
        closes = [100 + i * 0.5 for i in range(260)]
        for h in patterns.detect_for(INST, make_candles(closes)):
            self.assertTrue(h["meaning"], f"{h['name']} must carry a plain-English meaning")
            self.assertIn(h["bias"], {"bull", "bear", "neutral"})

    def test_lines_render(self):
        closes = [100 + i * 0.5 for i in range(260)]
        hits = patterns.detect_for(INST, make_candles(closes))
        lines = patterns.pattern_lines(hits)
        self.assertTrue(lines)
        self.assertTrue(any("↳" in l for l in lines))


if __name__ == "__main__":
    unittest.main()
