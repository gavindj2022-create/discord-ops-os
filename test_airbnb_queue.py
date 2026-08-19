import importlib
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))


SAMPLE_PROJECT = {
    "id": "ab-test-1",
    "slug": "hickory",
    "house_name": "Hickory Hideaway",
    "tagline": "Perfect 5.0 rating.",
    "booking_url": "https://airbnb.com/rooms/1",
    "formats": ["16:9"],
    "shots": [
        {"n": 1, "source": {"kind": "file", "value": "/x.jpg"}, "name": "Exterior",
         "caption": "Sleeps 10", "verify": "unverified"},
    ],
    "legs": [
        {"n": 1, "start_source": {"kind": "file", "value": "/x.jpg"},
         "end_source": {"kind": "url", "value": "https://x"}, "from_room": "Exterior",
         "to_room": "Living", "camera_move": "entry glide", "prompt": "...",
         "verify": "unverified", "start_verify": "unverified", "end_verify": "verified"},
        {"n": 2, "start_source": {"kind": "url", "value": "https://x"},
         "end_source": {"kind": "url", "value": "https://y"}, "from_room": "Living",
         "to_room": "Backyard", "camera_move": "exit glide", "prompt": "...",
         "verify": "verified", "start_verify": "verified", "end_verify": "verified"},
    ],
    "tour_clips": 2,
    "reel_clips": 0,
    "clip_count": 2,
    "credit_estimate": {"clips": 2, "per_clip": 10.0, "total": 20.0, "low": 15.0, "high": 25.0},
}


class AirbnbQueueTests(unittest.TestCase):
    def setUp(self):
        self.credits = importlib.import_module("airbnb_credits")
        self.mod = importlib.import_module("airbnb_queue")
        self.queue_tmp = HERE / "test_tmp_airbnb_queue.json"
        self.credits_tmp = HERE / "test_tmp_airbnb_credits2.json"
        self.mod.QUEUE_FILE = self.queue_tmp.name
        self.credits.CREDITS_FILE = self.credits_tmp.name
        # Neutralize all webhook traffic.
        self.mod.post_webhook = lambda *a, **k: {"id": "111"}
        self.mod.edit_webhook_message = lambda *a, **k: {"id": "111"}
        self.mod._hook = lambda key=None: "https://webhook.test/x"
        self.credits.post_ledger = lambda *a, **k: None
        self.credits.low_balance_warning = lambda *a, **k: None

    def tearDown(self):
        for p in (self.queue_tmp, self.credits_tmp):
            if p.exists():
                p.unlink()

    def test_enqueue_creates_queued_job(self):
        job = self.mod.enqueue(SAMPLE_PROJECT)
        self.assertEqual("queued", job["status"])
        self.assertEqual(2, job["clip_count"])
        self.assertEqual(2, len(job["legs"]))
        self.assertEqual(1, len(self.mod.pending_jobs()))

    def test_enqueue_can_enforce_one_active_airbnb_job(self):
        first = self.mod.enqueue(SAMPLE_PROJECT, enforce_one_at_a_time=True)
        self.assertEqual([first["id"]], [j["id"] for j in self.mod.active_jobs()])

        with self.assertRaisesRegex(RuntimeError, "active Airbnb render"):
            self.mod.enqueue(SAMPLE_PROJECT, enforce_one_at_a_time=True)

    def test_lifecycle_transitions(self):
        job = self.mod.enqueue(SAMPLE_PROJECT)
        jid = job["id"]
        self.mod.mark_generating(jid, credit_before=100.0)
        self.assertEqual("generating", self.mod.get_job(jid)["status"])
        self.assertEqual(100.0, self.mod.get_job(jid)["credit_before"])

        self.mod.mark_ready(
            jid,
            clips=[{"format": "16:9", "room": "Exterior", "url": "https://m/1.mp4"},
                   {"format": "9:16", "room": "Exterior", "url": "https://m/2.mp4"}],
            credit_after=70.0,
        )
        done = self.mod.get_job(jid)
        self.assertEqual("ready", done["status"])
        self.assertEqual(30.0, done["results"]["spent"])  # 100 - 70

    def test_live_counter_starts_and_updates(self):
        job = self.mod.enqueue(SAMPLE_PROJECT)
        jid = job["id"]
        self.mod.mark_generating(jid, credit_before=100.0)
        msg = self.mod.start_live_counter(jid)
        self.assertEqual("111", self.mod.get_job(jid)["live_msg_id"])
        # update returns the edited payload without raising
        result = self.mod.update_live_counter(jid, 1, 10.0, 90.0, "Exterior")
        self.assertIsNotNone(result)

    def test_record_spend_in_ledger(self):
        job = self.mod.enqueue(SAMPLE_PROJECT)
        jid = job["id"]
        self.mod.mark_generating(jid, credit_before=100.0)
        self.mod.mark_ready(jid, clips=[], credit_after=72.0)
        ledger = self.credits.ledger()
        self.assertEqual(1, len(ledger))
        self.assertEqual(28.0, ledger[0]["spent"])


if __name__ == "__main__":
    unittest.main()
