"""v1.0.17 checks: HD live view without a black loop, 5 mi radar, native tablet keyboard."""

from __future__ import annotations

import json
import os
import shutil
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


def _wait_health(port: int, proc: subprocess.Popen, timeout: float = 15) -> None:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            raise RuntimeError("dashboard exited\n" + out)
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.5).read()
            return
        except Exception as exc:
            last = str(exc)
            time.sleep(0.15)
    raise RuntimeError("dashboard did not start: " + last)


class V1017SourceTests(unittest.TestCase):
    def test_version_hd_player_radar_and_keyboard_source(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.17")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        keyboard = (ROOT / "extension" / "keyboard.js").read_text(encoding="utf-8")
        relay = (ROOT / "camera" / "internal" / "relay" / "relay.go").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        demo = (ROOT / "dashboard" / "demo.py").read_text(encoding="utf-8")

        self.assertIn('"version": "1.0.17"', demo)
        self.assertIn("radarRange: 5", js)
        self.assertIn("The map opens at 5 miles", readme)
        self.assertIn("[5, 10, 25, 50, 100]", js)
        self.assertIn("function trimRadarTiles(tiles)", js)
        self.assertIn("keys.length <= 96", js)

        self.assertIn("function videoHasPicture(", js)
        self.assertIn("video.videoWidth > 0", js)
        self.assertIn("function waitForVideoPicture(", js)
        self.assertIn("function keepStillVisible(", js)
        self.assertIn("function revealLiveVideo(", js)
        self.assertIn("waitForVideoPicture(video, isStopped, playerStartMs(session.profile))", js)
        self.assertNotIn("imgEl.removeAttribute(\"src\")", js)
        self.assertIn("keepStillVisible(video)", js)
        self.assertIn(".stagecam img{z-index:1}", css)
        self.assertIn(".stagecam img,.stagecam video{position:absolute;inset:0", css)

        self.assertIn("function remoteLiveView()", js)
        self.assertIn('(!remoteLiveView() && browserSupportsHevc()) ? "h264,h265" : "h264"', js)
        self.assertIn("#media=video", relay)
        self.assertIn("preset:v ultrafast", relay)
        self.assertIn("-bf 0", relay)
        self.assertIn('return "ffmpeg:" + name + "#video=h264"', relay)

        self.assertIn("function deviceHasNativeKeyboard()", keyboard)
        self.assertIn("native-kb", keyboard)
        self.assertIn("Android|iPhone|iPad|iPod", keyboard)
        self.assertIn("html.native-kb .kb-link", css)
        self.assertIn("The Pi touch display still uses the original 1920×1200 landscape screen and its own on-screen keyboard", readme)
        self.assertIn("Dalewood Home Tab", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)
        install = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("Raspberry Pi 5", install)
        self.assertNotIn("ffmpeg", install)


class Go2rtcHdCodecTests(unittest.TestCase):
    """Prove go2rtc serves H.264 to an H.264-only client even when HD is H.265."""

    @classmethod
    def setUpClass(cls):
        cls.go2rtc = shutil.which("go2rtc") or (
            "/tmp/go2rtc-test/go2rtc" if Path("/tmp/go2rtc-test/go2rtc").is_file() else ""
        )
        if not cls.go2rtc or not shutil.which("ffmpeg"):
            raise unittest.SkipTest("go2rtc or ffmpeg is not available")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.api_port = _free_port()
        cls.rtsp_port = _free_port()
        cfg = Path(cls.tmp.name) / "go2rtc.yaml"
        cfg.write_text(
            "\n".join(
                [
                    "api:",
                    f'  listen: "127.0.0.1:{cls.api_port}"',
                    '  origin: "*"',
                    "rtsp:",
                    f'  listen: "127.0.0.1:{cls.rtsp_port}"',
                    "ffmpeg:",
                    "  bin: /usr/bin/ffmpeg",
                    '  h264: "-codec:v libx264 -g:v 30 -preset:v ultrafast -tune:v zerolatency -profile:v main -level:v 4.1 -pix_fmt:v yuv420p -bf 0"',
                    "streams:",
                    "  cam_src_h265: exec:ffmpeg -hide_banner -loglevel error -re -f lavfi -i testsrc=size=640x360:rate=10 -c:v libx265 -preset ultrafast -x265-params keyint=20:bframes=0 -pix_fmt yuv420p -an -f mpegts -",
                    "  cam_yard_main:",
                    f"    - rtsp://127.0.0.1:{cls.rtsp_port}/cam_src_h265#media=video",
                    "    - ffmpeg:cam_yard_main#video=h264",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        cls.proc = subprocess.Popen(
            [cls.go2rtc, "-config", str(cfg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.time() + 8
        last = ""
        while time.time() < deadline:
            if cls.proc.poll() is not None:
                out = cls.proc.stdout.read() if cls.proc.stdout else ""
                raise RuntimeError("go2rtc exited\n" + out)
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.api_port}/api", timeout=0.5).read()
                return
            except Exception as exc:
                last = str(exc)
                time.sleep(0.1)
        raise RuntimeError("go2rtc did not start: " + last)

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "proc", None):
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
            if cls.proc.stdout:
                cls.proc.stdout.close()
        if getattr(cls, "tmp", None):
            cls.tmp.cleanup()

    def _mp4_codec(self, query: str) -> str:
        url = f"http://127.0.0.1:{self.api_port}/api/stream.mp4?src=cam_yard_main&{query}"
        with urllib.request.urlopen(url, timeout=12) as res:
            self.assertEqual(res.status, 200)
            ctype = res.headers.get("Content-Type") or ""
            # Read a little so the producer actually starts.
            res.read(4096)
        return ctype

    def test_h264_only_client_gets_h264_from_h265_hd(self):
        hevc = self._mp4_codec("video=h264,h265")
        self.assertIn("hvc1", hevc)
        h264 = self._mp4_codec("video=h264")
        self.assertIn("avc1", h264)
        self.assertNotIn("hvc1", h264)


class TabletAndPiBrowserTests(unittest.TestCase):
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
        _wait_health(cls.port, cls.proc)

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

    def test_radar_map_opens_at_five_miles(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1200})
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#home", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.locator('[data-home="radar-card"]').click()
                page.wait_for_selector("#radarmap:not([hidden]) .radar-ranges")
                on = page.locator(".radar-ranges [data-act=radar-range].on").inner_text()
                self.assertEqual(on.strip(), "5 mi")
                page.locator('.radar-ranges [data-range="25"]').click()
                self.assertTrue(page.locator('.radar-ranges [data-range="25"]').evaluate("el => el.classList.contains('on')"))
                page.locator('.radar-ranges [data-range="50"]').click()
                self.assertTrue(page.locator('.radar-ranges [data-range="50"]').evaluate("el => el.classList.contains('on')"))
                page.locator("#radarmap [data-act=radar-close]").click()
            finally:
                browser.close()

    def test_pi_keeps_builtin_keyboard_and_android_uses_native_keyboard(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                pi = browser.new_page(viewport={"width": 1920, "height": 1200})
                pi.goto(f"http://127.0.0.1:{self.port}/?demo=1#birds", wait_until="domcontentloaded")
                pi.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                pi.wait_for_selector("#birdy-q")
                pi.locator("#birdy-q").click()
                pi.wait_for_selector(".dw-keyboard:not([hidden])")
                self.assertTrue(pi.locator(".dw-keyboard").is_visible())
                self.assertFalse(pi.evaluate("() => document.documentElement.classList.contains('native-kb')"))
                pi.locator("#handle").click()
                self.assertTrue(pi.locator("#panel [data-act=keyboard]").is_visible())

                android = browser.new_context(
                    viewport={"width": 1280, "height": 800},
                    user_agent=(
                        "Mozilla/5.0 (Linux; Android 13; Pixel Tablet) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    ),
                    has_touch=True,
                )
                tablet = android.new_page()
                tablet.goto(f"http://127.0.0.1:{self.port}/?demo=1#birds", wait_until="domcontentloaded")
                tablet.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                tablet.wait_for_selector("#birdy-q")
                tablet.locator("#birdy-q").click()
                tablet.wait_for_timeout(300)
                self.assertTrue(tablet.evaluate("() => document.documentElement.classList.contains('native-kb')"))
                self.assertEqual(tablet.locator(".dw-keyboard").count(), 0)
                tablet.locator("#handle").click()
                hidden = tablet.locator("#panel [data-act=keyboard]").evaluate(
                    "el => getComputedStyle(el).display === 'none' || el.hidden"
                )
                self.assertTrue(hidden)
                android.close()
            finally:
                browser.close()

    def test_camera_still_stays_visible_until_live_frames(self):
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        # The player must not hide the still just because MSE opened or the
        # video element fired playing. A decoded frame is required.
        self.assertIn("if (videoHasPicture(video)) finish();", js)
        self.assertIn("} else if (videoHasPicture(video)) {", js)
        self.assertIn("revealLiveVideo(video);", js)
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        self.assertIn(".stagecam img,.stagecam video{position:absolute;inset:0", css)


if __name__ == "__main__":
    unittest.main()
