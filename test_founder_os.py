import importlib
import pathlib
import sys
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class FounderDiscordStructureTests(unittest.TestCase):
    def load_structure(self):
        return importlib.import_module("discord_structure")

    def test_founder_category_hides_from_everyone_and_allows_founder_and_bot(self):
        structure = self.load_structure()

        overwrites = structure.founder_only_overwrites(
            guild_id="guild",
            founder_role_id="founder",
            bot_role_id="bot",
        )
        by_id = {overwrite["id"]: overwrite for overwrite in overwrites}

        self.assertEqual(
            int(by_id["guild"]["deny"]) & structure.VIEW,
            structure.VIEW,
        )
        self.assertEqual(
            int(by_id["founder"]["allow"]) & structure.VIEW,
            structure.VIEW,
        )
        self.assertEqual(
            int(by_id["founder"]["allow"]) & structure.SEND,
            structure.SEND,
        )
        self.assertEqual(
            int(by_id["bot"]["allow"]) & structure.VIEW,
            structure.VIEW,
        )

    def test_founder_channels_are_private_and_include_feed_webhooks(self):
        structure = self.load_structure()

        names = {channel["name"] for channel in structure.FOUNDER_CHANNELS}
        expected = {
            "founder-command",
            "alpha-chat",
            "personal-brief",
            "market-brief",
            "watchlist",
            "trade-log",
            "money",
            "health",
            "ai-training",
            "daily-notes",
            "ideas-inbox",
            "private-logs",
        }
        self.assertTrue(expected.issubset(names))
        self.assertTrue(
            all(channel["visibility"] == "founder" for channel in structure.FOUNDER_CHANNELS)
        )

        webhook_keys = {
            channel["webhook_key"]
            for channel in structure.FOUNDER_CHANNELS
            if channel.get("webhook_key")
        }
        self.assertEqual(
            {"personal_brief", "market_brief", "private_logs"},
            webhook_keys,
        )

    def test_merge_ids_preserves_existing_ids_and_adds_founder_records(self):
        structure = self.load_structure()
        existing = {
            "guild": "guild",
            "channels": {"alfred": "alfred-id"},
            "roles": {"Founder": "founder-id"},
        }
        updates = {
            "channels": {"founder-command": "founder-command-id"},
            "categories": {"founder_os": "category-id"},
            "roles": {"Bot": "bot-id"},
        }

        merged = structure.merge_ids(existing, updates)

        self.assertEqual("alfred-id", merged["channels"]["alfred"])
        self.assertEqual(
            "founder-command-id",
            merged["channels"]["founder-command"],
        )
        self.assertEqual("founder-id", merged["roles"]["Founder"])
        self.assertEqual("bot-id", merged["roles"]["Bot"])
        self.assertEqual("category-id", merged["categories"]["founder_os"])
        self.assertNotIn("categories", existing)

    def test_founder_slash_command_specs_are_founder_scoped(self):
        structure = self.load_structure()

        command_names = {command["name"] for command in structure.APPLICATION_COMMANDS}
        self.assertEqual(
            {
                "brief",
                "status",
                "market",
                "news",
                "marketbrief",
                "tree",
                "indicators",
                "macro",
                "bubble",
                "geo",
                "council",
                "agent",
                "ask",
                "vault",
                "reminder",
                "note",
                "idea",
                "trade",
                "money",
                "health",
                "done",
                "dump",
                "chart",
                "signals",
                "ipo",
                "clients",
                "buttons",
                "schedule",
                "media",
                "script",
                "generate",
                "publish",
                "media-stats",
                "alert",
                "airbnb",
                "airbnb-credits",
                "airbnb-dashboard",
                "outbound",
                "outbound-status",
                "outbound-kill",
                "reply",
                "outbound-help",
                "outbound-troubleshoot",
                "launchpad",
                "organize-now",
                "queue",
                "undo",
                "schedule-day",
                "organizer-status",
                "fleet",
                "capture",
                "precall",
                "demoroom",
                "bookdemo",
                "leads",
                "playbook",
                "missiondeck",
                "jobs",
                "logcall",
                "coach",
                "dispatch",
                "scorecard",
                "findrepo",
                "repowatch",
                "repolib",
            },
            command_names,
        )
        scopes = {command["name"]: command["scope"] for command in structure.APPLICATION_COMMANDS}
        sales_commands = {
            "precall", "logcall", "scorecard", "coach",
            "bookdemo", "demoroom", "leads", "playbook",
        }
        self.assertTrue(all(
            scope == ("sales" if name in sales_commands else "founder")
            for name, scope in scopes.items()
        ))

    def test_destructive_builder_requires_explicit_wipe_flag(self):
        build_server = importlib.import_module("build_server")

        with self.assertRaises(SystemExit):
            build_server.guard_wipe(False)

        self.assertIsNone(build_server.guard_wipe(True))

    def test_market_brief_shows_live_portfolio(self):
        import unittest.mock as mock
        feeds = importlib.import_module("founder_feeds")
        portfolio = importlib.import_module("portfolio")

        fake_quotes = {
            "BTC": {"price": 64000.0, "prev_close": 63000.0, "pct": 1.6},
            "NVDA": {"price": 205.0, "prev_close": 204.0, "pct": 0.5},
            "VU": None,
        }
        with mock.patch.object(portfolio, "fetch_all_quotes", return_value=fake_quotes), \
             mock.patch.object(portfolio, "build_portfolio_news", return_value="• **NVDA** — news"), \
             mock.patch.object(portfolio, "load_portfolio", return_value={
                 "crypto": [{"sym": "BTC", "yf": "BTC-USD", "qty": 0.01}],
                 "stocks": [{"sym": "NVDA", "yf": "NVDA", "qty": 1.5},
                            {"sym": "VU", "yf": "VU", "qty": 0}],
             }):
            text = feeds.build_market_brief_text()

        self.assertIn("**Portfolio**", text)
        self.assertIn("**NVDA**", text)       # bold ticker
        self.assertIn("**$205.00**", text)    # bold live price
        self.assertIn("price unavailable", text)  # VU handled gracefully
        self.assertIn("Portfolio news", text)


if __name__ == "__main__":
    unittest.main()
