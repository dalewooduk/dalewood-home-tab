"""v1.0.19 checks: Med 720p live view, Light/Med/HD controls, HD MSE H.264 token."""

from __future__ import annotations

import json
import os
import shutil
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


class V1018SourceTests(unittest.TestCase):
    def test_version_med_quality_mse_and_go2rtc_source(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.19")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        relay = (ROOT / "camera" / "internal" / "relay" / "relay.go").read_text(encoding="utf-8")
        control = (ROOT / "camera" / "internal" / "server" / "control.go").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        demo = (ROOT / "dashboard" / "demo.py").read_text(encoding="utf-8")
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")

        self.assertIn('"version": "1.0.19"', demo)
        self.assertIn('data-quality="light"', js)
        self.assertIn('data-quality="med"', js)
        self.assertIn('data-quality="hd"', js)
        self.assertIn(">Med</button>", js)
        self.assertIn('dalewood.camQuality', js)
        self.assertIn("function defaultCamQuality()", js)
        self.assertIn('if (state.system && state.system.docker) return "med";', js)
        self.assertIn('if (state.camQuality === "med") return "med";', js)
        self.assertIn("applyCamQualityPreference()", js)
        self.assertIn('const h264 = "avc1.640029"', js)
        self.assertIn("function mseSourceBufferType(", js)
        self.assertIn("go2rtc 1.10.0 only treats the exact token avc1.640029 as H.264", js)
        self.assertNotIn('isTypeSupported(\'video/mp4; codecs="\' + codec + \'"\')', js)

        self.assertIn("body.cam-expanded .quality-float{display:flex;position:absolute;left:20px;top:22px;width:420px", css)
        self.assertIn("html.compact body.cam-expanded .quality-float{left:12px;top:10px;width:min(280px,calc(100% - 118px))}", css)
        self.assertIn("html.compact.phone body.cam-expanded .quality-float{width:min(214px,calc(100% - 128px))}", css)

        self.assertIn('case "main", "med":', relay)
        self.assertIn('return "ffmpeg:" + mainName + "#video=med"', relay)
        self.assertIn("scale=960:-2", relay)
        self.assertIn("-r 12", relay)
        self.assertIn("profile:v baseline", relay)
        self.assertIn("950k", relay)
        self.assertIn("NormalizeProfile", control)
        self.assertIn("ffmpeg", dockerfile)
        self.assertIn("Med is a 960×540 H.264 picture", readme)
        self.assertIn("The NAS starts on Med", readme)
        self.assertIn("Dalewood Home Tab", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)
        install = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertNotIn("ffmpeg", install)


class FakeMedCameraHandler(BaseHTTPRequestHandler):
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
            body = b"\x00\x00\x00\x18ftypmp42" + b"dalewood-med-live" * 40
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self._json(404, {"error": "missing"})

    def _json(self, status: int, payload) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class MedLiveProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FakeMedCameraHandler.hits = []
        cls.cam_port = _free_port()
        cls.cam = ThreadingHTTPServer(("127.0.0.1", cls.cam_port), FakeMedCameraHandler)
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

    def test_med_stream_mp4_proxies_through_8090(self):
        url = f"http://127.0.0.1:{self.port}/cam/rtc/api/stream.mp4?src=cam_yard_med&video=h264"
        with urllib.request.urlopen(url, timeout=8) as res:
            self.assertEqual(res.status, 200)
            body = res.read()
        self.assertIn(b"dalewood-med-live", body)
        self.assertTrue(any("cam_yard_med" in hit and "video=h264" in hit for hit in FakeMedCameraHandler.hits), FakeMedCameraHandler.hits)

    def test_docker_system_flag_is_set(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/system", timeout=5) as res:
            data = json.loads(res.read().decode())
        self.assertTrue(data.get("docker"))


class Go2rtcMedConvertTests(unittest.TestCase):
    """Prove go2rtc 1.10.0 builds Med on demand as 960×540 H.264 and keeps HD on H.264."""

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
                    '  med: "-vf scale=960:-2 -r 12 -codec:v libx264 -g:v 24 -preset:v ultrafast -tune:v zerolatency -profile:v baseline -pix_fmt:v yuv420p -b:v 950k -maxrate:v 1000k -bufsize:v 1000k -bf 0 -an"',
                    "streams:",
                    "  cam_src_h265: exec:ffmpeg -hide_banner -loglevel error -re -f lavfi -i testsrc=size=1920x1080:rate=25 -c:v libx265 -preset ultrafast -x265-params keyint=25:bframes=0 -pix_fmt yuv420p -an -f mpegts -",
                    "  cam_yard_main:",
                    f"    - rtsp://127.0.0.1:{cls.rtsp_port}/cam_src_h265#media=video",
                    "    - ffmpeg:cam_yard_main#video=h264",
                    "  cam_yard_med:",
                    "    - ffmpeg:cam_yard_main#video=med",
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

    def test_idle_go2rtc_does_not_run_med_ffmpeg(self):
        time.sleep(0.4)
        with urllib.request.urlopen(f"http://127.0.0.1:{self.api_port}/api/streams", timeout=3) as res:
            streams = json.loads(res.read().decode())
        self.assertIn("cam_yard_med", streams)
        self.assertFalse(streams["cam_yard_med"].get("consumers"))
        self.assertFalse(streams["cam_yard_main"].get("consumers"))

    def test_med_stream_is_960x540_h264_near_12fps(self):
        out = Path(self.tmp.name) / "med.mp4"
        url = f"http://127.0.0.1:{self.api_port}/api/stream.mp4?src=cam_yard_med&video=h264"
        chunks = []
        started = time.time()
        with urllib.request.urlopen(url, timeout=12) as res:
            self.assertEqual(res.status, 200)
            ctype = res.headers.get("Content-Type") or ""
            self.assertIn("avc1", ctype)
            self.assertNotIn("hvc1", ctype)
            while time.time() - started < 3.2:
                chunk = res.read(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        out.write_bytes(b"".join(chunks))
        self.assertGreater(out.stat().st_size, 20000)
        probe = subprocess.check_output(
            [
                "ffprobe",
                "-hide_banner",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,width,height,avg_frame_rate",
                "-of",
                "json",
                str(out),
            ],
            text=True,
        )
        info = json.loads(probe)["streams"][0]
        self.assertEqual(info["codec_name"], "h264")
        self.assertEqual(int(info["width"]), 960)
        self.assertEqual(int(info["height"]), 540)
        num, den = info["avg_frame_rate"].split("/")
        fps = float(num) / float(den or 1)
        self.assertGreaterEqual(fps, 8)
        self.assertLessEqual(fps, 16)

    def test_hd_h264_mse_token_does_not_fall_back_to_hevc(self):
        mime = _mse_mime(self.api_port, "cam_yard_main", "avc1.640029")
        self.assertIn("avc1", mime)
        self.assertNotIn("hvc1", mime)
        hevc = _mse_mime(self.api_port, "cam_yard_main", "avc1.42E01E,avc1.4D401F")
        self.assertIn("hvc1", hevc)


def _mse_mime(api_port: int, src: str, codecs: str) -> str:
    """Minimal WebSocket MSE handshake against go2rtc."""
    import base64
    import hashlib
    import os as _os

    key = base64.b64encode(_os.urandom(16)).decode()
    req = (
        f"GET /api/ws?src={src} HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{api_port}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "\r\n"
    )
    sock = socket.create_connection(("127.0.0.1", api_port), timeout=8)
    try:
        sock.sendall(req.encode())
        header = b""
        while b"\r\n\r\n" not in header:
            chunk = sock.recv(4096)
            if not chunk:
                break
            header += chunk
        if b"101" not in header.split(b"\r\n", 1)[0]:
            raise RuntimeError(header.decode("latin1", "replace"))
        payload = json.dumps({"type": "mse", "value": codecs}).encode()
        sock.sendall(_ws_frame(payload))
        deadline = time.time() + 10
        buf = header.split(b"\r\n\r\n", 1)[1]
        while time.time() < deadline:
            while True:
                frame, buf = _ws_read(buf)
                if frame is None:
                    break
                if frame[:1] == b"{":
                    msg = json.loads(frame.decode())
                    if msg.get("type") == "mse":
                        return str(msg.get("value") or "")
                    if msg.get("type") == "error":
                        raise RuntimeError(msg)
            sock.settimeout(max(0.2, deadline - time.time()))
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                break
            buf += chunk
        raise RuntimeError("go2rtc did not answer the MSE handshake")
    finally:
        sock.close()


def _ws_frame(payload: bytes) -> bytes:
    import os as _os

    mask = _os.urandom(4)
    header = bytearray([0x81])
    n = len(payload)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header.extend(n.to_bytes(2, "big"))
    else:
        raise RuntimeError("payload too big")
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return bytes(header) + masked


def _ws_read(buf: bytes):
    if len(buf) < 2:
        return None, buf
    opcode = buf[0] & 0x0F
    masked = buf[1] & 0x80
    n = buf[1] & 0x7F
    idx = 2
    if n == 126:
        if len(buf) < 4:
            return None, buf
        n = int.from_bytes(buf[2:4], "big")
        idx = 4
    elif n == 127:
        if len(buf) < 10:
            return None, buf
        n = int.from_bytes(buf[2:10], "big")
        idx = 10
    mask = b""
    if masked:
        if len(buf) < idx + 4:
            return None, buf
        mask = buf[idx : idx + 4]
        idx += 4
    if len(buf) < idx + n:
        return None, buf
    data = buf[idx : idx + n]
    rest = buf[idx + n :]
    if masked:
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    if opcode == 0x8:
        return b"", rest
    return data, rest


class QualityBrowserTests(unittest.TestCase):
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

        cls.docker_tmp = tempfile.TemporaryDirectory()
        cls.docker_port = _free_port()
        docker_env = os.environ.copy()
        docker_env["DALEWOOD_CONFIG"] = str(Path(cls.docker_tmp.name) / "config.json")
        docker_env["DALEWOOD_PORT"] = str(cls.docker_port)
        docker_env["DALEWOOD_HOST"] = "0.0.0.0"
        docker_env["DALEWOOD_DOCKER"] = "1"
        docker_env["DALEWOOD_NO_DISCOVER"] = "1"
        cls.docker_proc = subprocess.Popen(
            [sys.executable, "-m", "dashboard"],
            cwd=str(ROOT),
            env=docker_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        _wait_health(cls.docker_port, cls.docker_proc)

    @classmethod
    def tearDownClass(cls):
        for proc in (cls.proc, cls.docker_proc):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            if proc.stdout:
                proc.stdout.close()
        cls.tmp.cleanup()
        cls.docker_tmp.cleanup()

    def _open(self, browser, port, viewport, demo=True):
        page = browser.new_page(viewport=viewport)
        query = "?demo=1#cameras" if demo else "#cameras"
        page.goto(f"http://127.0.0.1:{port}/{query}", wait_until="domcontentloaded")
        page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
        page.wait_for_selector(".ptzcard [data-quality=med]")
        return page

    def _assert_quality_row(self, page, expected):
        for name in ("light", "med", "hd"):
            btn = page.locator(f".ptzcard [data-quality={name}]")
            self.assertTrue(btn.is_visible(), name)
        on = page.locator(".ptzcard [data-quality].on").get_attribute("data-quality")
        self.assertEqual(on, expected)
        boxes = page.evaluate(
            """() => Array.from(document.querySelectorAll('.ptzcard [data-quality]')).map(el => {
                const r = el.getBoundingClientRect();
                return {q: el.dataset.quality, x: r.x, y: r.y, w: r.width, h: r.height, r: r.right, b: r.bottom};
            })"""
        )
        self.assertEqual([row["q"] for row in boxes], ["light", "med", "hd"])
        for left, right in zip(boxes, boxes[1:]):
            self.assertLessEqual(left["r"], right["x"] + 1)

    def test_pi_defaults_to_hd_and_keeps_three_quality_buttons(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = self._open(browser, self.port, {"width": 1920, "height": 1200})
                self._assert_quality_row(page, "hd")
                page.locator("[data-act=fullscreen]").evaluate("el => el.click()")
                self.assertTrue(page.locator(".quality-float [data-quality=med]").is_visible())
                overlap = page.evaluate(
                    """() => {
                      const q = document.querySelector('.quality-float').getBoundingClientRect();
                      const exit = document.querySelector('#fs-exit').getBoundingClientRect();
                      return !(q.right <= exit.left || exit.right <= q.left || q.bottom <= exit.top || exit.bottom <= q.top);
                    }"""
                )
                self.assertFalse(overlap)
                page.close()
            finally:
                browser.close()

    def test_tablet_and_phone_keep_light_med_hd_apart(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                for viewport in (
                    {"width": 1280, "height": 800},
                    {"width": 1024, "height": 600},
                    {"width": 390, "height": 844},
                ):
                    page = self._open(browser, self.port, viewport)
                    self._assert_quality_row(page, "hd")
                    page.locator("[data-act=fullscreen]").evaluate("el => el.click()")
                    self.assertTrue(page.locator(".quality-float [data-quality=light]").is_visible())
                    self.assertTrue(page.locator(".quality-float [data-quality=med]").is_visible())
                    self.assertTrue(page.locator(".quality-float [data-quality=hd]").is_visible())
                    overlap = page.evaluate(
                        """() => {
                          const q = document.querySelector('.quality-float').getBoundingClientRect();
                          const exit = document.querySelector('#fs-exit').getBoundingClientRect();
                          return !(q.right <= exit.left - 2 || exit.right <= q.left - 2 || q.bottom <= exit.top - 2 || exit.bottom <= q.top - 2);
                        }"""
                    )
                    self.assertFalse(overlap, viewport)
                    page.close()
            finally:
                browser.close()

    def test_quality_choice_sticks_in_local_storage(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = self._open(browser, self.port, {"width": 1920, "height": 1200})
                page.locator('.ptzcard [data-quality=med]').evaluate("el => el.click()")
                page.wait_for_function("() => window.Dalewood.camQuality === 'med'")
                saved = page.evaluate("() => localStorage.getItem('dalewood.camQuality')")
                self.assertEqual(saved, "med")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_selector(".ptzcard [data-quality=med]")
                self.assertTrue(page.locator('.ptzcard [data-quality=med]').evaluate("el => el.classList.contains('on')"))
                page.close()
            finally:
                browser.close()

    def test_docker_defaults_to_med_until_a_choice_is_saved(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = self._open(browser, self.docker_port, {"width": 1280, "height": 800}, demo=False)
                self._assert_quality_row(page, "med")
                page.locator('.ptzcard [data-quality=hd]').evaluate("el => el.click()")
                page.wait_for_function("() => window.Dalewood.camQuality === 'hd'")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_selector(".ptzcard [data-quality=hd]")
                self.assertTrue(page.locator('.ptzcard [data-quality=hd]').evaluate("el => el.classList.contains('on')"))
                page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
