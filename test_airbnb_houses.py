import importlib
import pathlib
import sys
import unittest
import base64
import urllib.parse
from unittest import mock

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))

SAMPLE = """
const PROPERTY = {
  name: 'Test House',
  bookingUrl: 'https://airbnb.com/rooms/1',
  rooms: [
    { id: 'exterior', name: 'Front Exterior', label: 'Exterior', desc: 'A nice front.', chips: ['East Peoria','Sleeps 10'], image: '/images/test-front.jpeg' },
    { id: 'kitchen', name: 'Chef\\'s Kitchen', label: 'Main', desc: 'It\\'s modern.', chips: ['Granite'], image: 'https://a0.muscache.com/im/pictures/aaa.png?im_w=1200' }
  ],
  gallery: [
    'https://a0.muscache.com/im/pictures/bbb.jpeg?im_w=1200',
    'https://a0.muscache.com/im/pictures/aaa.png?im_w=1200'
  ]
};
"""


class AirbnbHousesParseTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("airbnb_houses")

    def test_normalize_source_url_vs_file(self):
        url = self.mod._normalize_source("https://a0.muscache.com/x.jpg")
        self.assertEqual("url", url["kind"])
        local = self.mod._normalize_source("/images/test-front.jpeg")
        self.assertEqual("file", local["kind"])
        self.assertIn("images", local["value"].lower())

    def test_parse_rooms_handles_escaped_apostrophes(self):
        rooms = self.mod._parse_rooms(SAMPLE)
        self.assertEqual(2, len(rooms))
        self.assertEqual("Front Exterior", rooms[0]["name"])
        self.assertEqual("Chef's Kitchen", rooms[1]["name"])
        self.assertEqual("It's modern.", rooms[1]["desc"])
        self.assertEqual(["East Peoria", "Sleeps 10"], rooms[0]["chips"])
        self.assertEqual("file", rooms[0]["source"]["kind"])
        self.assertEqual("url", rooms[1]["source"]["kind"])

    def test_parse_gallery(self):
        gallery = self.mod._parse_gallery(SAMPLE)
        self.assertEqual(2, len(gallery))
        self.assertTrue(all(u.startswith("http") for u in gallery))


class AirbnbHousesRegistryTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("airbnb_houses")

    def test_four_houses_registered(self):
        self.assertEqual(4, len(self.mod.HOUSE_ORDER))
        for slug in self.mod.HOUSE_ORDER:
            meta = self.mod.HOUSES[slug]
            for key in ("name", "tagline", "amenities", "booking_url"):
                self.assertTrue(meta.get(key), f"{slug} missing {key}")

    def test_real_walkthroughs_parse(self):
        """If the live STR files are present, every house parses photos."""
        for slug in self.mod.HOUSE_ORDER:
            house = self.mod.get_house(slug)
            self.assertIsNotNone(house)
            if not house["walkthrough_exists"]:
                self.skipTest(f"walkthrough file for {slug} not on this machine")
            self.assertGreater(house["photo_count"], 0)

    def test_curate_dedupes_and_caps(self):
        for slug in self.mod.HOUSE_ORDER:
            house = self.mod.get_house(slug)
            if not house["walkthrough_exists"]:
                self.skipTest(f"walkthrough file for {slug} not on this machine")
            shots = self.mod.curate_shots(slug, target_count=10)
            self.assertLessEqual(len(shots), 10)
            values = [s["source"]["value"] for s in shots]
            self.assertEqual(len(values), len(set(values)), "shots must be deduped")
            self.assertTrue(all(s.get("verify") for s in shots), "shots must carry verification status")


class AirbnbHousesVerificationTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("airbnb_houses")

    def test_classify_source_verifies_matching_numeric_hosting_id(self):
        source = {
            "kind": "url",
            "value": "https://a0.muscache.com/im/pictures/hosting/"
                     "Hosting-100000000000000000/original/photo.jpeg?im_w=1200",
        }

        self.assertEqual("verified", self.mod.classify_source("hickory", source))

    def test_classify_source_detects_foreign_numeric_hosting_id(self):
        source = {
            "kind": "url",
            "value": "https://a0.muscache.com/im/pictures/hosting/"
                     "Hosting-100000000000002222/original/photo.jpeg?im_w=1200",
        }

        self.assertEqual("mismatch", self.mod.classify_source("hickory", source))

    def test_classify_source_verifies_encoded_hosting_id(self):
        encoded = urllib.parse.quote(
            base64.b64encode(b"StaySupplyListing:100000000000001111").decode("ascii")
        )
        source = {
            "kind": "url",
            "value": f"https://a0.muscache.com/im/pictures/miso/Hosting-{encoded}/original/photo.jpeg",
        }

        self.assertEqual("verified", self.mod.classify_source("westgate", source))

    def test_classify_source_flags_bare_uuid_and_local_files_unverified(self):
        bare_uuid = {
            "kind": "url",
            "value": "https://a0.muscache.com/im/pictures/"
                     "01a38199-3c35-4069-a9e8-d3da25162656.jpg?im_w=1200",
        }
        local = {"kind": "file", "value": str(HERE / "images" / "hickory-front.jpeg")}

        self.assertEqual("unverified", self.mod.classify_source("milpoint", bare_uuid))
        self.assertEqual("unverified", self.mod.classify_source("hickory", local))

    def test_curate_shots_drops_foreign_hosting_and_keeps_bare_uuid_with_flag(self):
        fake_house = {
            "name": "Hickory Hideaway",
            "rooms": [
                {
                    "source": {
                        "kind": "url",
                        "value": "https://a0.muscache.com/im/pictures/hosting/"
                                 "Hosting-100000000000002222/original/foreign.jpeg",
                    },
                    "name": "Foreign Room",
                    "label": "Main Floor",
                    "desc": "",
                    "chips": [],
                },
                {
                    "source": {
                        "kind": "url",
                        "value": "https://a0.muscache.com/im/pictures/"
                                 "01a38199-3c35-4069-a9e8-d3da25162656.jpg?im_w=1200",
                    },
                    "name": "Bare UUID Exterior",
                    "label": "Exterior",
                    "desc": "",
                    "chips": [],
                },
            ],
            "gallery": [],
        }

        with mock.patch.object(self.mod, "get_house", return_value=fake_house):
            shots = self.mod.curate_shots("hickory", target_count=5)

        self.assertEqual(["Bare UUID Exterior"], [s["name"] for s in shots])
        self.assertEqual("unverified", shots[0]["verify"])
        self.assertIn("source_link", shots[0])


if __name__ == "__main__":
    unittest.main()
