import importlib
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class AirbnbLocalVideoTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("airbnb_local_video")

    def _project(self):
        return {
            "id": "ab-test-local",
            "slug": "hickory",
            "house_name": "Hickory Hideaway",
            "location": "East Peoria, IL",
            "tagline": "Perfect 5.0 rating.",
            "shots": [
                {"n": 1, "name": "Front Exterior", "label": "Exterior",
                 "source": {"kind": "file", "value": "front.jpg"},
                 "caption": "Front", "verify": "verified"},
                {"n": 2, "name": "Living Room", "label": "Main Floor",
                 "source": {"kind": "file", "value": "living.jpg"},
                 "caption": "Living", "verify": "verified"},
                {"n": 3, "name": "Gallery Extra", "label": "Gallery",
                 "source": {"kind": "file", "value": "gallery.jpg"},
                 "caption": "Extra", "verify": "verified"},
            ],
        }

    def test_build_video_plan_uses_non_gallery_shots_and_16x9_output(self):
        with mock.patch.object(self.mod.airbnb_studio, "build_project", return_value=self._project()):
            plan = self.mod.build_video_plan("hickory")

        self.assertEqual("hickory", plan["slug"])
        self.assertEqual("Hickory Hideaway", plan["house_name"])
        self.assertEqual((1920, 1080), plan["size"])
        self.assertTrue(plan["output_path"].endswith(".mp4"))
        self.assertEqual(["Front Exterior", "Living Room"], [s["room"] for s in plan["shots"]])
        self.assertTrue(all(s["duration"] > 0 for s in plan["shots"]))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_render_video_creates_mp4_from_local_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            first = tmp_path / "front.jpg"
            second = tmp_path / "living.jpg"
            Image.new("RGB", (640, 360), (160, 80, 40)).save(first)
            Image.new("RGB", (640, 360), (40, 90, 160)).save(second)
            output = tmp_path / "draft.mp4"
            plan = {
                "slug": "hickory",
                "house_name": "Hickory Hideaway",
                "size": (320, 180),
                "fps": 6,
                "shots": [
                    {"room": "Front Exterior", "source": {"kind": "file", "value": str(first)},
                     "duration": 0.5, "caption": "Front", "verify": "verified"},
                    {"room": "Living Room", "source": {"kind": "file", "value": str(second)},
                     "duration": 0.5, "caption": "Living", "verify": "verified"},
                ],
                "output_path": str(output),
            }

            rendered = self.mod.render_video(plan)

            self.assertEqual(str(output), rendered)
            self.assertTrue(output.exists())
            self.assertGreater(output.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
