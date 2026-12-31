"""v1.0.17 checks: HD live view on tablets through the NAS Docker port."""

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


class FakeHdCameraHandler(BaseHTTPRequestHandler):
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
            # HD main streams often wait for the next keyframe. Hold the first
            # byte longer than the old 8-second player timeout would have been
            # willing to sit on a cheap test, but long enough to prove the
            # proxy does not give up while the picture is still starting.
            delay = 2.4 if "cam_yard_main" in self.path else 0.05
            time.sleep(delay)
            body = b"\x00\x00\x00\x18ftypmp42" + b"dalewood-hd-live" * 40
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body[:24])
            self.wfile.flush()
            time.sleep(0.2)
            self.wfile.write(body[24:])
            return
        self._json(404, {"error": "missing"})

    def _json(self, status: int, payload) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class HdLiveSourceTests(unittest.TestCase):
    def test_version_hd_player_ffmpeg_and_proxy_source(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.17")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        server = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        relay = (ROOT / "camera" / "internal" / "relay" / "relay.go").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("PLAYER_START_HD_MS = 20000", js)
        self.assertIn("PLAYER_START_MS = 12000", js)
        self.assertIn("function browserSupportsHevc()", js)
        self.assertIn("function liveMp4Url(", js)
        self.assertIn("browserSupportsHevc()", js)
        self.assertIn('(!remoteLiveView() && browserSupportsHevc()) ? "h264,h265" : "h264"', js)
        self.assertIn("hvc1.1.6.L153.B0", js)
        self.assertIn("avc1.640032", js)
        self.assertIn('return state.camQuality === "hd" ? "main" : "sub"', js)
        self.assertIn("LIVE_PROXY_START_TIMEOUT = 45", server)
        self.assertIn("self._clear_socket_timeout()", server)
        self.assertIn("timeout=LIVE_PROXY_START_TIMEOUT", server)
        self.assertIn("ffmpeg", dockerfile)
        self.assertIn("linux/arm64", dockerfile)
        self.assertIn("linux/amd64", dockerfile)
        self.assertIn("h264FallbackSrc", relay)
        self.assertIn('return "ffmpeg:" + name + "#video=h264"', relay)
        self.assertIn("haveFFmpeg()", relay)
        self.assertIn("converts H.265 only while someone is watching", readme)
        self.assertIn("copies H.264 through", readme)
        self.assertIn("Dalewood Home Tab", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)
        self.assertIn("html.compact body.cam-expanded .stagecam", css)
        self.assertIn("function usePiStage()", js)
        install = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("Raspberry Pi 5", install)
        self.assertNotIn("ffmpeg", install)


class HdLiveProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FakeHdCameraHandler.hits = []
        cls.cam_port = _free_port()
        cls.cam = ThreadingHTTPServer(("127.0.0.1", cls.cam_port), FakeHdCameraHandler)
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

    def test_hd_stream_mp4_waits_for_the_first_keyframe(self):
        url = (
            f"http://127.0.0.1:{self.port}/cam/rtc/api/stream.mp4"
            "?src=cam_yard_main&video=h264"
        )
        started = time.time()
        with urllib.request.urlopen(url, timeout=12) as res:
            self.assertEqual(res.status, 200)
            self.assertIn("video/mp4", res.headers.get_content_type())
            body = res.read()
        elapsed = time.time() - started
        self.assertGreaterEqual(elapsed, 2.0)
        self.assertIn(b"dalewood-hd-live", body)
        self.assertTrue(any("cam_yard_main" in hit and "video=h264" in hit for hit in FakeHdCameraHandler.hits), FakeHdCameraHandler.hits)

    def test_light_stream_mp4_still_proxies(self):
        url = f"http://127.0.0.1:{self.port}/cam/rtc/api/stream.mp4?src=cam_yard_sub&video=h264"
        with urllib.request.urlopen(url, timeout=8) as res:
            body = res.read()
        self.assertIn(b"dalewood-hd-live", body)


if __name__ == "__main__":
    unittest.main()
