"""v1.0.9 checks: dark radar map tiles, slower slideshow, day/night screen timeout."""

from __future__ import annotations

import json
import tempfile
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path

from dashboard import maptiles, radar
from dashboard.configstore import Store, default_config, migrate_config
from dashboard.server import idle_settings, is_day_timeout_window, screen_off_minutes_at


ROOT = Path(__file__).resolve().parents[1]
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


class RadarMapTileTests(unittest.TestCase):
    def setUp(self):
        maptiles.clear_cache()
        maptiles._fetch_impl = None
        maptiles.set_cache_dir(None)

    def tearDown(self):
        maptiles.clear_cache()
        maptiles._fetch_impl = None
        maptiles.set_cache_dir(None)

    def test_cropton_tile_and_home_projection(self):
        lat, lon = 54.294, -0.840
        zoom = 10
        tx, ty = maptiles.tile_xy(lon, lat, zoom)
        self.assertEqual((tx, ty), (509, 327))
        x, y = maptiles.lonlat_to_world(lon, lat, zoom)
        back_lat, back_lon = maptiles.world_to_lonlat(x, y, zoom)
        self.assertAlmostEqual(back_lat, lat, places=4)
        self.assertAlmostEqual(back_lon, lon, places=4)
        layout = maptiles.layout(lat, lon, 50, 1600, 860)
        self.assertGreaterEqual(layout["zoom"], maptiles.MIN_ZOOM)
        self.assertLessEqual(layout["zoom"], maptiles.MAX_ZOOM)
        self.assertAlmostEqual(layout["homeX"], 800, places=3)
        self.assertAlmostEqual(layout["homeY"], 430, places=3)
        self.assertTrue(layout["tiles"])
        self.assertLessEqual(len(layout["tiles"]), 48)
        self.assertEqual(maptiles.zoom_for_range(54.294, 25, 1600, 860), 9)
        self.assertEqual(maptiles.zoom_for_range(54.294, 50, 1600, 860), 8)
        self.assertEqual(maptiles.zoom_for_range(54.294, 100, 1600, 860), 7)
        home = maptiles.project(lat, lon, lat, lon, layout["zoom"], 1600, 860)
        self.assertAlmostEqual(home[0], 800, places=3)
        self.assertAlmostEqual(home[1], 430, places=3)
        plane = maptiles.project(54.34, -0.72, lat, lon, layout["zoom"], 1600, 860)
        self.assertGreater(plane[0], home[0])
        self.assertLess(plane[1], home[1])

    def test_range_zoom_and_tile_url(self):
        close = maptiles.zoom_for_range(54.294, 25, 1600, 860)
        wide = maptiles.zoom_for_range(54.294, 100, 1600, 860)
        self.assertGreaterEqual(close, wide)
        self.assertEqual(maptiles.clamp_range(48), 50)
        self.assertEqual(maptiles.clamp_range(100), 100)
        self.assertTrue(maptiles.valid_tile(10, 509, 327))
        self.assertFalse(maptiles.valid_tile(4, 1, 1))
        self.assertFalse(maptiles.valid_tile(10, -1, 0))
        url = maptiles.tile_url(10, 509, 327)
        self.assertEqual(url, "https://tile.openstreetmap.org/10/509/327.png")
        self.assertNotIn("api_key", url)
        self.assertNotIn("token", url)

    def test_offline_fallback_and_bounded_cache(self):
        def boom(url, timeout, max_bytes):
            raise urllib.error.URLError("offline")

        maptiles._fetch_impl = boom
        self.assertEqual(maptiles.fetch_tile(10, 509, 327), b"")
        self.assertTrue(maptiles.is_offline())
        self.assertEqual(maptiles.fetch_tile(99, 0, 0), b"")

        hits = {"n": 0}

        def fake(url, timeout, max_bytes):
            hits["n"] += 1
            self.assertIn("tile.openstreetmap.org/", url)
            self.assertLessEqual(timeout, 4)
            return PNG

        maptiles.clear_cache()
        maptiles._fetch_impl = fake
        first = maptiles.fetch_tile(10, 509, 327)
        second = maptiles.fetch_tile(10, 509, 327)
        self.assertEqual(first, PNG)
        self.assertEqual(second, PNG)
        self.assertEqual(hits["n"], 1)
        for index in range(maptiles.MEMORY_CAP + 8):
            maptiles.fetch_tile(10, 500 + (index % 20), 320 + (index % 10))
        self.assertLessEqual(maptiles.cache_sizes()["memory"], maptiles.MEMORY_CAP)

    def test_radar_range_converts_to_nautical_miles(self):
        self.assertEqual(radar.miles_to_nm(25), 22)
        self.assertEqual(radar.miles_to_nm(50), 43)
        self.assertEqual(radar.miles_to_nm(100), 87)
        self.assertEqual(radar.miles_to_nm(5), 4)
        self.assertEqual(radar.miles_to_nm(10), 9)


