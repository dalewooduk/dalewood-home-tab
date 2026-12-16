"""Click, hover and touch the menu tab in a real browser.

The old screenshot check called element.click(), which fires even when the
tab has no size. These tests move the mouse and a touch point onto the tab.
"""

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


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class SidebarBrowserTests(unittest.TestCase):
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

    def test_menu_tab_with_mouse_hover_and_touch(self):
        from playwright.sync_api import sync_playwright

        url = f"http://127.0.0.1:{self.port}/?demo=1#home"
        viewports = [(1366, 768), (1920, 1080), (1920, 1200)]
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1366, "height": 768})
            page = context.new_page()
            try:
                for width, height in viewports:
                    with self.subTest(width=width, height=height):
                        page.set_viewport_size({"width": width, "height": height})
                        page.goto(url, wait_until="domcontentloaded")
                        page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                        self._open_with_mouse(page)
                        self._open_with_hover(page)
                        self._open_with_touch(page)
            finally:
                browser.close()

    def test_touch_scrolls_settings_and_setup(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1366, "height": 768})
            page = context.new_page()
            try:
                for route, skips in (("settings", 0), ("setup", 3)):
                    page.goto(f"http://127.0.0.1:{self.port}/?demo=1#{route}", wait_until="domcontentloaded")
                    page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                    for _ in range(skips):
                        page.locator("[data-act=setup-skip]").click()
                    info = page.evaluate(
                        """() => {
                            const view = document.querySelector('#view');
                            const stage = document.querySelector('#stage');
                            const cs = getComputedStyle(view);
                            return {
                                overflowY: cs.overflowY,
                                touchAction: cs.touchAction,
                                scroll: view.classList.contains('scroll'),
                                taller: view.scrollHeight > view.clientHeight + 40,
                                zoom: stage.style.zoom,
                                transform: stage.style.transform,
                            };
                        }"""
                    )
                    self.assertTrue(info["scroll"], info)
                    self.assertIn(info["overflowY"], ("auto", "scroll"))
                    self.assertNotEqual(info["touchAction"], "none")
                    self.assertTrue(info["zoom"])
                    self.assertEqual(info["transform"], "none")
                    self.assertTrue(info["taller"], info)
                    before = page.evaluate("() => document.querySelector('#view').scrollTop")
                    box = page.locator("#view").bounding_box()
                    x = box["x"] + min(180, box["width"] * 0.45)
                    y1 = box["y"] + box["height"] * 0.72
                    y2 = box["y"] + box["height"] * 0.22
                    cdp = page.context.new_cdp_session(page)
                    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y1, "id": 0}]})
                    for step in range(1, 8):
                        y = y1 + (y2 - y1) * step / 7
                        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y, "id": 0}]})
                    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
                    page.wait_for_timeout(400)
                    after = page.evaluate("() => document.querySelector('#view').scrollTop")
                    self.assertGreater(after, before + 15, (route, before, after, info))
            finally:
                browser.close()

    def _handle_point(self, page):
        box = page.locator("#handle").bounding_box()
        self.assertIsNotNone(box, "the menu tab has no box")
        self.assertGreaterEqual(box["width"], 20, box)
        self.assertGreaterEqual(box["height"], 80, box)
        pill = page.locator("#handle i").bounding_box()
        self.assertIsNotNone(pill)
        self.assertGreater(pill["height"], 40)
        point = {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}
        hit = page.evaluate(
            """([x, y]) => {
                const el = document.elementFromPoint(x, y);
                return !!(el && el.closest && el.closest("#handle"));
            }""",
            [point["x"], point["y"]],
        )
        self.assertTrue(hit, "a click at the menu tab lands on the page behind it")
        return point

    def _open_with_mouse(self, page):
        self._close_panel(page)
        point = self._handle_point(page)
        page.mouse.click(point["x"], point["y"])
        self.assertTrue(self._panel_open(page))

    def _open_with_hover(self, page):
        self._close_panel(page)
        point = self._handle_point(page)
        page.mouse.move(page.viewport_size["width"] - 8, 12)
        page.mouse.move(point["x"], point["y"])
        page.wait_for_timeout(200)
        self.assertTrue(self._panel_open(page), "resting the mouse on the tab should open the menu")
        page.mouse.move(page.viewport_size["width"] - 8, 12)
        page.wait_for_timeout(700)
        self.assertFalse(self._panel_open(page), "moving the mouse away should close an unpinned menu")

    def _open_with_touch(self, page):
        self._close_panel(page)
        point = self._handle_point(page)
        page.touchscreen.tap(point["x"], point["y"])
        page.wait_for_timeout(150)
        self.assertTrue(self._panel_open(page), "a touch on the tab should open the menu")
        weather = page.locator('#panel [data-go="weather"]').bounding_box()
        self.assertIsNotNone(weather)
        page.touchscreen.tap(weather["x"] + weather["width"] / 2, weather["y"] + weather["height"] / 2)
        page.wait_for_timeout(250)
        self.assertIn("weather", page.evaluate("() => location.hash"))
        self.assertFalse(self._panel_open(page), "tapping Weather should open that page")

    def _close_panel(self, page):
        if not self._panel_open(page):
            return
        scrim = page.locator("#scrim").bounding_box()
        self.assertIsNotNone(scrim)
        page.mouse.click(scrim["x"] + scrim["width"] - 24, scrim["y"] + 30)
        page.wait_for_timeout(100)
        self.assertFalse(self._panel_open(page))

    def _panel_open(self, page) -> bool:
        return page.locator("#panel").evaluate("el => el.classList.contains('open')")
