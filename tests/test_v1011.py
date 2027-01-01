"""v1.0.18 checks: unused Gate, Track, Pens and Lane camera buttons are gone."""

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


ROOT = Path(__file__).resolve().parents[1]
UNUSED = ("Gate", "Track", "Pens", "Lane")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class UnusedPresetSourceTests(unittest.TestCase):
    def test_version_and_camera_markup_drop_unused_presets(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.18")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
        cam_js = (ROOT / "camera" / "web" / "app.js").read_text(encoding="utf-8")
        cam_html = (ROOT / "camera" / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("const PRESETS", js)
        self.assertNotIn('class="presets"', js)
        self.assertNotIn('class="pset"', js)
        self.assertNotIn(".presets{", css.replace(" ", ""))
        self.assertNotIn(".pset", css)
        for name in UNUSED:
            self.assertNotIn(f'>{name}<', js)
            self.assertNotIn(f'"{name}"', js)
            self.assertNotIn(name, html)
            self.assertNotIn(f">{name}<", cam_js)
            self.assertNotIn(f">{name}<", cam_html)
        self.assertIn('data-ptz="0,1,0"', js)
        self.assertIn('data-ptz="-1,0,0"', js)
        self.assertIn('data-ptz="1,0,0"', js)
        self.assertIn('data-ptz="0,-1,0"', js)
        self.assertIn("Zoom out", js)
        self.assertIn("Zoom in", js)
        self.assertIn('data-act="daynight"', js)
        self.assertIn('data-quality="hd"', js)
        self.assertIn('data-quality="med"', js)
        self.assertIn('data-quality="light"', js)
        self.assertIn('data-act="fullscreen"', js)
        self.assertIn("PTZ_HOLD_MS = 6000", js)
        self.assertIn('class="home"', js)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("**Gate**, **Track**, **Pens** and **Lane**", readme)
        self.assertIn("Dalewood", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)
        demo = (ROOT / "dashboard" / "demo.py").read_text(encoding="utf-8")
        self.assertIn('"version": "1.0.18"', demo)


class UnusedPresetBrowserTests(unittest.TestCase):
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

    def test_cameras_views_keep_working_controls_without_unused_presets(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1200})
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#cameras", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_selector(".ptzcard [data-ptz='0,1,0']")
                self._assert_unused_gone(page)
                self._assert_working_controls(page, fullscreen=False)

                page.locator("[data-act=grid]").evaluate("el => el.click()")
                page.wait_for_selector("[data-act=grid]")
                self.assertIn("One camera", page.locator("[data-act=grid]").inner_text())
                self._assert_unused_gone(page)
                self._assert_working_controls(page, fullscreen=False)

                page.locator("[data-act=grid]").evaluate("el => el.click()")
                page.locator("[data-act=fullscreen]").evaluate("el => el.click()")
                self.assertTrue(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                self._assert_unused_gone(page)
                self.assertTrue(page.locator(".fs-pad").is_visible())
                self.assertTrue(page.locator(".fs-zoom").is_visible())
                self.assertEqual(page.locator(".fs-pad [data-ptz]").count(), 4)
                self.assertTrue(page.locator(".fs-zoom [aria-label='Zoom in']").is_visible())
                self.assertTrue(page.locator(".fs-zoom [aria-label='Zoom out']").is_visible())
                self.assertTrue(page.locator(".daynight-float [data-mode=day]").is_visible())
                self.assertTrue(page.locator(".daynight-float [data-mode=night]").is_visible())
                self.assertTrue(page.locator(".daynight-float [data-mode=auto]").is_visible())
                self.assertTrue(page.locator(".quality-float [data-quality=hd]").is_visible())
                self.assertTrue(page.locator(".quality-float [data-quality=med]").is_visible())
                self.assertTrue(page.locator(".quality-float [data-quality=light]").is_visible())
                self.assertTrue(page.locator("#fs-exit").is_visible())
            finally:
                browser.close()

    def _assert_unused_gone(self, page):
        labels = page.evaluate(
            """() => Array.from(document.querySelectorAll('button')).map(btn => (btn.textContent || '').trim())"""
        )
        for name in UNUSED:
            self.assertNotIn(name, labels)
        self.assertEqual(page.locator(".pset, .presets").count(), 0)

    def _assert_working_controls(self, page, fullscreen):
        card = page.locator(".ptzcard")
        self.assertTrue(card.is_visible())
        self.assertEqual(card.locator("[data-ptz]").count(), 6)
        self.assertTrue(card.locator("[aria-label='Tilt up']").is_visible())
        self.assertTrue(card.locator("[aria-label='Pan left']").is_visible())
        self.assertTrue(card.locator("[aria-label='Pan right']").is_visible())
        self.assertTrue(card.locator("[aria-label='Tilt down']").is_visible())
        self.assertTrue(card.locator(".zbtn", has_text="Zoom out").is_visible())
        self.assertTrue(card.locator(".zbtn", has_text="Zoom in").is_visible())
        self.assertTrue(card.locator("[data-quality=hd]").is_visible())
        self.assertTrue(card.locator("[data-quality=med]").is_visible())
        self.assertTrue(card.locator("[data-quality=light]").is_visible())
        self.assertTrue(card.locator("[data-mode=day]").is_visible())
        self.assertTrue(card.locator("[data-mode=night]").is_visible())
        self.assertTrue(card.locator("[data-mode=auto]").is_visible())
        self.assertTrue(card.locator("[data-act=fullscreen]").is_visible())
        self.assertTrue(card.locator(".home").is_visible())
        self.assertFalse(fullscreen)


if __name__ == "__main__":
    unittest.main()