class ScreensaverAndTimeoutTests(unittest.TestCase):
    def test_slide_default_and_old_fast_values_migrate(self):
        defaults = default_config()
        self.assertEqual(defaults["display"]["slideSeconds"], 180)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "ecowitt": {"apiKey": "keep-this-key"},
                "display": {"screensaverMinutes": 2, "screenOffMinutes": 10},
            }), encoding="utf-8")
            loaded = Store(path).snapshot()
            self.assertEqual(loaded["display"]["slideSeconds"], 180)
            self.assertEqual(loaded["ecowitt"]["apiKey"], "keep-this-key")
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["display"]["slideSeconds"], 180)

            path.write_text(json.dumps({"display": {"slideSeconds": 50, "screenOffMinutes": 10}}), encoding="utf-8")
            migrated = Store(path).snapshot()
            self.assertEqual(migrated["display"]["slideSeconds"], 180)

            path.write_text(json.dumps({"display": {"slideSeconds": 240, "screenOffDayMinutes": 40, "screenOffNightMinutes": 8}}), encoding="utf-8")
            kept = Store(path).snapshot()
            self.assertEqual(kept["display"]["slideSeconds"], 240)
            self.assertEqual(kept["display"]["screenOffDayMinutes"], 40)
            self.assertEqual(kept["display"]["screenOffNightMinutes"], 8)

    def test_day_night_timeout_boundaries(self):
        display = default_config()["display"]
        cases = [
            (9, 59, 5),
            (10, 0, 30),
            (20, 59, 30),
            (21, 0, 5),
            (0, 0, 5),
        ]
        for hour, minute, expected in cases:
            self.assertEqual(screen_off_minutes_at(display, hour, minute), expected, (hour, minute))
            idle = idle_settings(display, datetime(2026, 12, 27, hour, minute))
            self.assertEqual(idle["screenOffMinutes"], expected, (hour, minute))
        self.assertFalse(is_day_timeout_window(9, 59))
        self.assertTrue(is_day_timeout_window(10, 0))
        self.assertTrue(is_day_timeout_window(20, 59))
        self.assertFalse(is_day_timeout_window(21, 0))
        self.assertFalse(is_day_timeout_window(0, 0))

        never = {"screenOffDayMinutes": 0, "screenOffNightMinutes": 0}
        self.assertEqual(screen_off_minutes_at(never, 15, 0), 0)
        custom = {"screenOffMinutes": 12}
        self.assertEqual(screen_off_minutes_at(custom, 15, 0), 12)
        self.assertEqual(screen_off_minutes_at(custom, 22, 0), 12)

    def test_old_timeout_default_becomes_day_night_schedule(self):
        data, changed = migrate_config(
            {"display": {"screenOffMinutes": 10, "screensaverMinutes": 2}},
            {"display": {"screenOffMinutes": 10, "screensaverMinutes": 2}},
        )
        self.assertTrue(changed)
        self.assertEqual(data["display"]["screenOffDayMinutes"], 30)
        self.assertEqual(data["display"]["screenOffNightMinutes"], 5)
        kept, _ = migrate_config(
            {"display": {"screenOffMinutes": 0}},
            {"display": {"screenOffMinutes": 0}},
        )
        self.assertEqual(kept["display"]["screenOffDayMinutes"], 0)
        self.assertEqual(kept["display"]["screenOffNightMinutes"], 0)

    def test_frontend_timer_and_map_fallback_strings(self):
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.15")
        self.assertIn("SAVER_MS = 180000", js)
        self.assertIn("function armSlide()", js)
        self.assertIn("function stopSlide()", js)
        self.assertIn("function patchSaver()", js)
        self.assertNotIn("}, SAVER_MS);", js)
        self.assertEqual(js.count("setTimeout(() => {\n      advanceSaverPhoto();"), 1)
        self.assertIn("/media/map-tile?z=", js)
        self.assertIn("paintRadarFallback", js)
        self.assertIn("radarMapOffline", js)
        self.assertIn("© OpenStreetMap", js)
        self.assertIn("invert(1) hue-rotate(180deg)", js)
        self.assertIn("screenOffDayMinutes", js)
        self.assertIn("screenOffNightMinutes", js)
        self.assertIn("watchTimeoutPeriod", js)
        self.assertIn("photo.on", css.replace(" ", "") or css)
        self.assertIn(".photo.on", css)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Dalewood", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)


if __name__ == "__main__":
    unittest.main()
