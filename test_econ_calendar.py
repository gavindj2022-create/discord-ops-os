import importlib
import pathlib
import sys
import unittest
from datetime import datetime, timezone


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))

# 2026-06-16 16:00 UTC == 12:00 ET == 11:00 CT
NOW = datetime(2026, 6, 16, 16, 0, tzinfo=timezone.utc)

RAW = [
    {"title": "FOMC Statement", "country": "USD", "date": "2026-06-17T14:00:00-04:00",
     "impact": "High", "forecast": "3.75%", "previous": "3.75%"},
    {"title": "Federal Funds Rate", "country": "USD", "date": "2026-06-17T14:00:00-04:00",
     "impact": "High", "forecast": "3.75%", "previous": "3.75%"},
    {"title": "Non-Farm Employment Change", "country": "USD", "date": "2026-06-19T08:30:00-04:00",
     "impact": "High", "forecast": "180K", "previous": "175K"},
    {"title": "BOJ Policy Rate", "country": "JPY", "date": "2026-06-15T23:19:00-04:00",
     "impact": "High", "forecast": "<1.00%", "previous": "<0.75%"},
    {"title": "German WPI m/m", "country": "EUR", "date": "2026-06-18T02:00:00-04:00",
     "impact": "Low", "forecast": "0.8%", "previous": "2.0%"},
    {"title": "CPI Release Going Off", "country": "USD", "date": "2026-06-16T12:03:00-04:00",
     "impact": "High", "forecast": "0.2%", "previous": "0.3%"},
]


class EconCalendarTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("econ_calendar")
        self.events = self.mod.all_events(fetch=lambda: list(RAW))

    def test_parse_and_central_conversion(self):
        ev = self.mod.parse_event(RAW[0])
        self.assertEqual(ev["country"], "USD")
        c = self.mod.to_central(ev["dt"])
        # 14:00 ET (-04:00) → 13:00 CT (-05:00)
        self.assertEqual(c.hour, 13)
        self.assertEqual(c.utcoffset().total_seconds(), -5 * 3600)

    def test_is_fed_and_high_us(self):
        feds = [e for e in self.events if self.mod.is_fed(e)]
        self.assertTrue(any("FOMC" in e["title"] for e in feds))
        self.assertTrue(self.mod.is_high_us(self.mod.parse_event(RAW[2])))
        self.assertFalse(self.mod.is_high_us(self.mod.parse_event(RAW[4])))

    def test_should_notify_includes_boj_excludes_low_eur(self):
        boj = self.mod.parse_event(RAW[3])
        eur = self.mod.parse_event(RAW[4])
        self.assertTrue(self.mod.should_notify(boj))
        self.assertFalse(self.mod.should_notify(eur))

    def test_next_fed_only_future_sorted(self):
        feds = self.mod.next_fed(self.events, now=NOW)
        self.assertTrue(feds)
        self.assertTrue(all(e["dt"].astimezone(timezone.utc) >= NOW for e in feds))

    def test_fed_tomorrow_detection(self):
        tomorrow = self.mod.fed_tomorrow(self.events, now=NOW)
        # FOMC on the 17th, now is the 16th → tomorrow
        self.assertTrue(any("FOMC" in e["title"] or "Federal Funds" in e["title"] for e in tomorrow))

    def test_live_now_window(self):
        # CPI event fires at 12:03 ET == 16:03 UTC, 3 min after NOW → inside window
        live = self.mod.live_now(self.events, now=NOW, window_min=6)
        self.assertTrue(any("CPI" in e["title"] for e in live))
        # FOMC tomorrow should NOT be in the live window
        self.assertFalse(any("FOMC" in e["title"] for e in live))

    def test_upcoming_respects_horizon_and_predicate(self):
        items = self.mod.upcoming(self.events, now=NOW, days=8)
        titles = [e["title"] for e in items]
        self.assertIn("Non-Farm Employment Change", titles)
        self.assertNotIn("German WPI m/m", titles)   # low impact, filtered

    def test_event_id_stable(self):
        ev = self.mod.parse_event(RAW[0])
        self.assertEqual(self.mod.event_id(ev), self.mod.event_id(ev))
        self.assertIn("FOMC Statement", self.mod.event_id(ev))

    def test_embeds_build_without_error(self):
        self.assertIn("title", self.mod.agenda_embed(self.events, now=NOW))
        self.assertIn("title", self.mod.fed_embed(self.events, now=NOW))
        self.assertIn("title", self.mod.live_alert_embed(self.mod.parse_event(RAW[0]), now=NOW))


if __name__ == "__main__":
    unittest.main()
