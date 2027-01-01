"""v1.0.19 checks: landscape tablet scaling, live camera proxy, full-screen overlay."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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


def _ws_accept(key: str) -> str:
    raw = hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
    return base64.b64encode(raw).decode()


class FakeCameraHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    cameras: list[dict] = []
    hits: list[tuple[str, str]] = []

    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        self.hits.append(("GET", path))
        if path == "/api/status":
            self._json(200, {"ok": True})
            return
        if path == "/api/cameras":
            safe = []
            for item in self.cameras:
                row = dict(item)
                row.pop("password", None)
                safe.append(row)
            self._json(200, safe)
            return
        if path == "/rtc/api/stream.mp4":
            body = b"\x00\x00\x00\x18ftypmp42" + b"dalewood-live" * 40
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            # Two writes so a buffering proxy would still work, but a short
            # read timeout on the dashboard would fail a slow client.
            self.wfile.write(body[:20])
            self.wfile.flush()
            time.sleep(0.2)
            self.wfile.write(body[20:])
            return
        if self.headers.get("Upgrade", "").lower() == "websocket" and path == "/rtc/api/ws":
            key = self.headers.get("Sec-WebSocket-Key") or ""
            accept = _ws_accept(key)
            payload = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n"
                "\r\n"
            )
            self.connection.sendall(payload.encode())
            # Stay open longer than the old 20s handler timeout would allow a
            # silent client to live, but keep the unit test short by sending
            # frames for a few seconds.
            end = time.time() + 3
            try:
                while time.time() < end:
                    self.connection.sendall(b"\x81\x04live")
                    time.sleep(0.4)
            except OSError:
                return
            return
        self._json(404, {"error": "missing"})

    def do_POST(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b"{}"
        self.hits.append(("POST", path))
        if path == "/api/cameras":
            item = json.loads(body.decode() or "{}")
            item["id"] = item.get("id") or "yard"
            self.cameras.append(item)
            self._json(200, item)
            return
        if path.endswith("/stream"):
            self._json(200, {"name": "cam_yard_sub", "profile": "sub"})
            return
        self._json(404, {"error": "missing"})

    def do_PUT(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b"{}"
        self.hits.append(("PUT", path))
        item = json.loads(body.decode() or "{}")
        self._json(200, item)

    def _json(self, status: int, payload) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class SourceTests(unittest.TestCase):
    def test_version_proxy_and_tablet_scaling_source(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.19")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        server = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("function usePiStage()", js)
        self.assertIn("size.height >= 480", js)
        self.assertIn("visualViewport", js)
        self.assertIn("playHttpStream", js)
        self.assertIn("/cam/rtc/api/ws", js)
        self.assertIn("stream.mp4", js)
        self.assertIn("stream.mjpeg", js)
        self.assertIn("html.compact body.cam-expanded .stagecam", css)
        self.assertIn("_proxy_camera_stream", server)
        self.assertIn("_clear_socket_timeout", server)
        self.assertIn("landscape tablet", readme)
        self.assertIn("Dalewood", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)
        install = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("Raspberry Pi 5", install)


class LiveProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FakeCameraHandler.cameras = []
        FakeCameraHandler.hits = []
        cls.cam_port = _free_port()
        cls.cam = ThreadingHTTPServer(("127.0.0.1", cls.cam_port), FakeCameraHandler)
        cls.cam_thread = threading.Thread(target=cls.cam.serve_forever, daemon=True)
        cls.cam_thread.start()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port = _free_port()
        env = os.environ.copy()
        env["DALEWOOD_CONFIG"] = str(Path(cls.tmp.name) / "config.json")
        env["DALEWOOD_PORT"] = str(cls.port)
        env["DALEWOOD_HOST"] = "0.0.0.0"
        env["DALEWOOD_DOCKER"] = "1"
        env["DALEWOOD_NO_DISCOVER"] = "1"
        env["DALEWOOD_CAMERAS"] = f"http://127.0.0.1:{cls.cam_port}"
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
        cls.cam.shutdown()
        cls.tmp.cleanup()

    def test_stream_mp4_is_proxied_without_buffering_the_end(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/cam/rtc/api/stream.mp4?src=cam_yard_sub", timeout=8) as res:
            self.assertEqual(res.status, 200)
            self.assertIn("video/mp4", res.headers.get_content_type())
            body = res.read()
        self.assertIn(b"dalewood-live", body)
        self.assertGreater(len(body), 100)

    def test_websocket_live_proxy_stays_open(self):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            "GET /cam/rtc/api/ws?src=cam_yard_sub HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        sock.sendall(req.encode())
        sock.settimeout(5)
        data = b""
        deadline = time.time() + 4
        while time.time() < deadline and b"live" not in data:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
        sock.close()
        self.assertIn(b"101", data)
        self.assertIn(b"live", data)

    def test_saving_cameras_registers_them_with_the_camera_program(self):
        payload = json.dumps(
            {
                "cameras": [
                    {
                        "name": "Yard",
                        "host": "192.168.1.64",
                        "username": "admin",
                        "password": "not-a-real-password",
                    }
                ]
            }
        ).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/config",
            data=payload,
            method="PUT",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=8) as res:
            saved = json.loads(res.read().decode())
        self.assertEqual(saved["cameras"][0]["name"], "Yard")
        deadline = time.time() + 5
        while time.time() < deadline:
            if any(hit[0] == "POST" and hit[1] == "/api/cameras" for hit in FakeCameraHandler.hits):
                break
            time.sleep(0.1)
        self.assertTrue(any(hit[0] == "POST" and hit[1] == "/api/cameras" for hit in FakeCameraHandler.hits), FakeCameraHandler.hits)
        listed = []
        hosts = []
        deadline = time.time() + 5
        while time.time() < deadline:
            listed = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/cam/api/cameras", timeout=5).read().decode())
            hosts = [item.get("host") for item in listed]
            if "192.168.1.64" in hosts:
                break
            time.sleep(0.1)
        self.assertIn("192.168.1.64", hosts)
        self.assertNotIn("not-a-real-password", json.dumps(listed))


class TabletLayoutTests(unittest.TestCase):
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

    def test_pi_stays_1920_and_landscape_tablets_scale_the_same_canvas(self):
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
                        height: document.getElementById('stage').style.height,
                        zoom: document.getElementById('stage').style.zoom,
                    })"""
                )
                self.assertFalse(pi["compact"], pi)
                self.assertEqual(pi["width"], "1920px")
                self.assertEqual(pi["height"], "1200px")
                self.assertEqual(pi["zoom"], "1")

                for width, height in ((1280, 800), (1024, 600), (960, 600), (960, 540), (800, 480)):
                    page.set_viewport_size({"width": width, "height": height})
                    page.goto(f"http://127.0.0.1:{self.port}/?demo=1#home", wait_until="domcontentloaded")
                    page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                    page.wait_for_function(
                        """() => {
                            const stage = document.getElementById('stage');
                            if (!stage) return false;
                            const scale = Math.min(window.innerWidth / 1920, window.innerHeight / 1200);
                            return stage.style.width === '1920px' && Math.abs(parseFloat(stage.style.zoom) - scale) < 0.02;
                        }"""
                    )
                    info = page.evaluate(
                        """() => {
                            const stage = document.getElementById('stage');
                            const radar = document.querySelector('.radar');
                            const feeds = [...document.querySelectorAll('.home-still .feed')];
                            const box = (el) => { const b = el.getBoundingClientRect(); return {t:b.top,b:b.bottom,h:b.height}; };
                            return {
                                compact: document.documentElement.classList.contains('compact'),
                                feeds: feeds.length,
                                radarVisible: !!(radar && radar.getBoundingClientRect().height > 20 && radar.getBoundingClientRect().bottom <= window.innerHeight + 2),
                                feedsVisible: feeds.every((el) => { const b = el.getBoundingClientRect(); return b.height > 20 && b.bottom <= window.innerHeight + 4 && b.top >= -2; }),
                                overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
                                stage: box(stage),
                            };
                        }"""
                    )
                    self.assertFalse(info["compact"], (width, height, info))
                    self.assertEqual(info["feeds"], 3, (width, height, info))
                    self.assertTrue(info["radarVisible"], (width, height, info))
                    self.assertTrue(info["feedsVisible"], (width, height, info))
                    self.assertFalse(info["overflowX"], (width, height, info))

                    page.goto(f"http://127.0.0.1:{self.port}/?demo=1#cameras", wait_until="domcontentloaded")
                    page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                    page.evaluate("() => { document.body.classList.add('cam-expanded'); const exit = document.getElementById('fs-exit'); if (exit) exit.classList.add('on'); }")
                    overlay = page.evaluate(
                        """() => {
                            const pic = document.querySelector('.cam-picture').getBoundingClientRect();
                            const exit = document.getElementById('fs-exit').getBoundingClientRect();
                            const pad = document.querySelector('.fs-controls').getBoundingClientRect();
                            const cap = document.querySelector('.cap').getBoundingClientRect();
                            const overlap = !(exit.right < pad.left || exit.left > pad.right || exit.bottom < pad.top || exit.top > pad.bottom);
                            return {
                                picH: pic.height,
                                viewH: window.innerHeight,
                                overlap,
                                capTop: cap.top,
                                padTop: pad.top,
                            };
                        }"""
                    )
                    self.assertGreater(overlay["picH"], overlay["viewH"] * 0.9, (width, height, overlay))
                    self.assertFalse(overlay["overlap"], (width, height, overlay))
                    self.assertGreater(overlay["padTop"], overlay["viewH"] * 0.45, (width, height, overlay))
                    self.assertGreater(overlay["capTop"], overlay["viewH"] * 0.7, (width, height, overlay))

                page.set_viewport_size({"width": 1024, "height": 600})
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#home", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                for width, height in ((390, 844), (844, 390)):
                    page.set_viewport_size({"width": width, "height": height})
                    page.goto(f"http://127.0.0.1:{self.port}/?demo=1#home", wait_until="domcontentloaded")
                    page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                    page.wait_for_function("() => document.documentElement.classList.contains('compact')")
                    self.assertTrue(page.evaluate("() => document.documentElement.classList.contains('compact')"), (width, height))
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
