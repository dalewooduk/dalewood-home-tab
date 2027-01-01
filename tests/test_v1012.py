"""v1.0.18 checks: Weather page layout, plus 5 mi and 10 mi Flight Radar ranges."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from dashboard import maptiles, radar


ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class WeatherLayoutSourceTests(unittest.TestCase):
    def test_version_and_weather_layout_markup(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.18")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        demo = (ROOT / "dashboard" / "demo.py").read_text(encoding="utf-8")
        self.assertIn('"version": "1.0.18"', demo)
        self.assertIn('grid-template-areas:"outside mid five" "hours hours five"', css)
        self.assertIn('class="wxmid"', js)
        self.assertIn('class="daylist"', js)
        self.assertIn('data-metric="wind"', js)
        self.assertIn('statTile("Temperature"', js)
        self.assertIn('statTile("Rain today"', js)
        self.assertIn('"temp"', js)
        self.assertIn('"rain"', js)
        self.assertIn("5-day forecast", js)
        self.assertIn("Next hours", js)
        self.assertIn("Outside now", js)
        self.assertIn("Indoor humidity", js)
        self.assertIn("[5, 10, 25, 50, 100]", js)
        self.assertIn("function drawRangeRings(", js)
        self.assertIn("radarRingLabel", js)
        self.assertIn("MAP_MAX_ZOOM = 12", js)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Dalewood", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)
        self.assertIn("5, 10, 25, 50 and 100 miles", readme)


class RadarRangePresetTests(unittest.TestCase):
    def test_five_and_ten_mile_presets_zoom_and_fetch_radius(self):
        self.assertEqual(maptiles.RANGE_PRESETS, (5, 10, 25, 50, 100))
        self.assertEqual(maptiles.clamp_range(5), 5)
        self.assertEqual(maptiles.clamp_range(10), 10)
        self.assertEqual(maptiles.clamp_range(6), 5)
        self.assertEqual(maptiles.clamp_range(12), 10)
        self.assertEqual(maptiles.zoom_for_range(54.294, 5, 1600, 860), 12)
        self.assertEqual(maptiles.zoom_for_range(54.294, 10, 1600, 860), 11)
        self.assertGreaterEqual(maptiles.zoom_for_range(54.294, 5, 1600, 860), maptiles.zoom_for_range(54.294, 10, 1600, 860))
        close = maptiles.layout(54.294, -0.840, 5, 1600, 860)
        mid = maptiles.layout(54.294, -0.840, 10, 1600, 860)
        self.assertEqual(close["zoom"], 12)
        self.assertEqual(mid["zoom"], 11)
        self.assertEqual(close["rangeMi"], 5)
        self.assertEqual(mid["rangeMi"], 10)
        self.assertGreater(close["ringPx"], 300)
        self.assertGreater(mid["ringPx"], 300)
        self.assertLess(close["ringPx"], 400)
        self.assertLess(mid["ringPx"], 400)
        self.assertTrue(all(tile["z"] == 12 for tile in close["tiles"]))
        self.assertTrue(all(tile["z"] == 11 for tile in mid["tiles"]))
        self.assertTrue(maptiles.valid_tile(12, close["tiles"][0]["x"], close["tiles"][0]["y"]))
        self.assertEqual(radar.miles_to_nm(5), 4)
        self.assertEqual(radar.miles_to_nm(10), 9)


class WeatherLayoutBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port = _free_port()
        env = os.environ.copy()
        env["DALEWOOD_CONFIG"] = str(Path(cls.tmp.name) / "config.json")
        env["DALEWOOD_PORT"] = str(cls.port)
        env["DALEWOOD_NO_DISCOVER"] = "1"
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "dashboard"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.time() + 15
        last = ""
        while time.time() < deadline:
            if cls.proc.poll() is not None:
                last = cls.proc.stdout.read() if cls.proc.stdout else ""
                raise RuntimeError("dashboard exited\n" + last)
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/api/health", timeout=0.5).read()
                return
            except Exception as exc:
                last = str(exc)
                time.sleep(0.15)
        raise RuntimeError("dashboard did not start: " + last)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        if cls.proc.stdout:
            cls.proc.stdout.close()
        cls.tmp.cleanup()

    def test_weather_page_fills_the_pi_screen(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1200})
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#weather", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_selector(".wxpage .fiveday")
                layout = page.evaluate(
                    """() => {
                      const box = (sel) => {
                        const el = document.querySelector(sel);
                        const r = el.getBoundingClientRect();
                        return { x: r.x, y: r.y, w: r.width, h: r.height, b: r.bottom, r: r.right };
                      };
                      const tiles = [...document.querySelectorAll(".stattiles .stat")].map((el) => {
                        const r = el.getBoundingClientRect();
                        return { h: r.height, w: r.width };
                      });
                      return {
                        page: box(".wxpage"),
                        outside: box(".outsidecard"),
                        wind: box(".windcard"),
                        tiles: box(".stattiles"),
                        hours: box(".hours"),
                        five: box(".fiveday"),
                        days: document.querySelectorAll(".fiveday .dayline").length,
                        tileBoxes: tiles,
                        fiveText: document.querySelector(".fiveday").innerText,
                      };
                    }"""
                )
                page_box = layout["page"]
                five = layout["five"]
                hours = layout["hours"]
                wind = layout["wind"]
                outside = layout["outside"]
                self.assertGreaterEqual(five["h"], page_box["h"] - 4)
                self.assertAlmostEqual(five["y"], page_box["y"], delta=3)
                self.assertAlmostEqual(five["b"], page_box["b"], delta=3)
                self.assertGreater(five["x"], hours["r"] - 2)
                self.assertAlmostEqual(hours["x"], outside["x"], delta=3)
                self.assertGreater(hours["w"], outside["w"] + wind["w"] - 40)
                self.assertLess(wind["h"], 260)
                self.assertLess(wind["h"], outside["h"] * 0.45)
                spark = page.locator(".spark svg").bounding_box()
                self.assertIsNotNone(spark)
                self.assertGreater(spark["height"], 180)
                self.assertEqual(layout["days"], 5)
                self.assertEqual(len(layout["tileBoxes"]), 8)
                for tile in layout["tileBoxes"]:
                    self.assertLess(tile["h"], 150)
                    self.assertGreater(tile["h"], 70)
                self.assertIn("Met Office", layout["fiveText"])
                self.assertIn("km/h", layout["fiveText"])

                page.locator('.windcard[data-metric="wind"]').click()
                page.wait_for_selector("#wxmodal:not([hidden])")
                self.assertIn("Wind", page.locator("#wxmodal h2").inner_text())
                page.locator('[data-act="wx-close"]').click()
                page.wait_for_function("() => document.getElementById('wxmodal').hidden")

                page.locator('.stat[data-metric="temp"]').click()
                page.wait_for_selector("#wxmodal:not([hidden])")
                self.assertIn("Temperature", page.locator("#wxmodal h2").inner_text())
                page.locator('[data-act="wx-close"]').click()
                page.wait_for_function("() => document.getElementById('wxmodal').hidden")

                page.locator('.stat[data-metric="rain"]').click()
                page.wait_for_selector("#wxmodal:not([hidden])")
                self.assertIn("Rain", page.locator("#wxmodal h2").inner_text())
                page.locator('[data-act="wx-range"][data-range="7d"]').click()
                page.wait_for_selector("#wxgraph")
                self.assertTrue(page.locator("#wxgraph").is_visible())
            finally:
                browser.close()

    def test_radar_map_has_five_and_ten_mile_buttons(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1200})
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#home", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_selector('[data-home="radar-card"]')
                page.locator('[data-home="radar-card"]').click()
                page.wait_for_selector("#radarmap:not([hidden]) .radar-ranges")
                labels = page.locator(".radar-ranges [data-act=radar-range]").evaluate_all(
                    "els => els.map(el => el.textContent.trim())"
                )
                self.assertEqual(labels, ["5 mi", "10 mi", "25 mi", "50 mi", "100 mi"])
                self.assertTrue(page.locator('.radar-ranges [data-range="5"]').evaluate("el => el.classList.contains('on')"))
                page.locator('.radar-ranges [data-range="5"]').click()
                page.wait_for_function("() => document.querySelector('.radar-ranges [data-range=\"5\"]').classList.contains('on')")
                self.assertTrue(page.locator('.radar-ranges [data-range="5"]').evaluate("el => el.classList.contains('on')"))
                zoom = page.evaluate(
                    """() => {
                      const canvas = document.getElementById('radar-canvas');
                      return { w: canvas.width, h: canvas.height, rangeOn: document.querySelector('.radar-ranges [data-range="5"]').classList.contains('on') };
                    }"""
                )
                self.assertEqual(zoom["w"], 1600)
                self.assertEqual(zoom["h"], 860)
                page.locator('.radar-ranges [data-range="10"]').click()
                self.assertTrue(page.locator('.radar-ranges [data-range="10"]').evaluate("el => el.classList.contains('on')"))
                page.locator('.radar-ranges [aria-label="Zoom in"]').evaluate("el => el.click()")
                page.locator('.radar-ranges [aria-label="Zoom out"]').evaluate("el => el.click()")
                self.assertTrue(page.locator("#radar-canvas").is_visible())
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
