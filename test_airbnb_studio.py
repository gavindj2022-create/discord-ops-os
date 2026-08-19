import importlib
import pathlib
import sys
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


class AirbnbStudioTests(unittest.TestCase):
    def setUp(self):
        self.credits = importlib.import_module("airbnb_credits")
        self.mod = importlib.import_module("airbnb_studio")
        # Isolate credit + project state to temp files.
        self.credits_tmp = HERE / "test_tmp_credits.json"
        self.proj_tmp = HERE / "test_tmp_projects.json"
        self.credits.CREDITS_FILE = self.credits_tmp.name
        self.mod.PROJECTS_FILE = self.proj_tmp.name

    def tearDown(self):
        for p in (self.credits_tmp, self.proj_tmp):
            if p.exists():
                p.unlink()

    def _any_real_slug(self):
        houses = importlib.import_module("airbnb_houses")
        for slug in houses.HOUSE_ORDER:
            if houses.get_house(slug)["walkthrough_exists"]:
                return slug
        return None

    def _house(self):
        return {
            "name": "Test House",
            "location": "Peoria, IL",
            "tagline": "A test stay.",
            "rating": "5.0",
            "booking_url": "https://airbnb.com/rooms/1",
        }

    def _shot(self, name, label, verify="verified"):
        slug = name.lower().replace(" ", "-")
        return {
            "source": {"kind": "url", "value": f"https://example.com/{slug}.jpg"},
            "name": name,
            "label": label,
            "desc": "",
            "chips": [],
            "verify": verify,
            "source_link": f"https://example.com/{slug}.jpg",
        }

    def _build_fake_project(self, shots):
        with mock.patch.object(self.mod.airbnb_houses, "get_house", return_value=self._house()), \
             mock.patch.object(self.mod.airbnb_houses, "curate_shots", return_value=shots):
            return self.mod.build_project("hickory", target_count=len(shots))

    def test_build_project_creates_16x9_walkthrough_legs_and_deferred_reel_plan(self):
        project = self._build_fake_project([
            self._shot("Front Exterior", "Exterior"),
            self._shot("Main Living", "Main Floor"),
            self._shot("Primary Bedroom", "Sleeping Space"),
            self._shot("Bathroom", "Bath"),
            self._shot("Backyard Patio", "Backyard"),
        ])

        self.assertEqual(["16:9"], project["formats"])
        self.assertTrue(project["reel_ready"])
        self.assertEqual(0, project["reel_clips"])
        self.assertEqual(project["tour_clips"], len(project["legs"]))
        self.assertEqual(project["clip_count"], len(project["legs"]))
        self.assertEqual(project["credit_estimate"]["clips"], len(project["legs"]))
        for leg in project["legs"]:
            for key in ("start_source", "end_source", "from_room", "to_room",
                        "camera_move", "prompt", "verify"):
                self.assertTrue(leg.get(key), f"leg missing {key}")

    def test_walkthrough_legs_order_exterior_to_main_to_sleeping_to_bath_to_outside(self):
        project = self._build_fake_project([
            self._shot("Backyard Patio", "Backyard"),
            self._shot("Upstairs Bedroom", "Upstairs"),
            self._shot("Front Exterior", "Exterior"),
            self._shot("Main Living", "Main Floor"),
            self._shot("Bathroom", "Bath"),
        ])

        ordered_rooms = [project["legs"][0]["from_room"]] + [leg["to_room"] for leg in project["legs"]]
        self.assertEqual(
            ["Front Exterior", "Main Living", "Upstairs Bedroom", "Bathroom", "Backyard Patio"],
            ordered_rooms,
        )
        self.assertEqual("entry", project["legs"][0]["kind"])
        self.assertEqual("exit", project["legs"][-1]["kind"])

    def test_waterfront_and_outdoor_living_do_not_jump_ahead_of_interiors(self):
        project = self._build_fake_project([
            self._shot("Millpoint Waterfront - Photo 1", "Gallery"),
            self._shot("Lakefront Patio", "Outdoor Living"),
            self._shot("Dining & Living Room", "Main Floor"),
            self._shot("Front of House", "Exterior"),
            self._shot("Bathroom", "Bath"),
            self._shot("Kayaks & Shoreline", "Waterfront"),
        ])

        ordered_rooms = [project["legs"][0]["from_room"]] + [leg["to_room"] for leg in project["legs"]]
        self.assertEqual(
            ["Front of House", "Dining & Living Room", "Bathroom", "Kayaks & Shoreline"],
            ordered_rooms,
        )

    def test_leg_verification_uses_worst_source_status(self):
        project = self._build_fake_project([
            self._shot("Front Exterior", "Exterior", verify="unverified"),
            self._shot("Main Living", "Main Floor", verify="verified"),
        ])

        leg = project["legs"][0]
        self.assertEqual("unverified", leg["verify"])
        self.assertEqual("unverified", leg["start_verify"])
        self.assertEqual("verified", leg["end_verify"])

    def test_estimate_scales_with_clip_cost(self):
        self.credits.set_clip_cost(20.0)
        est = self.credits.estimate(5)
        self.assertEqual(100.0, est["total"])
        self.assertLess(est["low"], est["total"])
        self.assertGreater(est["high"], est["total"])

    def test_affordable_guard(self):
        self.credits.set_clip_cost(10.0)
        self.credits.snapshot(50.0)
        est = self.credits.estimate(10)  # ~100, high 125 > 50
        self.assertFalse(self.credits.affordable(est))
        est_small = self.credits.estimate(2)  # ~20, high 25 < 50
        self.assertTrue(self.credits.affordable(est_small))

    def test_project_embed_shape(self):
        project = self._build_fake_project([
            self._shot("Front Exterior", "Exterior", verify="unverified"),
            self._shot("Main Living", "Main Floor", verify="verified"),
            self._shot("Backyard Patio", "Backyard", verify="verified"),
        ])
        e = self.mod.project_embed(project)
        self.assertIn(project["house_name"], e["title"])
        names = [f["name"] for f in e["fields"]]
        self.assertTrue(any("Credit estimate" in n for n in names))
        self.assertTrue(any("Walkthrough legs" in n for n in names))
        text = "\n".join(f["value"] for f in e["fields"])
        self.assertIn("Front Exterior -> Main Living", text)
        self.assertIn("REVIEW", text)
        self.assertIn("[review start]", text)


if __name__ == "__main__":
    unittest.main()
