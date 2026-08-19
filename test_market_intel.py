import importlib
import pathlib
import sys
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class MarketIntelTests(unittest.TestCase):
    def setUp(self):
        self.market = importlib.import_module("market_intel")

    def test_ticker_link_uses_public_yahoo_finance_url(self):
        link = self.market.ticker_link("nvda")

        self.assertEqual("[NVDA](https://finance.yahoo.com/quote/NVDA)", link)

    def test_format_watchlist_signal_includes_priority_and_ticker_link(self):
        signal = {
            "symbol": "TSLA",
            "name": "Tesla",
            "signal": "delivery pressure",
            "severity": "high",
            "note": "Watch margin commentary after price cuts.",
        }

        line = self.market.format_watchlist_signal(signal)

        self.assertIn("🔴", line)
        self.assertIn("[TSLA](https://finance.yahoo.com/quote/TSLA)", line)
        self.assertIn("delivery pressure", line)
        self.assertIn("Watch margin commentary after price cuts.", line)

    def test_private_ipo_watchlist_does_not_invent_spacex_ticker(self):
        item = self.market.IPOWatchItem(
            name="SpaceX / Starlink",
            status="private",
            priority="blue",
            thesis="Track Starlink spinout or tender signals.",
        )

        line = self.market.format_ipo_watch_item(item)

        self.assertIn("🔵", line)
        self.assertIn("SpaceX / Starlink", line)
        self.assertIn("private", line)
        self.assertIn("no public ticker", line)
        self.assertNotIn("$SPACE", line)
        self.assertNotIn("https://finance.yahoo.com/quote/SPACE", line)

    def test_ipo_watchlist_uses_configured_public_or_rumored_ticker(self):
        item = self.market.IPOWatchItem(
            name="Stripe",
            status="rumored IPO",
            ticker="STRP",
            priority="yellow",
            source_url="https://example.com/stripe-ipo",
        )

        line = self.market.format_ipo_watch_item(item)

        self.assertIn("🟡", line)
        self.assertIn("[STRP](https://finance.yahoo.com/quote/STRP)", line)
        self.assertIn("https://example.com/stripe-ipo", line)

    def test_format_news_signal_includes_link_source_and_signal_type_priority(self):
        item = {
            "title": "Nvidia raises guidance after AI demand surge",
            "url": "https://example.com/nvda",
            "source": "CNBC",
            "signal_type": "market",
            "severity": "medium",
            "why": "AI capex read-through for public and private infrastructure names.",
        }

        line = self.market.format_news_signal(item)

        self.assertIn("🟡", line)
        self.assertIn("[market]", line)
        self.assertIn("[Nvidia raises guidance after AI demand surge](https://example.com/nvda)", line)
        self.assertIn("CNBC", line)
        self.assertIn("AI capex read-through", line)

    def test_build_market_intel_embed_returns_discord_friendly_payload(self):
        payload = self.market.build_market_intel_embed(
            watchlist=[
                {
                    "symbol": "NVDA",
                    "signal": "AI infrastructure leader",
                    "severity": "green",
                }
            ],
            ipo_watchlist=[
                self.market.IPOWatchItem(
                    name="SpaceX / Starlink",
                    status="private",
                    priority="blue",
                    thesis="Watch tender offers and Starlink spinout chatter.",
                )
            ],
            news=[
                {
                    "title": "Fed signals rate path",
                    "url": "https://example.com/fed",
                    "source": "Reuters",
                    "signal_type": "macro",
                    "severity": "high",
                }
            ],
        )

        self.assertEqual("📈 MARKET INTEL", payload["title"])
        self.assertEqual(0x2F80ED, payload["color"])
        self.assertIn("fields", payload)
        field_names = [field["name"] for field in payload["fields"]]
        self.assertEqual(["Watchlist", "IPO Watch", "News Signals"], field_names)
        self.assertTrue(all(field["value"] for field in payload["fields"]))

    def test_build_market_intel_text_has_default_watchlist_and_private_ipo_monitor(self):
        text = self.market.build_market_intel_text()

        self.assertIn("[QQQ](https://finance.yahoo.com/quote/QQQ)", text)
        self.assertIn("[BTC-USD](https://finance.yahoo.com/quote/BTC-USD)", text)
        self.assertIn("SpaceX / Starlink", text)
        self.assertIn("no public ticker", text)


if __name__ == "__main__":
    unittest.main()
