"""House registry for the Higgsfield Airbnb studio.

The four Short Term Retreats properties already publish every listing photo in
their walkthrough pages on disk:

    C:\\Users\\ninja\\OneDrive\\Desktop\\STR Website\\walkthrough\\<slug>\\index.html

Each page embeds a `PROPERTY` object with a `rooms: [...]` array (curated, in
tour order, each with an image + name + description + chips) and a `gallery:
[...]` array (every other listing photo). This module reads those files, parses
the photo lists, normalizes each photo into a generation source the worker can
feed to Higgsfield, and pairs them with baked-in marketing metadata (tagline,
amenities, rating) so the studio can write feature captions without re-scraping.

Photo sources are normalized to one of:
    {"kind": "url",  "value": "https://a0.muscache.com/..."}   # public CDN → media_import_url
    {"kind": "file", "value": "C:\\...\\images\\hickory-front.jpeg"}  # local → media_upload

No network calls and no Discord here — pure parsing, safe to import in tests.
"""

import argparse
import base64
import json
import re
import sys
import urllib.parse
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Root of the live STR website (where /walkthrough and /images live).
STR_ROOT = Path(r"C:\Users\ninja\OneDrive\Desktop\STR Website")
PHOTO_DATA_PATH = STR_ROOT / "photo_data.json"

# Baked marketing metadata per house (gathered from the live site). The studio
# uses tagline + amenities + rating to write on-screen feature captions; the
# parser fills in the photos.
HOUSES = {
    "hickory": {
        "slug": "hickory",
        "name": "Hickory Hideaway",
        "location": "East Peoria, IL",
        "tagline": "Perfect 5.0 rating. Heated pool. Two king suites.",
        "sleeps": 10,
        "beds": "3BD / 2.5BA",
        "rating": "5.0",
        "reviews": 4,
        "amenities": ["Heated Pool", "Cabana Hot Tub", "2 King Suites",
                      "Multi-Level", "8 Min to Casino", "Pet Friendly"],
        "booking_url": "https://airbnb.com/rooms/100000000000000000",
    },
    "westgate": {
        "slug": "westgate",
        "name": "Westgate Oasis",
        "location": "Washington, IL",
        "tagline": "Sleeps twelve. Pool, hot tub, fenced yard. Top 5% on Airbnb.",
        "sleeps": 12,
        "beds": "4BD / 2BA",
        "rating": "4.97",
        "reviews": 68,
        "amenities": ["18x36 Pool", "Year-Round Hot Tub", "Four-Season Room",
                      "Dining for 12", "Fenced Yard", "Pet Friendly"],
        "booking_url": "https://airbnb.com/rooms/100000000000001111",
    },
    "galena": {
        "slug": "galena",
        "name": "Galena Shores Beach House",
        "location": "Peoria Heights, IL",
        "tagline": "Historic Illinois River retreat. Sandy beach. Arcade classics.",
        "sleeps": 6,
        "beds": "2BD / 2BA",
        "rating": "4.94",
        "reviews": 32,
        "amenities": ["Private Sandy Beach", "2 Kayaks", "Golden Tee 3D",
                      "Ping-Pong", "Canopy King Bed", "Pet Friendly"],
        "booking_url": "https://airbnb.com/rooms/100000000000002222",
    },
    "milpoint": {
        "slug": "milpoint",
        "name": "Millpoint Waterfront",
        "location": "East Peoria (Springbay), IL",
        "tagline": "Private lake access. Bald eagles. Bonfire sunsets.",
        "sleeps": 6,
        "beds": "2BD / 2BA",
        "rating": "4.95",
        "reviews": 153,
        "amenities": ["Private Boat Ramp", "2 Kayaks", "Bonfire Pit",
                      "Peoria Lake", "Fast WiFi", "Pet Friendly"],
        "booking_url": "https://airbnb.com/rooms/100000000000003333",
    },
}

# Order houses are listed / buttoned in Discord.
HOUSE_ORDER = ["hickory", "westgate", "galena", "milpoint"]

_QUOTED = re.compile(r"'((?:[^'\\]|\\.)*)'")


def walkthrough_path(slug):
    return STR_ROOT / "walkthrough" / slug / "index.html"


def _unescape(text):
    return (text or "").replace("\\'", "'").replace('\\"', '"')


def _string_field(block, key):
    m = re.search(rf"{key}\s*:\s*'((?:[^'\\]|\\.)*)'", block)
    return _unescape(m.group(1)) if m else ""


def _chips_field(block):
    m = re.search(r"chips\s*:\s*\[([^\]]*)\]", block)
    if not m:
        return []
    return [_unescape(x) for x in _QUOTED.findall(m.group(1))]


def _normalize_source(image):
    """Turn a PROPERTY image reference into a generation source dict."""
    image = (image or "").strip()
    if image.startswith("http"):
        return {"kind": "url", "value": image, "raw": image}
    # Local path like '/images/hickory-front.jpeg' or 'images/x.png'.
    rel = image.lstrip("/")
    return {"kind": "file", "value": str((STR_ROOT / rel).resolve()), "raw": image}


