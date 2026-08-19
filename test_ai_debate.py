import importlib
import pathlib
import sys
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


def F(side, strength, label="x", detail="d", key=None):
    return {"key": key or label, "side": side, "strength": strength,
            "emoji": "•", "label": label, "detail": detail, "link": None}


class AiDebateTilt(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("ai_debate")

    def test_tilt_all_bull_is_strongly_positive(self):
        net, emoji, _ = self.mod.tilt([F("bull", 0.8), F("bull", 0.6)])
        self.assertEqual(net, 100)
        self.assertEqual(emoji, "🟢")

    def test_tilt_all_bear_is_strongly_negative(self):
        net, emoji, label = self.mod.tilt([F("bear", 0.9), F("bear", 0.7)])
        self.assertEqual(net, -100)
        self.assertEqual(emoji, "🔴")
        self.assertIn("CRASH", label)

    def test_tilt_balanced_is_near_zero(self):
        net, emoji, _ = self.mod.tilt([F("bull", 0.5), F("bear", 0.5)])
        self.assertEqual(net, 0)
        self.assertEqual(emoji, "🟡")

    def test_tilt_empty_is_zero(self):
        self.assertEqual(self.mod.tilt([])[0], 0)

    def test_swing_factor_picks_strongest(self):
        factors = [F("bull", 0.3, detail="weak bull"), F("bear", 0.9, detail="big bear")]
        self.assertIn("big bear", self.mod.swing_factor(factors))
        self.assertIn("🐻", self.mod.swing_factor(factors))

    def test_case_text_sorts_by_strength(self):
        factors = [F("bear", 0.2, label="small", detail="s"),
                   F("bear", 0.9, label="BIG", detail="b")]
        text = self.mod.case_text(factors, "bear")
        self.assertLess(text.index("BIG"), text.index("small"))

    def test_mini_section_four_lines(self):
        summary = {
            "tilt": 18, "emoji": "🟡", "label": "lean boom, fragile",
            "top_bull": F("bull", 0.7, detail="capex +22%"),
            "top_bear": F("bear", 0.8, detail="BOJ hike → carry risk"),
            "swing": "🐻 yen spike",
        }
        lines = self.mod.mini_section_lines(summary)
        self.assertEqual(len(lines), 4)
        self.assertIn("+18", lines[0])
        self.assertIn("capex +22%", lines[1])
        self.assertIn("carry risk", lines[2])


class AiDebateGracefulDegradation(unittest.TestCase):
    """With every underlying feed dead, collect_factors must not raise."""

    def setUp(self):
        self.mod = importlib.import_module("ai_debate")
        self._save = {}
        # carry stress n/a
        self._save["carry"] = self.mod.japan_monitor.carry_stress
        self.mod.japan_monitor.carry_stress = lambda: {"score": None, "emoji": "⚪", "label": "n/a", "detail": ""}
        # froth returns a number (cheap path) but its signals are stubbed via portfolio
        self._save["froth"] = self.mod.ai_bubble.froth_score
        self.mod.ai_bubble.froth_score = lambda sigs=None: (0, "🟢 LOW", [])
        self._save["breadth"] = self.mod.market_indicators.breadth
        self.mod.market_indicators.breadth = lambda: {"text": "n/a", "value": None}
        self._save["fg"] = self.mod.market_indicators.fear_greed
        self.mod.market_indicators.fear_greed = lambda: {"score": None}
        self._save["m2"] = self.mod.macro_indicators.m2_yoy
        self.mod.macro_indicators.m2_yoy = lambda: {"value": None}
        self._save["series"] = self.mod.portfolio.fetch_series
        self.mod.portfolio.fetch_series = lambda *a, **k: []
        self._save["sma"] = self.mod.ai_bubble._pct_vs_sma
        self.mod.ai_bubble._pct_vs_sma = lambda *a, **k: None

    def tearDown(self):
        self.mod.japan_monitor.carry_stress = self._save["carry"]
        self.mod.ai_bubble.froth_score = self._save["froth"]
        self.mod.market_indicators.breadth = self._save["breadth"]
        self.mod.market_indicators.fear_greed = self._save["fg"]
        self.mod.macro_indicators.m2_yoy = self._save["m2"]
        self.mod.portfolio.fetch_series = self._save["series"]
        self.mod.ai_bubble._pct_vs_sma = self._save["sma"]

    def test_collect_does_not_raise_and_builds_summary(self):
        s = self.mod.debate_summary(include_headlines=False)
        self.assertIn("tilt", s)
        self.assertEqual(len(self.mod.mini_section_lines(s)), 4)

    def test_froth_zero_classifies_bull(self):
        factors = self.mod.collect_factors(include_headlines=False)
        froth = [f for f in factors if f["key"] == "froth"]
        self.assertTrue(froth)
        self.assertEqual(froth[0]["side"], "bull")


if __name__ == "__main__":
    unittest.main()
