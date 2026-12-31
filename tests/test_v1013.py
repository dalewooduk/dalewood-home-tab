"""v1.0.13 checks: Docker host binding, camera proxy URLs, tablet layout, PWA."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from dashboard import hostops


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


class DockerSourceTests(unittest.TestCase):
    def test_version_docker_files_and_pwa_markup(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.16")
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        entry = (ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
        html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
        manifest = json.loads((ROOT / "dashboard" / "static" / "manifest.json").read_text(encoding="utf-8"))
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("TARGETARCH", dockerfile)
        self.assertIn("uname -m", dockerfile)
        self.assertIn("go2rtc_linux_arm64", dockerfile)
        self.assertIn("go2rtc_linux_amd64", dockerfile)
        self.assertIn("DALEWOOD_HOST=0.0.0.0", dockerfile)
        self.assertIn("/config", dockerfile)
        self.assertIn("8090:8090", compose)
        self.assertIn("restart: unless-stopped", compose)
        self.assertIn("TZ: Europe/London", compose)
        self.assertIn("./config:/config", compose)
        self.assertNotIn("8787:8787", compose)
        self.assertNotIn("1984:1984", compose)
        self.assertNotIn("8554:8554", compose)
        self.assertIn("dalewood-cameras", entry)
        self.assertIn("$CONFIG_DIR/cameras.json", entry)
        self.assertIn("/config", entry)
        self.assertIn("manifest.json", html)
        self.assertIn("apple-mobile-web-app-capable", html)
        self.assertIn("mobile-web-app-capable", html)
        self.assertIn('theme-color" content="#0b1020"', html)
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["theme_color"], "#0b1020")
        self.assertEqual(manifest["name"], "Dalewood Home Tab")
        self.assertIn("html.compact", css)
        self.assertIn("function usePiStage()", js)
        self.assertIn("/cam/rtc/api/ws", js)
        self.assertIn("playMSE", js)
        self.assertIn('"/cam/api/cameras/"', js)
        self.assertIn("Running on a NAS with Docker (UGREEN / ARM64)", readme)
        self.assertIn("Tailscale", readme)
        self.assertIn("Dalewood", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)
        self.assertTrue((ROOT / "dashboard" / "static" / "icons" / "icon-192.png").is_file())
        self.assertTrue((ROOT / "dashboard" / "static" / "icons" / "icon-512.png").is_file())
        install = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("Raspberry Pi 5", install)
        self.assertIn("curl -fsSL https://raw.githubusercontent.com/dalewooduk/dalewood-home-tab/main/install.sh | bash", readme)

    def test_listen_host_defaults_and_docker_override(self):
        old_host = os.environ.get("DALEWOOD_HOST")
        old_plain = os.environ.get("HOST")
        old_docker = os.environ.get("DALEWOOD_DOCKER")
        try:
            os.environ.pop("DALEWOOD_HOST", None)
            os.environ.pop("HOST", None)
            os.environ["DALEWOOD_DOCKER"] = "0"
            self.assertEqual(hostops.listen_host(), "127.0.0.1")
            self.assertFalse(hostops.docker_mode())
            os.environ["DALEWOOD_DOCKER"] = "1"
            self.assertTrue(hostops.docker_mode())
            self.assertEqual(hostops.listen_host(), "0.0.0.0")
            os.environ["DALEWOOD_HOST"] = "0.0.0.0"
            self.assertEqual(hostops.listen_host(), "0.0.0.0")
            os.environ["DALEWOOD_HOST"] = "127.0.0.1"
            self.assertEqual(hostops.listen_host(), "127.0.0.1")
        finally:
            if old_host is None:
                os.environ.pop("DALEWOOD_HOST", None)
            else:
                os.environ["DALEWOOD_HOST"] = old_host
            if old_plain is None:
                os.environ.pop("HOST", None)
            else:
                os.environ["HOST"] = old_plain
            if old_docker is None:
                os.environ.pop("DALEWOOD_DOCKER", None)
            else:
                os.environ["DALEWOOD_DOCKER"] = old_docker


class DockerRuntimeTests(unittest.TestCase):
    def test_binds_all_interfaces_and_hides_pi_only_controls(self):
        tmp = tempfile.TemporaryDirectory()
        port = _free_port()
        env = os.environ.copy()
        env["DALEWOOD_CONFIG"] = str(Path(tmp.name) / "config.json")
        env["DALEWOOD_PORT"] = str(port)
        env["DALEWOOD_HOST"] = "0.0.0.0"
        env["DALEWOOD_DOCKER"] = "1"
        env["DALEWOOD_NO_DISCOVER"] = "1"
        proc = subprocess.Popen(
            [sys.executable, "-m", "dashboard"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            _wait_health(port, proc)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/system", timeout=5) as res:
                info = json.loads(res.read().decode())
            self.assertTrue(info["docker"])
            self.assertFalse(info["piHardware"])
            self.assertFalse(info["brightnessSupported"])
            self.assertFalse(info["updateSupported"])
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/system/brightness",
                data=b'{"value":40}',
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as res:
                body = json.loads(res.read().decode())
            self.assertTrue(body["ok"])
            self.assertFalse(body.get("supported", True))
            update = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/system/update",
                data=b"{}",
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(update, timeout=5)
            self.assertEqual(caught.exception.code, 400)
            err = json.loads(caught.exception.read().decode())
            self.assertIn("Docker", err["error"])
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/manifest.json", timeout=5) as res:
                manifest = json.loads(res.read().decode())
            self.assertEqual(manifest["display"], "standalone")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/icons/icon-192.png", timeout=5) as res:
                self.assertEqual(res.headers.get_content_type(), "image/png")
                self.assertGreater(len(res.read()), 100)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            if proc.stdout:
                proc.stdout.close()
            tmp.cleanup()

    def test_camera_proxy_paths_stay_on_the_dashboard_origin(self):
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn(":8787", js)
        self.assertNotIn(":1984", js)
        self.assertIn('"/cam/api/cameras/"', js)
        self.assertIn("/cam/rtc/api/webrtc", js)
        self.assertIn("/api/cameras/preview/", js)
        server = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertIn('path.startswith("/cam/")', server)
        self.assertIn("hostops.listen_host()", server)


class CompactLayoutBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port = _free_port()
        env = os.environ.copy()
        env["DALEWOOD_CONFIG"] = str(Path(cls.tmp.name) / "config.json")
        env["DALEWOOD_PORT"] = str(cls.port)
        env["DALEWOOD_NO_DISCOVER"] = "1"
        env["DALEWOOD_DOCKER"] = "0"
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

    def test_pi_screen_keeps_the_1920_canvas_and_phones_reflow(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1200})
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#home", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                pi = page.evaluate(
                    """() => ({
                        compact: document.documentElement.classList.contains('compact'),
                        width: document.getElementById('stage').style.width,
                        zoom: document.getElementById('stage').style.zoom,
                    })"""
                )
                self.assertFalse(pi["compact"], pi)
                self.assertEqual(pi["width"], "1920px")
                self.assertTrue(pi["zoom"])

                for width, height, route in (
                    (1280, 800, "home"),
                    (1024, 600, "weather"),
                    (390, 844, "cameras"),
                    (844, 390, "birds"),
                    (800, 1280, "settings"),
                ):
                    page.set_viewport_size({"width": width, "height": height})
                    page.goto(f"http://127.0.0.1:{self.port}/?demo=1#{route}", wait_until="domcontentloaded")
                    page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                    page.wait_for_function(
                        """() => {
                            const stage = document.getElementById('stage');
                            if (!stage) return false;
                            const compact = document.documentElement.classList.contains('compact');
                            if (compact) return Math.abs(stage.getBoundingClientRect().width - window.innerWidth) <= 2;
                            const scale = Math.min(window.innerWidth / 1920, window.innerHeight / 1200);
                            return stage.style.width === '1920px' && Math.abs(parseFloat(stage.style.zoom) - scale) < 0.02;
                        }"""
                    )
                    info = page.evaluate(
                        """() => {
                            const stage = document.getElementById('stage');
                            const view = document.getElementById('view');
                            return {
                                compact: document.documentElement.classList.contains('compact'),
                                overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
                                stageW: stage.getBoundingClientRect().width,
                                viewW: view.getBoundingClientRect().width,
                                zoom: stage.style.zoom,
                            };
                        }"""
                    )
                    landscape_tablet = width > height and width >= 800 and height >= 480
                    if landscape_tablet:
                        self.assertFalse(info["compact"], (width, height, route, info))
                        self.assertEqual(page.evaluate("() => document.getElementById('stage').style.width"), "1920px")
                    else:
                        self.assertTrue(info["compact"], (width, height, route, info))
                    self.assertFalse(info["overflowX"], (width, height, route, info))
                    self.assertLessEqual(info["stageW"], width + 2)
                    if route == "weather":
                        self.assertEqual(page.locator(".fiveday .dayline").count(), 5)
                        self.assertTrue(page.locator(".fiveday").is_visible())
                    if route == "cameras":
                        self.assertTrue(page.locator(".ptzcard").is_visible())
                        box = page.locator(".pad button").first.bounding_box()
                        self.assertIsNotNone(box)
                        self.assertGreaterEqual(box["width"], 44)
                        self.assertGreaterEqual(box["height"], 44)
                    if route == "home":
                        page.locator("#handle").click()
                        self.assertTrue(page.locator("#panel.open").is_visible())
                        self.assertEqual(page.locator(".home-still .feed").count(), 3)
                        self.assertTrue(page.locator(".radar").is_visible())
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
