"""v1.0.10 checks: camera hold-to-move lasts up to 6 seconds, and live rain rate is read."""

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


class HoldToMoveSourceTests(unittest.TestCase):
    def test_version_and_six_second_hold_limit(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.19")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        cam_js = (ROOT / "camera" / "web" / "app.js").read_text(encoding="utf-8")
        go = (ROOT / "camera" / "internal" / "server" / "server.go").read_text(encoding="utf-8")
        self.assertIn("PTZ_HOLD_MS = 6000", js)
        self.assertIn("PTZ_KEEPALIVE_MS = 400", js)
        self.assertIn("function beginPtzHold(", js)
        self.assertIn("function endPtzHold(", js)
        self.assertIn("setTimeout(() => {\n      if (ptzHold !== hold) return;\n      endPtzHold();", js)
        self.assertIn("pointercancel", js)
        self.assertIn("touch-action:manipulation", css.replace(" ", ""))
        self.assertIn(".pad button.held", css)
        self.assertIn(".zbtn.held", css)
        self.assertIn("PTZ_HOLD_MS = 6000", cam_js)
        self.assertIn("ptzHoldLimit = 6 * time.Second", go)
        self.assertNotIn("time.Since(m.at) > 2*time.Second", go)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("up to 6 seconds", readme)
        self.assertIn("Dalewood", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)


class HoldToMoveBrowserTests(unittest.TestCase):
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

    def test_hold_keeps_moving_past_three_seconds_and_stops_on_release(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1200})
            try:
                self._open_cameras(page)
                pad = page.locator(".ptzcard [data-ptz='0,1,0']")
                self._hold(page, pad)
                page.wait_for_timeout(3200)
                moves = page.evaluate("() => window.__ptz")
                self.assertGreaterEqual(len(moves), 2)
                self.assertTrue(all(item != {"pan": 0, "tilt": 0, "zoom": 0} for item in moves))
                self.assertGreater(moves[0]["tilt"], 0)
                page.mouse.up()
                page.wait_for_function("() => window.__ptz.some(item => item.pan === 0 && item.tilt === 0 && item.zoom === 0)")
                self.assertEqual(page.evaluate("() => window.__ptz.at(-1)"), {"pan": 0, "tilt": 0, "zoom": 0})
            finally:
                browser.close()

    def test_fullscreen_hold_auto_stops_at_six_seconds(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1200})
            try:
                self._open_cameras(page)
                page.locator("[data-act=fullscreen]").evaluate("el => el.click()")
                self.assertTrue(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                pad = page.locator(".fs-pad [data-ptz='1,0,0']")
                self._hold(page, pad)
                page.wait_for_function(
                    "() => window.__ptz.some(item => item.pan === 0 && item.tilt === 0 && item.zoom === 0)",
                    timeout=7500,
                )
                moves = page.evaluate("() => window.__ptz")
                self.assertGreater(moves[0]["pan"], 0)
                self.assertEqual(moves[-1], {"pan": 0, "tilt": 0, "zoom": 0})
                held_moves = [item for item in moves if item != {"pan": 0, "tilt": 0, "zoom": 0}]
                self.assertGreaterEqual(len(held_moves), 8)
                page.mouse.up()
            finally:
                browser.close()

    def _open_cameras(self, page):
        page.goto(f"http://127.0.0.1:{self.port}/?demo=1#cameras", wait_until="domcontentloaded")
        page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
        page.wait_for_selector(".ptzcard [data-ptz='0,1,0']")
        page.evaluate(
            """() => {
                window.Dalewood.demo = false;
                window.Dalewood.cameras = [{ id: "yard", name: "Yard" }];
                window.Dalewood.camIndex = 0;
                window.__ptz = [];
                const orig = window.fetch.bind(window);
                window.fetch = (input, opts) => {
                    if (String(input).includes("/ptz")) {
                        window.__ptz.push(JSON.parse((opts && opts.body) || "{}"));
                        return Promise.resolve(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }));
                    }
                    return orig(input, opts);
                };
            }"""
        )

    def _hold(self, page, locator):
        box = locator.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        page.wait_for_function("() => window.__ptz.length >= 1")


if __name__ == "__main__":
    unittest.main()
