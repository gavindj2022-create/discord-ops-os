import importlib
import pathlib
import sys
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class PortfolioAlertsTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("portfolio_alerts")
        self.tmp = HERE / "test_tmp_alerts.json"
        self.mod.ALERTS_FILE = self.tmp.name

    def tearDown(self):
        if self.tmp.exists():
            self.tmp.unlink()

    def test_fires_above_and_below(self):
        above = {"condition": "above", "value": 200}
        below = {"condition": "below", "value": 200}
        self.assertTrue(self.mod._fires(above, {"price": 205, "pct": 1}))
        self.assertFalse(self.mod._fires(above, {"price": 195, "pct": 1}))
        self.assertTrue(self.mod._fires(below, {"price": 195, "pct": -1}))

    def test_fires_on_abs_move(self):
        move = {"condition": "move", "value": 3}
        self.assertTrue(self.mod._fires(move, {"price": 10, "pct": -4.2}))
        self.assertFalse(self.mod._fires(move, {"price": 10, "pct": 1.0}))

    def test_describe_formats_each_condition(self):
        self.assertEqual("NVDA above $200", self.mod.describe(
            {"sym": "NVDA", "condition": "above", "value": 200}))
        self.assertEqual("BTC moves ±5%", self.mod.describe(
            {"sym": "BTC", "condition": "move", "value": 5}))

    def test_add_alert_validates_condition(self):
        with self.assertRaises(ValueError):
            self.mod.add_alert("NVDA", "sideways", 100)

    def test_check_alerts_fires_once_per_day(self):
        self.mod.save_alerts([
            {"id": "x1", "sym": "NVDA", "yf": "NVDA", "condition": "above",
             "value": 200, "last_triggered": None},
        ])
        quotes = {"NVDA": {"price": 210, "pct": 1.0, "prev_close": 207}}
        fired = self.mod.check_alerts(quotes=quotes, today="2026-06-14")
        self.assertEqual(1, len(fired))
        # second check same day -> already triggered, no re-fire
        again = self.mod.check_alerts(quotes=quotes, today="2026-06-14")
        self.assertEqual(0, len(again))


if __name__ == "__main__":
    unittest.main()
