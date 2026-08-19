import importlib
import pathlib
import sys
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class OperatingHubStructureTests(unittest.TestCase):
    def setUp(self):
        self.structure = importlib.import_module("discord_structure")

    def test_operating_hub_categories_are_ordered_and_visual(self):
        names = [category["name"] for category in self.structure.OPERATING_HUB_CATEGORIES]

        self.assertEqual("🚀 start here", names[0])
        self.assertIn("🧠 alfred command", names)
        self.assertIn("🗄 archive", names)

    def test_operating_hub_categories_reuse_legacy_shells(self):
        categories = self.structure.operating_hub_category_specs_by_key()

        self.assertIn("─ start ─", categories["start"]["aliases"])
        self.assertIn("─ command center ─", categories["alfred_command"]["aliases"])
        self.assertIn("─ team ─", categories["archive"]["aliases"])

    def test_operating_hub_channels_keep_stable_keys_and_add_visual_names(self):
        specs = self.structure.operating_hub_channel_specs_by_key()

        self.assertEqual("🤖-alfred", specs["alfred"]["display_name"])
        self.assertEqual("🎙️-olivia", specs["olivia"]["display_name"])
        self.assertEqual("🗄-general", specs["general"]["display_name"])
        self.assertTrue(specs["olivia"]["create_if_missing"])
        self.assertEqual("archive", specs["general"]["visibility"])

    def test_every_operating_hub_channel_has_a_guide_card(self):
        for spec in self.structure.OPERATING_HUB_CHANNELS:
            self.assertTrue(spec["guide"]["title"])
            self.assertTrue(spec["guide"]["body"])

    def test_migration_plan_never_deletes_channels(self):
        migration = importlib.import_module("build_operating_hub")

        actions = migration.build_plan(
            ids={"channels": {"general": "1"}},
            live_channels=[{"id": "1", "name": "general", "type": 0}],
            live_categories=[],
        )
        verbs = {action["action"] for action in actions}

        self.assertNotIn("delete", verbs)
        self.assertIn("patch_channel", verbs)

    def test_migration_plan_creates_missing_olivia_channel_only_when_allowed(self):
        migration = importlib.import_module("build_operating_hub")

        actions = migration.build_plan(
            ids={"channels": {"alfred": "1"}},
            live_channels=[{"id": "1", "name": "alfred", "type": 0}],
            live_categories=[],
        )
        creates = [action for action in actions if action["action"] == "create_channel"]
        create_keys = {action["key"] for action in creates}

        self.assertIn("olivia", create_keys)
        self.assertNotIn("watchlist", create_keys)

    def test_seed_detection_skips_existing_operating_hub_guide(self):
        migration = importlib.import_module("build_operating_hub")
        messages = [{"embeds": [{"footer": {"text": migration.GUIDE_FOOTER}}]}]

        self.assertTrue(migration.has_existing_guide(messages))

    def test_private_chat_channel_keys_include_olivia(self):
        migration = importlib.import_module("build_operating_hub")

        self.assertIn("olivia", migration.PRIVATE_CHAT_CHANNEL_KEYS)


if __name__ == "__main__":
    unittest.main()
