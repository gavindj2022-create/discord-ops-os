import importlib
import pathlib
import sys
import tempfile
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class ClientPipelineTests(unittest.TestCase):
    def load_pipeline(self):
        return importlib.import_module("client_pipeline")

    def test_seed_client_cards_include_phase_one_clients_with_safe_defaults(self):
        pipeline = self.load_pipeline()

        cards = pipeline.seed_client_cards()
        by_key = {card["key"]: card for card in cards}

        self.assertEqual(
            {"studiobee", "je_ward", "sdr_str"},
            set(by_key),
        )
        self.assertEqual("Studio B Hair Design & Spa", by_key["studiobee"]["name"])
        self.assertEqual("pilot", by_key["studiobee"]["stage"])
        self.assertEqual("Example Client LLC", by_key["je_ward"]["name"])
        self.assertEqual("published", by_key["je_ward"]["stage"])
        self.assertEqual("Short Term Retreats", by_key["sdr_str"]["name"])
        self.assertEqual("active", by_key["sdr_str"]["stage"])
        self.assertEqual("Needs website link", by_key["studiobee"]["links"]["website"])
        self.assertEqual("https://str-website.pages.dev/", by_key["sdr_str"]["links"]["website"])

    def test_client_card_text_is_discord_safe_and_actionable(self):
        pipeline = self.load_pipeline()
        card = pipeline.get_client_card("je_ward")

        text = pipeline.client_card_text(card)

        self.assertLessEqual(len(text), pipeline.DISCORD_MESSAGE_LIMIT)
        self.assertIn("**Example Client LLC**", text)
        self.assertIn("Stage: published", text)
        self.assertIn("Website: https://example-client.com", text)
        self.assertIn("Next:", text)
        self.assertNotIn("@everyone", text)
        self.assertNotIn("@here", text)

    def test_client_card_embed_uses_discord_embed_shape(self):
        pipeline = self.load_pipeline()
        card = pipeline.get_client_card("studiobee")

        embed = pipeline.client_card_embed(card)

        self.assertEqual("Studio B Hair Design & Spa", embed["title"])
        self.assertLessEqual(len(embed["description"]), 4096)
        self.assertIsInstance(embed["color"], int)
        self.assertIn("fields", embed)
        field_names = [field["name"] for field in embed["fields"]]
        self.assertIn("Stage", field_names)
        self.assertIn("Next Move", field_names)
        self.assertTrue(all(field["inline"] in {True, False} for field in embed["fields"]))

    def test_discord_payloads_return_content_and_embed_for_each_card(self):
        pipeline = self.load_pipeline()

        payloads = pipeline.client_pipeline_payloads()

        self.assertEqual(3, len(payloads))
        self.assertTrue(all("content" in payload for payload in payloads))
        self.assertTrue(all("embeds" in payload for payload in payloads))
        self.assertTrue(all(len(payload["embeds"]) == 1 for payload in payloads))

    def test_optional_vault_discovery_fills_missing_website_without_secret_leakage(self):
        pipeline = self.load_pipeline()
        with tempfile.TemporaryDirectory() as tmp:
            vault = pathlib.Path(tmp)
            (vault / "Projects").mkdir()
            (vault / "Projects" / "StudioB.md").write_text(
                "\n".join(
                    [
                        "# Studio B Hair Design",
                        "Website: https://studio-b-peoria.example.com",
                        "Webhook: https://discord.com/api/webhooks/not-for-output",
                        "Token: super-secret-token",
                    ]
                ),
                encoding="utf-8",
            )

            card = pipeline.get_client_card("studiobee", vault_path=vault)

        self.assertEqual("https://studio-b-peoria.example.com", card["links"]["website"])
        rendered = pipeline.client_card_text(card)
        self.assertNotIn("discord.com/api/webhooks", rendered)
        self.assertNotIn("super-secret-token", rendered)


if __name__ == "__main__":
    unittest.main()
