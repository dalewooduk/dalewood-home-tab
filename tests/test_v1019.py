"""v1.0.19 checks: live MSE jitter buffer, proxy streaming, and lighter Med."""

from __future__ import annotations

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


class V1019SourceTests(unittest.TestCase):
    def test_version_live_buffer_proxy_and_med_source(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.19")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        cam_js = (ROOT / "camera" / "web" / "app.js").read_text(encoding="utf-8")
        server = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        relay = (ROOT / "camera" / "internal" / "relay" / "relay.go").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        demo = (ROOT / "dashboard" / "demo.py").read_text(encoding="utf-8")

        self.assertIn('"version": "1.0.19"', demo)
        self.assertIn("LIVE_BUFFER_MIN_S = 0.8", js)
        self.assertIn("LIVE_BUFFER_TARGET_S = 1.0", js)
        self.assertIn("LIVE_CATCHUP_S = 1.6", js)
        self.assertIn("LIVE_SEEK_S = 4.5", js)
        self.assertIn("LIVE_CATCHUP_RATE = 1.08", js)
        self.assertIn("function mseCatchUpLive(", js)
        self.assertIn("function mseTrimLiveBuffer(", js)
        self.assertIn("function mseReadyToPlay(", js)
        self.assertIn("video.playbackRate = LIVE_CATCHUP_RATE", js)
        self.assertIn("end - LIVE_BUFFER_TARGET_S", js)
        self.assertIn("sb.remove(0, cutoff)", js)
        self.assertIn("video.autoplay = false", js)
        self.assertIn("mseReadyToPlay(video, sb)", js)
        self.assertNotIn("sb.buffered.end(0) - 1", js)
        self.assertIn("window.DalewoodLive", js)

        self.assertIn("function catchUp(video, sb)", cam_js)
        self.assertIn("bufferedAhead(video, sb) >= 0.8", cam_js)
        self.assertIn("sb.remove(0, cutoff)", cam_js)

        self.assertIn("pending = {client: bytearray(), upstream: bytearray()}", server)
        self.assertIn("except BlockingIOError:", server)
        self.assertIn("select.select(sockets, waiting_write, [], 120)", server)
        self.assertIn('res.read1(65536)', server)
        self.assertNotIn("other.sendall(data)", server)

        self.assertIn("scale=960:-2", relay)
        self.assertIn("-r 12", relay)
        self.assertIn("-g:v 24", relay)
        self.assertIn("950k", relay)
        self.assertIn("1000k", relay)
        self.assertIn("preset:v ultrafast", relay)
        self.assertIn("tune:v zerolatency", relay)
        self.assertIn("Med is a 960×540 H.264 picture", readme)
        self.assertIn("keeps about a second of picture in hand", readme)
        self.assertIn("Dalewood Home Tab", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)
        self.assertIn("The Pi touch display still uses the original 1920×1200 landscape screen", readme)


class FakeLiveCameraHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    hits: list[str] = []

    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        self.hits.append(self.path)
        if path == "/api/status":
            self._json(200, {"ok": True})
            return
        if path == "/rtc/api/stream.mp4":
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            # Keep the body open and send a chunk, pause, then another chunk.
            # The dashboard proxy must pass both pieces through without waiting
            # for the end of the live response.
            self.wfile.write(b"\x00\x00\x00\x18ftypmp42dalewood-live-a")
            self.wfile.flush()
            time.sleep(0.35)
            self.wfile.write(b"dalewood-live-b")
            self.wfile.flush()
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
            try:
                self.connection.sendall(b"\x81\x04live")
                time.sleep(0.35)
                self.connection.sendall(b"\x81\x04more")
            except OSError:
                return
            return
        self._json(404, {"error": "missing"})

    def _json(self, status: int, payload) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def _ws_accept(key: str) -> str:
    import base64
    import hashlib

    raw = hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
    return base64.b64encode(raw).decode()


class LiveProxyStreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FakeLiveCameraHandler.hits = []
        cls.cam_port = _free_port()
        cls.cam = ThreadingHTTPServer(("127.0.0.1", cls.cam_port), FakeLiveCameraHandler)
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

    def test_live_mp4_proxy_does_not_hold_the_first_chunk(self):
        url = f"http://127.0.0.1:{self.port}/cam/rtc/api/stream.mp4?src=cam_yard_main&video=h264"
        started = time.time()
        with urllib.request.urlopen(url, timeout=8) as res:
            first = res.read(24)
            first_at = time.time() - started
            rest = first + res.read()
        self.assertLess(first_at, 0.3, first_at)
        self.assertIn(b"dalewood-live-a", rest)
        self.assertIn(b"dalewood-live-b", rest)

    def test_websocket_proxy_forwards_later_frames(self):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        key = __import__("base64").b64encode(os.urandom(16)).decode()
        req = (
            "GET /cam/rtc/api/ws?src=cam_yard_main HTTP/1.1\r\n"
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
        while time.time() < deadline and b"more" not in data:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
        sock.close()
        self.assertIn(b"101", data)
        self.assertIn(b"live", data)
        self.assertIn(b"more", data)


class LiveBufferBrowserTests(unittest.TestCase):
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

    def test_catch_up_keeps_a_one_second_live_buffer(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1200})
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#cameras", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                result = page.evaluate(
                    """() => {
                      const live = window.DalewoodLive;
                      const video = { currentTime: 10, seeking: false, playbackRate: 1 };
                      const sb = { buffered: { length: 1, start: () => 0, end: () => 12.2 } };
                      live.catchUp(video, sb);
                      const gentle = { rate: video.playbackRate, time: video.currentTime };
                      video.currentTime = 10;
                      video.playbackRate = 1;
                      sb.buffered.end = () => 16;
                      live.catchUp(video, sb);
                      const jump = { rate: video.playbackRate, time: video.currentTime };
                      const thin = { currentTime: 10, seeking: false, playbackRate: 1 };
                      const thinSb = { buffered: { length: 1, start: () => 9.4, end: () => 10.3 } };
                      return {
                        min: live.minBuffer,
                        target: live.targetBuffer,
                        seekAfter: live.seekAfter,
                        readyThin: live.ready(thin, thinSb),
                        readyFull: live.ready({ currentTime: 10 }, { buffered: { length: 1, start: () => 0, end: () => 11 } }),
                        gentle,
                        jump,
                      };
                    }"""
                )
                self.assertEqual(result["min"], 0.8)
                self.assertEqual(result["target"], 1)
                self.assertEqual(result["seekAfter"], 4.5)
                self.assertFalse(result["readyThin"])
                self.assertTrue(result["readyFull"])
                self.assertEqual(result["gentle"]["rate"], 1.08)
                self.assertEqual(result["gentle"]["time"], 10)
                self.assertEqual(result["jump"]["rate"], 1)
                self.assertAlmostEqual(result["jump"]["time"], 15.0, places=3)
                page.close()
            finally:
                browser.close()

    def test_pi_layout_still_defaults_to_hd(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1200})
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#cameras", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_selector(".ptzcard [data-quality=hd]")
                on = page.locator(".ptzcard [data-quality].on").get_attribute("data-quality")
                self.assertEqual(on, "hd")
                page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
