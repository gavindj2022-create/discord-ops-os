import importlib
import json
import pathlib
import sys
import unittest


HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


SAMPLE = {
    "niche": "Business / Money / AI",
    "topic": "3 AI tools that replace a marketing team",
    "rationale": "AI-tool content is spiking and converts to high RPM.",
    "titles": ["This AI does your marketing for $0", "Fire your agency", "AI > marketers"],
    "script": "Here are three AI tools that quietly replace an entire marketing team...",
    "scenes": [
        {"shot": "Hook", "prompt": "Neon office at night, glowing dashboards, cinematic 9:16"},
        {"shot": "Tool 1", "prompt": "Robot hand typing ad copy, dramatic lighting"},
    ],
    "captions": ["YOU ARE *EARLY*", "NOT *BEHIND*", "MAINTAIN THE *LARP*"],
    "thumbnail": "Shocked face + 'FIRE YOUR AGENCY' bold text",
    "caption": "Steal this AI stack 👇",
    "hashtags": ["#ai", "#marketing", "#business"],
    "platforms": ["YouTube Shorts", "TikTok"],
}


class MediaResearchTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("media_research")

    def test_extract_json_handles_plain_object(self):
        self.assertEqual({"a": 1}, self.mod._extract_json('{"a": 1}'))

    def test_extract_json_strips_code_fences(self):
        text = "```json\n{\"topic\": \"x\"}\n```"
        self.assertEqual({"topic": "x"}, self.mod._extract_json(text))

    def test_extract_json_finds_object_after_prose(self):
        text = "Sure! Here is the brief:\n{\"topic\": \"y\", \"nested\": {\"k\": 1}}\nThanks"
        self.assertEqual({"topic": "y", "nested": {"k": 1}}, self.mod._extract_json(text))

    def test_extract_json_returns_none_on_garbage(self):
        self.assertIsNone(self.mod._extract_json("no json here"))

    def test_select_lane_picks_strongest_signal(self):
        signals = {
            "larp": ["become that man discipline grind", "act as if future self rise"],
            "bro2bro": ["a brother"],
            "mentality": [],
        }
        lane = self.mod.select_lane(signals)
        self.assertEqual("larp", lane["key"])

    def test_generate_brief_parses_model_json(self):
        signals = {"business": ["ai tool"], "_trending": ["something"]}
        brief = self.mod.generate_brief(
            signals=signals,
            lane=self.mod.NICHES[0],
            ask_fn=lambda prompt, system: json.dumps(SAMPLE),
        )
        self.assertEqual("3 AI tools that replace a marketing team", brief["topic"])
        self.assertEqual(3, len(brief["titles"]))
        self.assertEqual(2, len(brief["scenes"]))
        self.assertEqual(3, len(brief["captions"]))
        self.assertEqual(self.mod.STYLE_NAME, brief["style"])
        self.assertEqual("scripted", brief["status"])
        self.assertTrue(brief["id"].startswith("mb-"))

    def test_generate_brief_survives_bad_model_output(self):
        brief = self.mod.generate_brief(
            signals={"business": []},
            lane=self.mod.NICHES[0],
            ask_fn=lambda prompt, system: "the model rambled and returned no json",
        )
        self.assertIn("failed", brief["topic"])
        self.assertEqual([], brief["titles"])
        self.assertEqual("Motivational LARP", brief["niche"])

    def test_parse_brief_sections_handles_multiline_script(self):
        text = (
            "TOPIC: The Monday you avoid\n"
            "NICHE: Motivational LARP\n"
            "RATIONALE: Sunday scaries are peaking.\n"
            "TITLES:\n- You're not lazy\n- The 5am lie\n- Become him\n"
            "SCRIPT:\nYou keep waiting, brother.\nBut the man you want to be already woke up.\n"
            "CAPTIONS:\n- YOU ARE *EARLY*\n- NOT *BEHIND*\n"
            "SCENES:\n- Rain :: Lone man in cold rain, 9:16 cinematic\n- Gym :: 5am empty gym\n"
            "THUMBNAIL: BECOME *HIM* over dark skyline\n"
            "POSTCAPTION: Save this for Monday.\n"
            "HASHTAGS: #motivation #discipline #mindset\n"
            "PLATFORMS: YouTube Shorts, TikTok\n"
        )
        data = self.mod.parse_brief_sections(text)
        self.assertEqual("The Monday you avoid", data["topic"])
        self.assertEqual(3, len(data["titles"]))
        self.assertIn("already woke up", data["script"])
        self.assertEqual(2, len(data["captions"]))
        self.assertEqual(2, len(data["scenes"]))
        self.assertEqual("Rain", data["scenes"][0]["shot"])
        self.assertEqual(3, len(data["hashtags"]))
        self.assertEqual(["YouTube Shorts", "TikTok"], data["platforms"])

    def test_parse_brief_sections_returns_empty_without_topic(self):
        self.assertEqual({}, self.mod.parse_brief_sections("just some rambling prose"))

    def test_brief_embed_has_expected_fields(self):
        brief = self.mod.generate_brief(
            signals={"business": []},
            lane=self.mod.NICHES[0],
            ask_fn=lambda prompt, system: json.dumps(SAMPLE),
        )
        e = self.mod.brief_embed(brief)
        names = [f["name"] for f in e["fields"]]
        self.assertIn("🎯 Topic", names)
        self.assertIn("🎬 Scenes", names)
        self.assertIn("🟡 On-screen captions", names)
        self.assertEqual(0xF7C204, e["color"])


if __name__ == "__main__":
    unittest.main()