def _load_photo_data():
    if not PHOTO_DATA_PATH.exists():
        return {}
    try:
        return json.loads(PHOTO_DATA_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _listing_id_from_booking_url(url):
    m = re.search(r"/rooms/(\d+)", url or "")
    return m.group(1) if m else ""


def listing_id_for(slug):
    """Return the authoritative Airbnb listing id for a house."""
    photo_data = _load_photo_data().get(slug, {})
    if photo_data.get("listing_id"):
        return str(photo_data["listing_id"])
    return _listing_id_from_booking_url(HOUSES.get(slug, {}).get("booking_url", ""))


def _decode_hosting_token(token):
    token = urllib.parse.unquote(token or "")
    if token.isdigit():
        return token
    padded = token + ("=" * (-len(token) % 4))
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            decoded = decoder(padded).decode("utf-8", errors="replace")
        except Exception:
            continue
        m = re.search(r"(\d{10,})", decoded)
        if m:
            return m.group(1)
    return ""


def _extract_hosting_listing_ids(value):
    """Extract listing ids from Airbnb Hosting-* CDN path segments."""
    ids = []
    for token in re.findall(r"Hosting-([^/?#]+)", value or ""):
        listing_id = _decode_hosting_token(token)
        if listing_id:
            ids.append(listing_id)
    return ids


def classify_source(slug, source):
    """Classify source attribution for a house.

    verified: source embeds this house's listing id.
    mismatch: source embeds a different listing id.
    unverified: bare UUID/local/unparseable source.
    """
    value = source.get("value", "") if isinstance(source, dict) else str(source or "")
    expected = listing_id_for(slug)
    ids = _extract_hosting_listing_ids(value)
    if not ids or not expected:
        return "unverified"
    return "verified" if all(i == expected for i in ids) else "mismatch"


def _parse_rooms(property_block):
    """Return ordered room dicts from the `rooms: [...]` array."""
    m = re.search(r"rooms\s*:\s*\[(.*?)\]\s*,\s*gallery", property_block, re.DOTALL)
    if not m:
        return []
    rooms_str = m.group(1)
    rooms = []
    for block in re.findall(r"\{[^{}]*\}", rooms_str):
        image = _string_field(block, "image")
        if not image:
            continue
        rooms.append({
            "id": _string_field(block, "id"),
            "name": _string_field(block, "name"),
            "label": _string_field(block, "label"),
            "desc": _string_field(block, "desc"),
            "chips": _chips_field(block),
            "source": _normalize_source(image),
        })
    return rooms


def _parse_gallery(property_block):
    """Return ordered photo URLs from the `gallery: [...]` array."""
    m = re.search(r"gallery\s*:\s*\[(.*?)\]\s*\}?\s*;", property_block, re.DOTALL)
    if not m:
        return []
    return [u for u in _QUOTED.findall(m.group(1)) if u.strip()]


def get_house(slug):
    """Return the house metadata + parsed photos, or None if unknown/missing."""
    meta = HOUSES.get(slug)
    if not meta:
        return None
    path = walkthrough_path(slug)
    rooms, gallery = [], []
    if path.exists():
        text = path.read_text(encoding="utf-8", errors="replace")
        block = text[text.find("const PROPERTY"):] if "const PROPERTY" in text else text
        rooms = _parse_rooms(block)
        gallery = _parse_gallery(block)
    house = dict(meta)
    house["listing_id"] = listing_id_for(slug)
    house["walkthrough_exists"] = path.exists()
    house["rooms"] = rooms
    house["gallery"] = [_normalize_source(u) for u in gallery]
    house["photo_count"] = len(rooms) + len(house["gallery"])
    return house


def list_houses():
    """Return all houses (metadata + photo counts) in display order."""
    return [get_house(slug) for slug in HOUSE_ORDER if get_house(slug)]


def curate_shots(slug, target_count=12):
    """Pick + order the best photos for a video, in tour flow.

    Rooms come first (the site already curates them in tour order: exterior →
    living → kitchen → suites → feature), then we top up from the gallery to
    `target_count`, de-duping by photo URL/path. Each shot carries the room
    name + description so the studio can caption it.
    """
    house = get_house(slug)
    if not house:
        return []
    shots, seen = [], set()

    def add(source, name, label, desc, chips):
        key = source["value"]
        if key in seen:
            return
        verify = classify_source(slug, source)
        if verify == "mismatch":
            return
        seen.add(key)
        shots.append({
            "source": source,
            "name": name,
            "label": label,
            "desc": desc,
            "chips": chips,
            "verify": verify,
            "source_listing_ids": _extract_hosting_listing_ids(key),
            "source_link": key,
        })

    for room in house["rooms"]:
        add(room["source"], room["name"], room["label"], room["desc"], room["chips"])

    for i, source in enumerate(house["gallery"]):
        if len(shots) >= target_count:
            break
        add(source, f"{house['name']} — Photo {i + 1}", "Gallery", "", [])

    return shots[:target_count]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Inspect the Higgsfield Airbnb house registry.")
    parser.add_argument("--list", action="store_true", help="List all houses + photo counts.")
    parser.add_argument("--house", metavar="SLUG", help="Show one house's curated shot list.")
    args = parser.parse_args(argv)

    if args.house:
        house = get_house(args.house)
        if not house:
            print(f"Unknown house: {args.house}. Known: {', '.join(HOUSE_ORDER)}")
            return
        print(f"{house['name']} ({house['location']}) — {house['rating']}★ ({house['reviews']})")
        print(f"  walkthrough file present: {house['walkthrough_exists']}")
        print(f"  rooms: {len(house['rooms'])}   gallery: {len(house['gallery'])}   "
              f"total photos: {house['photo_count']}")
        shots = curate_shots(args.house)
        print(f"\n  curated shots ({len(shots)}):")
        for i, s in enumerate(shots, 1):
            print(f"   {i:>2}. [{s['source']['kind']}/{s.get('verify', 'unverified')}] {s['name']}")
        return

    # default + --list
    for house in list_houses():
        flag = "" if house["walkthrough_exists"] else "  ⚠ walkthrough file missing"
        print(f"{house['slug']:<9} {house['name']:<28} "
              f"rooms={len(house['rooms']):>2} gallery={len(house['gallery']):>2} "
              f"total={house['photo_count']:>3}{flag}")


if __name__ == "__main__":
    main()
