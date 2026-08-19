import importlib
import pathlib
import sys
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class JapanMonitorTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("japan_monitor")
        # snapshot the real fetchers so we can restore them
        self._q = self.mod.portfolio.fetch_quote
        self._s = self.mod.portfolio.fetch_series
        self._m = self.mod.macro_indicators.fetch_series

    def tearDown(self):
        self.mod.portfolio.fetch_quote = self._q
        self.mod.portfolio.fetch_series = self._s
        self.mod.macro_indicators.fetch_series = self._m

    def _stub(self, quotes=None, series=None, jgb=None):
        quotes = quotes or {}
        series = series or {}
        self.mod.portfolio.fetch_quote = lambda sym: quotes.get(sym)
        self.mod.portfolio.fetch_series = lambda sym, range="1mo", interval="1d": series.get(sym, [])
        self.mod.macro_indicators.fetch_series = lambda sid: (jgb or [])

    def test_carry_spread_computes_us_minus_jp(self):
        self._stub(quotes={"^TNX": {"price": 4.30, "pct": 0.0}},
                   jgb=[("2026-05-01", 2.50), ("2026-06-01", 2.60)])
        cs = self.mod.carry_spread()
        self.assertAlmostEqual(cs["value"], 1.70, places=2)
        self.assertEqual(cs["us"], 4.30)
        self.assertEqual(cs["jp"], 2.60)

    def test_carry_stress_high_on_yen_strength_and_nikkei_drop(self):
        # USD/JPY down hard + Nikkei down hard + thin spread → red
        self._stub(
            quotes={"^TNX": {"price": 3.50, "pct": 0.0}},
            series={"JPY=X": [150.0, 145.5], "^N225": [40000.0, 37000.0]},
            jgb=[("2026-06-01", 2.80)],
        )
        s = self.mod.carry_stress()
        self.assertGreaterEqual(s["score"], 60)
        self.assertEqual(s["emoji"], "🔴")

    def test_carry_stress_calm_on_stable_yen_wide_spread(self):
        self._stub(
            quotes={"^TNX": {"price": 4.50, "pct": 0.0}},
            series={"JPY=X": [150.0, 150.2], "^N225": [40000.0, 40100.0]},
            jgb=[("2026-06-01", 1.50)],
        )
        s = self.mod.carry_stress()
        self.assertLess(s["score"], 30)
        self.assertEqual(s["emoji"], "🟢")

    def test_everything_degrades_to_na_when_feeds_dead(self):
        self._stub(quotes={}, series={}, jgb=[])
        self.assertIsNone(self.mod.carry_spread()["value"])
        self.assertIsNone(self.mod.carry_stress()["score"])
        field, stress = self.mod.japan_field()
        self.assertIn("Japan", field["name"])

    def test_usdjpy_marker_flips_on_yen_strength(self):
        # USD/JPY down 1% = yen strength = should NOT be a green marker
        self._stub(quotes={"JPY=X": {"price": 148.0, "pct": -1.2}})
        row = self.mod.usdjpy()
        self.assertIn("USD/JPY", row["text"])
        self.assertNotIn("🟢", row["text"])


if __name__ == "__main__":
    unittest.main()
