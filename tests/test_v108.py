"""v1.0.8 checks: aircraft photo lookup, type fallback, bounded cache, offline SVG."""

from __future__ import annotations

import json
import unittest
import urllib.error
from pathlib import Path
from dashboard import aircraft_photos, demo


ROOT = Path(__file__).resolve().parents[1]


def _json_bytes(payload: dict) -> tuple[bytes, str]:
    return json.dumps(payload).encode("utf-8"), "application/json"


class AircraftPhotoLookupTests(unittest.TestCase):
    def setUp(self):
        aircraft_photos.clear_cache()
        aircraft_photos._fetch_impl = None

    def tearDown(self):
        aircraft_photos.clear_cache()
        aircraft_photos._fetch_impl = None

    def test_type_pages_cover_common_icao_codes(self):
        self.assertEqual(aircraft_photos.type_page("EUFI"), "Eurofighter Typhoon")
        self.assertEqual(aircraft_photos.type_page("A400"), "Airbus A400M Atlas")
        self.assertEqual(aircraft_photos.type_page("A332", True), "Airbus A330 MRTT")
        self.assertEqual(aircraft_photos.type_page("C17"), "Boeing C-17 Globemaster III")
        self.assertEqual(aircraft_photos.type_page("HAWK"), "BAE Systems Hawk")
        self.assertEqual(aircraft_photos.type_page("F15"), "McDonnell Douglas F-15 Eagle")
        self.assertEqual(aircraft_photos.type_page("F35"), "Lockheed Martin F-35 Lightning II")
        self.assertEqual(aircraft_photos.type_page("H47"), "Boeing CH-47 Chinook")
        self.assertEqual(aircraft_photos.type_page("B738"), "Boeing 737 Next Generation")
        self.assertEqual(aircraft_photos.type_page("A320"), "Airbus A320 family")
        self.assertEqual(aircraft_photos.type_page("A359"), "Airbus A350")
        self.assertEqual(aircraft_photos.type_page("B77W"), "Boeing 777")
        self.assertEqual(aircraft_photos.type_page("B789"), "Boeing 787 Dreamliner")
        self.assertEqual(aircraft_photos.type_page("E190"), "Embraer E-Jet family")
        self.assertEqual(aircraft_photos.type_page("AT76"), "ATR 72")
        self.assertEqual(aircraft_photos.type_page("DH8D"), "De Havilland Canada Dash 8")

    def test_planespotters_parser_keeps_credit_and_large_thumb(self):
        parsed = aircraft_photos.parse_planespotters({
            "photos": [{
                "thumbnail": {"src": "https://t.plnspttrs.net/1/2_t.jpg"},
                "thumbnail_large": {"src": "https://t.plnspttrs.net/1/2_280.jpg"},
                "photographer": "Marvin Knitl",
                "link": "https://www.planespotters.net/photo/1/zz330",
            }]
        })
        self.assertEqual(parsed["source"], "planespotters")
        self.assertEqual(parsed["imageUrl"], "https://t.plnspttrs.net/1/2_280.jpg")
        self.assertIn("Marvin Knitl", parsed["credit"])
        self.assertEqual(aircraft_photos.parse_planespotters({"photos": []}), {})

    def test_hex_lookup_then_registration_then_type_photo(self):
        calls = []

        def fake_fetch(url, timeout, max_bytes, accept):
            calls.append(url)
            self.assertLessEqual(timeout, 4)
            if "/hex/" in url:
                return _json_bytes({"photos": []})
            if "/reg/" in url:
                return _json_bytes({"photos": []})
            if "wikipedia.org/api/rest_v1/page/summary/" in url:
                return _json_bytes({
                    "title": "Eurofighter Typhoon",
                    "thumbnail": {"source": "https://thumb.wikimedia.org/wikipedia/commons/thumb/3/3c/Typhoon.jpg/330px-Typhoon.jpg"},
                })
            raise AssertionError(url)

        aircraft_photos._fetch_impl = fake_fetch
        meta = aircraft_photos.lookup("43c6f3", "ZK356", "EUFI", True)
        self.assertTrue(meta["ok"])
        self.assertEqual(meta["source"], "wikipedia")
        self.assertEqual(meta["kind"], "type")
        self.assertIn("/960px-", meta["imageUrl"])
        self.assertTrue(any("/hex/43c6f3" in url for url in calls))
        self.assertTrue(any("/reg/ZK356" in url for url in calls))
        self.assertTrue(any("Eurofighter_Typhoon" in url for url in calls))

        calls.clear()
        aircraft_photos.clear_cache()

        def airframe_fetch(url, timeout, max_bytes, accept):
            calls.append(url)
            if "/hex/" in url:
                return _json_bytes({
                    "photos": [{
                        "thumbnail_large": {"src": "https://t.plnspttrs.net/9/zz330_280.jpg"},
                        "photographer": "Marvin Knitl",
                        "link": "https://www.planespotters.net/photo/9/zz330",
                    }]
                })
            raise AssertionError("registration and type lookup should not run after a hex hit: " + url)

        aircraft_photos._fetch_impl = airframe_fetch
        meta = aircraft_photos.lookup("43c6f3", "ZZ330", "A332", True)
        self.assertEqual(meta["source"], "planespotters")
        self.assertEqual(meta["kind"], "airframe")
        self.assertEqual(len(calls), 1)

    def test_bounded_cache_and_reuse(self):
        hits = {"n": 0}

        def fake_fetch(url, timeout, max_bytes, accept):
            hits["n"] += 1
            return _json_bytes({
                "photos": [{
                    "thumbnail_large": {"src": "https://t.plnspttrs.net/1/a_280.jpg"},
                    "photographer": "A. Spotter",
                }]
            })

        aircraft_photos._fetch_impl = fake_fetch
        first = aircraft_photos.lookup("abc123", "G-TEST", "A320", False)
        second = aircraft_photos.lookup("abc123", "G-TEST", "A320", False)
        self.assertEqual(first["credit"], second["credit"])
        self.assertEqual(hits["n"], 1)

        for index in range(aircraft_photos.META_CAP + 12):
            hex_id = f"{index:06x}"
            aircraft_photos.lookup(hex_id, "", "A320", False)
        sizes = aircraft_photos.cache_sizes()
        self.assertLessEqual(sizes["meta"], aircraft_photos.META_CAP)
        self.assertLessEqual(sizes["thumbs"], aircraft_photos.THUMB_CAP)

        jpeg = b"\xff\xd8\xff" + b"x" * 40
        for index in range(aircraft_photos.THUMB_CAP + 8):
            aircraft_photos._cache_put(aircraft_photos._thumbs, f"k{index}", jpeg, aircraft_photos.THUMB_CAP)
        self.assertLessEqual(aircraft_photos.cache_sizes()["thumbs"], aircraft_photos.THUMB_CAP)

    def test_offline_falls_back_without_raising(self):
        def boom(url, timeout, max_bytes, accept):
            raise urllib.error.URLError("offline")

        aircraft_photos._fetch_impl = boom
        meta = aircraft_photos.lookup("43c12a", "ZZ330", "A332", True)
        self.assertFalse(meta["ok"])
        self.assertEqual(meta["source"], "svg")
        data, again = aircraft_photos.thumbnail("43c12a", "ZZ330", "A332", True)
        self.assertEqual(data, b"")
        self.assertEqual(again["source"], "svg")

    def test_rejects_unsafe_ids_and_hosts(self):
        self.assertEqual(aircraft_photos.clean_hex("../etc/passwd"), "")
        self.assertEqual(aircraft_photos.clean_reg("ZZ330;rm"), "")
        self.assertEqual(aircraft_photos.clean_type("A332/../x"), "")
        self.assertFalse(aircraft_photos.host_allowed("https://evil.example/photo.jpg"))
        self.assertFalse(aircraft_photos.host_allowed("http://t.plnspttrs.net/x.jpg"))
        self.assertTrue(aircraft_photos.host_allowed("https://t.plnspttrs.net/x.jpg"))
        self.assertTrue(aircraft_photos.host_allowed("https://thumb.wikimedia.org/wikipedia/commons/thumb/a.jpg"))
        parsed = aircraft_photos.parse_planespotters({
            "photos": [{"thumbnail_large": {"src": "https://evil.example/x.jpg"}, "photographer": "Nope"}]
        })
        self.assertEqual(parsed, {})

    def test_timeout_stays_short(self):
        self.assertGreaterEqual(aircraft_photos.PHOTO_TIMEOUT, 3)
        self.assertLessEqual(aircraft_photos.PHOTO_TIMEOUT, 4)


class HomeTileAndVersionTests(unittest.TestCase):
    def test_home_markup_and_version(self):
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.18")
        self.assertIn("aircraftShot", js)
        self.assertIn("/media/aircraft?", js)
        self.assertIn("radar-map-photo", js)
        self.assertIn("object-fit:cover", css.replace(" ", ""))
        self.assertIn(".radar .shot", css)
        self.assertEqual(demo.radar()["featured"]["registration"], "ZZ330")
        self.assertEqual(demo.system()["version"], "1.0.18")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Dalewood", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)


if __name__ == "__main__":
    unittest.main()
