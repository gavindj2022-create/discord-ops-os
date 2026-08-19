import importlib
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


SAMPLE_JOB = {
    "id": "abq-test",
    "house_name": "Test House",
    "formats": ["16:9"],
    "clip_count": 1,
    "tour_clips": 1,
    "reel_clips": 0,
    "credit_estimate": {"total": 7.5, "low": 5.6, "high": 9.4},
    "legs": [
        {
            "n": 1,
            "from_room": "Front Exterior",
            "to_room": "Main Living",
            "start_source": {"kind": "url", "value": "https://example.com/front.jpg"},
            "end_source": {"kind": "url", "value": "https://example.com/living.jpg"},
            "camera_move": "entry glide",
            "prompt": "entry glide. Continuous walkthrough.",
            "verify": "verified",
            "start_verify": "verified",
            "end_verify": "verified",
        }
    ],
}


class AirbnbWorkerTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("airbnb_worker")

    def test_job_spec_text_prints_start_and_end_sources_for_legs(self):
        text = self.mod.job_spec_text(SAMPLE_JOB)

        self.assertIn("Front Exterior -> Main Living", text)
        self.assertIn("start: https://example.com/front.jpg", text)
        self.assertIn("end: https://example.com/living.jpg", text)
        self.assertIn("entry glide", text)

    def test_verification_errors_block_mismatched_legs(self):
        job = dict(SAMPLE_JOB)
        job["legs"] = [dict(SAMPLE_JOB["legs"][0], verify="mismatch")]

        errors = self.mod.verification_errors(job)

        self.assertEqual(1, len(errors))
        self.assertIn("Front Exterior -> Main Living", errors[0])

    def test_job_legs_prefers_new_leg_schema(self):
        job = dict(SAMPLE_JOB)
        job["shots"] = [{"n": 99}]

        self.assertEqual(SAMPLE_JOB["legs"], self.mod.job_legs(job))


if __name__ == "__main__":
    unittest.main()
