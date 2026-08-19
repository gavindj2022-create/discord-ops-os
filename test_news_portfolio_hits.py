import importlib
import pathlib
import sys
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))

HOLDINGS = [{"sym": "NVDA"}, {"sym": "MSFT"}, {"sym": "CVX"}, {"sym": "BTC"}]

ITEMS = [
    {"title": "Nvidia unveils next-gen AI chips", "description": "blowout demand",
     "link": "https://x.com/nvda"},
    {"title": "Microsoft raises Azure capex guidance", "description": "", "link": "https://x.com/msft"},
    {"title": "Random weather story", "description": "rain in Spain", "link": "https://x.com/w"},
    {"title": "Bitcoin tops new high", "description": "", "link": "https://x.com/btc"},
]


class PortfolioHitsTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("news_brief")

    def test_matches_by_company_alias_not_just_ticker(self):
        hits = self.mod.portfolio_hits(ITEMS, holdings=HOLDINGS)
        syms = {h["sym"] for h in hits}
        self.assertIn("NVDA", syms)   # matched "Nvidia"
        self.assertIn("MSFT", syms)   # matched "Microsoft"
        self.assertIn("BTC", syms)    # matched "Bitcoin"

    def test_ignores_unrelated_headlines(self):
        hits = self.mod.portfolio_hits(ITEMS, holdings=HOLDINGS)
        titles = {h["item"]["title"] for h in hits}
        self.assertNotIn("Random weather story", titles)

    def test_field_has_direct_links(self):
        # patch holdings so the field uses our test set
        orig = self.mod.portfolio.all_holdings
        self.mod.portfolio.all_holdings = lambda: HOLDINGS
        try:
            field = self.mod.portfolio_hits_field(ITEMS)
        finally:
            self.mod.portfolio.all_holdings = orig
        self.assertIsNotNone(field)
        self.assertIn("https://x.com/nvda", field["value"])
        self.assertIn("🎯", field["value"])

    def test_field_none_when_no_hits(self):
        orig = self.mod.portfolio.all_holdings
        self.mod.portfolio.all_holdings = lambda: HOLDINGS
        try:
            field = self.mod.portfolio_hits_field([ITEMS[2]])
        finally:
            self.mod.portfolio.all_holdings = orig
        self.assertIsNone(field)

    def test_short_ticker_does_not_match_substring_of_word(self):
        # WAR must NOT match "Warsh"; VU must NOT match "value"
        holdings = [{"sym": "WAR"}, {"sym": "VU"}]
        items = [
            {"title": "Fed Chair Warsh withholds the dot plot", "description": "value investors react"},
            {"title": "WAR ETF jumps as defense names rally", "description": ""},
        ]
        hits = self.mod.portfolio_hits(items, holdings=holdings)
        titles = {h["item"]["title"] for h in hits}
        self.assertNotIn("Fed Chair Warsh withholds the dot plot", titles)
        self.assertIn("WAR ETF jumps as defense names rally", titles)  # standalone token

    def test_no_duplicate_sym_item_pairs(self):
        dupes = ITEMS + [ITEMS[0]]
        hits = self.mod.portfolio_hits(dupes, holdings=HOLDINGS)
        keys = [(h["sym"], h["item"]["title"]) for h in hits]
        self.assertEqual(len(keys), len(set(keys)))


if __name__ == "__main__":
    unittest.main()
