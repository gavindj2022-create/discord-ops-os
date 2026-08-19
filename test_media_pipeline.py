import importlib
import pathlib
import sys
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class MediaPipelineTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("media_pipeline")
        self.tmp = HERE / "test_tmp_pipeline_state.json"
        self.mod.STATE_FILE = self.tmp.name
        # render() hits a webhook; neutralize it for tests.
        self._orig_render = self.mod.render
        self.mod.render = lambda state=None: None

    def tearDown(self):
        self.mod.render = self._orig_render
        if self.tmp.exists():
            self.tmp.unlink()

    def test_upsert_creates_and_advances_card(self):
        self.mod.upsert_card("mb-1", topic="Test video", stage="scripted")
        state = self.mod.load_state()
        self.assertEqual("scripted", state["cards"]["mb-1"]["stage"])

        self.mod.set_stage("mb-1", "generating")
        self.assertEqual("generating", self.mod.load_state()["cards"]["mb-1"]["stage"])

    def test_upsert_rejects_unknown_stage(self):
        with self.assertRaises(ValueError):
            self.mod.upsert_card("mb-2", topic="x", stage="bogus")

    def test_build_embed_groups_by_stage(self):
        state = {"cards": {
            "a": {"id": "a", "topic": "Idea one", "stage": "idea", "updated": "2026-06-14"},
            "b": {"id": "b", "topic": "Done one", "stage": "published",
                  "url": "https://x", "updated": "2026-06-14"},
        }}
        e = self.mod.build_embed(state)
        names = [f["name"] for f in e["fields"]]
        self.assertEqual(len(self.mod.STAGES), len(names))
        published_field = next(f for f in e["fields"] if f["name"].startswith("🚀"))
        self.assertIn("https://x", published_field["value"])

    def test_board_text_empty(self):
        self.assertIn("empty", self.mod.board_text({"cards": {}}).lower())


if __name__ == "__main__":
    unittest.main()
