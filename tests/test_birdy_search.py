"""Birdy search screen, backend lookup, and clip proxy."""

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
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from dashboard import birds, demo
from dashboard.server import _public_bird_media


ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class _BirdServer(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self._reply("GET", b"")

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        self._reply("POST", raw)

    def _reply(self, method, raw):
        parsed = urllib.parse.urlsplit(self.path)
        self.server.hits.append((method, parsed.path, parsed.query, raw))
        status, ctype, body = self.server.reply(method, parsed.path, parsed.query, raw)
        if isinstance(body, str):
            body = body.encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            return

    def log_message(self, fmt, *args):
        return


def _serve(reply):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _BirdServer)
    server.reply = reply
    server.hits = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


BARN_OWL_CLIP = "Barn_Owl-79-2026-12-12-birdnet-06:12:04.mp3"


class BirdySearchUnitTests(unittest.TestCase):
    def test_query_matches_common_and_scientific_names(self):
        row = {"name": "Barn Owl", "scientificName": "Tyto alba"}
        self.assertTrue(birds.matches_query(row, "owl"))
        self.assertTrue(birds.matches_query(row, "Tyto"))
        self.assertTrue(birds.matches_query(row, "barn owl"))
        self.assertFalse(birds.matches_query(row, "Buzzard"))
        self.assertEqual(birds.normalize_query("  Barn   Owl  "), "Barn Owl")
        self.assertEqual(len(birds.normalize_query("x" * 200)), birds.QUERY_MAX)

    def test_clip_names_reject_path_tricks(self):
        self.assertTrue(birds.safe_clip_file(BARN_OWL_CLIP))
        self.assertFalse(birds.safe_clip_file("../secret.mp3"))
        self.assertFalse(birds.safe_clip_file("foo/bar.mp3"))
        self.assertFalse(birds.safe_clip_file("owl.exe"))
        self.assertTrue(birds.safe_clip_id("42"))
        self.assertFalse(birds.safe_clip_id("42;drop"))
        self.assertEqual(
            birds.clip_url("http://birdy.lan:3001", BARN_OWL_CLIP, ""),
            "http://birdy.lan:3001/api/audio/" + urllib.parse.quote(BARN_OWL_CLIP),
        )
        self.assertEqual(birds.clip_url("http://birdy.lan:3001", "", "17"), "http://birdy.lan:3001/api/v2/audio/17")
        self.assertEqual(birds.clip_url("http://birdy.lan:3001", "../x.mp3", ""), "")

    def test_public_media_rewrites_clip_through_the_dashboard(self):
        row = _public_bird_media(
            {
                "name": "Barn Owl",
                "fileName": BARN_OWL_CLIP,
                "id": "",
                "image": "https://upload.wikimedia.org/owl.jpg",
            }
        )
        self.assertEqual(row["audio"], "/api/birdy/clip?file=" + urllib.parse.quote(BARN_OWL_CLIP))
        self.assertEqual(row["image"], "https://upload.wikimedia.org/owl.jpg")
        blocked = _public_bird_media({"name": "Owl", "fileName": "../x.mp3", "image": "javascript:alert(1)"})
        self.assertEqual(blocked["audio"], "")
        self.assertEqual(blocked["image"], "")

    def test_demo_search_finds_barn_owl_and_buzzard(self):
        empty = demo.birdy_search("")
        self.assertTrue(empty["results"])
        self.assertEqual(empty["results"][0]["name"], "Robin")
        owl = demo.birdy_search("Barn Owl")
        self.assertEqual([row["name"] for row in owl["results"]], ["Barn Owl"])
        self.assertEqual(owl["results"][0]["scientificName"], "Tyto alba")
        buzzard = demo.birdy_search("Buteo")
        self.assertEqual(buzzard["results"][0]["name"], "Buzzard")
        self.assertEqual(demo.birdy_search("no-such-bird")["results"], [])

    def test_birdy_species_lookup_and_today_fallback(self):
        catalog = {
            "species": [
                {"commonName": "Robin", "scientificName": "Erithacus rubecula", "detections": 12, "lastSeen": "2026-12-12"},
                {"commonName": "Barn Owl", "scientificName": "Tyto alba", "detections": 4, "lastSeen": "2026-12-12"},
                {"commonName": "Buzzard", "scientificName": "Buteo buteo", "detections": 7, "lastSeen": "2026-12-11"},
            ]
        }
        owl_rows = [
            {
                "commonName": "Barn Owl",
                "scientificName": "Tyto alba",
                "date": "2026-12-12",
                "time": "06:12:04",
                "confidence": 0.79,
                "fileName": BARN_OWL_CLIP,
            }
        ]
        today = [
            {"commonName": "Robin", "scientificName": "Erithacus rubecula", "time": "14:52:01", "confidence": 0.96, "date": "2026-12-12"},
            {"commonName": "Barn Owl", "scientificName": "Tyto alba", "time": "06:12:04", "confidence": 0.79, "date": "2026-12-12", "fileName": BARN_OWL_CLIP},
        ]

        def reply(method, path, query, raw):
            if path == "/api/likelihood/species":
                return 200, "application/json", json.dumps(catalog)
            if path == "/api/detections/species/Tyto%20alba" or path == "/api/detections/species/Tyto alba":
                return 200, "application/json", json.dumps(owl_rows)
            if path == "/api/detections/today":
                return 200, "application/json", json.dumps(today)
            if path == "/api/detections/summary/today":
                return 200, "application/json", json.dumps({"species": catalog["species"]})
            if path == "/api/notifications":
                return 200, "application/json", json.dumps({"notifications": []})
            if method == "POST" and path == "/api/images/batch":
                asked = json.loads(raw.decode())["species"]
                return 200, "application/json", json.dumps({"images": {name: "https://upload.wikimedia.org/" + urllib.parse.quote(name) + ".jpg" for name in asked}})
            return 404, "application/json", json.dumps({"error": "Not found"})

        server = _serve(reply)
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}/"
            found = birds.search(base, "Barn Owl", timeout=2)
            self.assertTrue(found["ok"])
            self.assertEqual(found["results"][0]["name"], "Barn Owl")
            self.assertEqual(found["results"][0]["scientificName"], "Tyto alba")
            self.assertEqual(found["results"][0]["fileName"], BARN_OWL_CLIP)
            self.assertEqual(found["results"][0]["count"], 4)
            self.assertTrue(found["results"][0]["image"].startswith("https://upload.wikimedia.org/"))
            recent = birds.search(base, "", timeout=2)
            self.assertEqual(recent["results"][0]["name"], "Robin")
            self.assertTrue(any(path == "/api/likelihood/species" for _m, path, _q, _r in server.hits))
        finally:
            server.shutdown()
            server.server_close()

    def test_birdnet_go_search_and_recent_filter_fallback(self):
        go_hit = {
            "results": [
                {
                    "id": "17",
                    "commonName": "Buzzard",
                    "scientificName": "Buteo buteo",
                    "date": "2026-12-12",
                    "time": "11:05:00",
                    "confidence": 0.82,
                    "clipName": "buzzard.mp3",
                }
            ],
            "total": 1,
        }
        recent = [
            {"id": 3, "commonName": "Robin", "scientificName": "Erithacus rubecula", "time": "14:52:01", "confidence": 0.9},
            {"id": 4, "commonName": "Buzzard", "scientificName": "Buteo buteo", "time": "11:05:00", "confidence": 0.82},
        ]

        def reply_search(method, path, query, raw):
            if method == "POST" and path == "/api/v2/search":
                body = json.loads(raw.decode())
                self.assertEqual(body["species"], "Buzzard")
                return 200, "application/json", json.dumps(go_hit)
            if path.startswith("/api/images/"):
                return 404, "application/json", "{}"
            return 404, "application/json", json.dumps({"error": "Not found"})

        server = _serve(reply_search)
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}/"
            found = birds.search(base, "Buzzard", timeout=2)
            self.assertTrue(found["ok"])
            self.assertEqual(found["results"][0]["name"], "Buzzard")
            self.assertEqual(found["results"][0]["id"], "17")
            self.assertEqual(found["source"], "birdnet-go")
        finally:
            server.shutdown()
            server.server_close()

        def reply_fallback(method, path, query, raw):
            if path == "/api/v2/detections/recent":
                return 200, "application/json", json.dumps(recent)
            if path == "/api/detections/today":
                return 200, "application/json", json.dumps(recent)
            return 404, "application/json", json.dumps({"error": "Not found"})

        server = _serve(reply_fallback)
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}/"
            found = birds.search(base, "Buzzard", timeout=2)
            self.assertTrue(found["ok"])
            self.assertEqual([row["name"] for row in found["results"]], ["Buzzard"])
        finally:
            server.shutdown()
            server.server_close()

    def test_frontend_birdy_search_markup(self):
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
        overlay = (ROOT / "extension" / "overlay.js").read_text(encoding="utf-8")
        self.assertIn('data-go="birds"', html)
        self.assertIn(">Birdy<", html)
        self.assertIn('data-url="birds">Birdy<', overlay)
        self.assertIn("Open Birdy App", js)
        self.assertIn("Back to Birdy Search", js)
        self.assertIn("/api/birdy/search", js)
        self.assertIn('id="birdy-q"', js)
        self.assertIn("clear-birdy", js)
        self.assertIn("birdfeed", js)
        self.assertIn(".birdybar .openbirdy", css)
        self.assertIn("min-height:72px", css.replace(" ", ""))
        self.assertIn("html.compact .birdybar", css)
        self.assertIn("@media (max-width:699px)", css)
        self.assertIn("html.compact", css)
        self.assertIn("function usePiStage()", js)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Dalewood", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)
        self.assertIn("Back to Birdy Search", readme)


class BirdySearchServerTests(unittest.TestCase):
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

    def test_demo_search_endpoint(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/birdy/search?demo=1&q=Robin", timeout=3) as res:
            payload = json.loads(res.read().decode())
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["results"])
        self.assertTrue(all("Robin" in row["name"] for row in payload["results"]))
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/birdy/search?demo=1", timeout=3) as res:
            recent = json.loads(res.read().decode())
        self.assertGreaterEqual(len(recent["results"]), 4)

    def test_clip_proxy_rejects_unsafe_names(self):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/birdy/clip?file=../etc/passwd", timeout=3)
            self.fail("unsafe clip should be rejected")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 400)

    def test_birdy_nav_opens_search_then_the_app(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1920, "height": 1200})
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#home", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.locator("#handle").click()
                page.locator('#panel [data-go="birds"]').click()
                page.wait_for_function("() => !document.querySelector('#panel').classList.contains('open')")
                page.wait_for_selector("#birdy-q")
                self.assertIn("Birdy", page.locator("#panel [data-go=birds]").inner_text())
                self.assertTrue(page.locator("button.openbirdy").is_visible())
                self.assertEqual(page.locator("button.openbirdy").inner_text(), "Open Birdy App")
                page.wait_for_selector(".birdyhit")
                self.assertIn("Robin", page.locator(".birdy-results").inner_text())
                page.fill("#birdy-q", "Barn Owl")
                page.wait_for_function("() => { const text = document.querySelector('.birdyhits').innerText; return text.includes('Barn Owl') && !text.includes('Robin'); }")
                self.assertNotIn("Robin", page.locator(".birdyhits").inner_text())
                page.locator("[data-act=clear-birdy]").click()
                page.wait_for_function("() => document.querySelector('#birdy-q').value === ''")
                page.wait_for_function("() => document.querySelector('.birdy-results').innerText.includes('Robin')")
                box = page.locator("#birdy-q").bounding_box()
                self.assertGreaterEqual(box["height"], 64)
                open_box = page.locator("button.openbirdy").bounding_box()
                self.assertGreaterEqual(open_box["height"], 64)
                page.locator("button.openbirdy").click()
                page.wait_for_selector("[data-act=close-birdy]")
                self.assertEqual(page.locator("[data-act=close-birdy]").inner_text(), "Back to Birdy Search")
                page.locator("[data-act=close-birdy]").click()
                page.wait_for_selector("#birdy-q")
                bg = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
                self.assertNotEqual(bg, "rgb(255, 255, 255)")
                self.assertFalse(page.evaluate("() => document.documentElement.classList.contains('compact')"))
            finally:
                browser.close()

    def test_birdy_search_reflows_on_tablets_and_phones(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            try:
                for width, height in ((1280, 800), (390, 844), (844, 390)):
                    page.set_viewport_size({"width": width, "height": height})
                    page.goto(f"http://127.0.0.1:{self.port}/?demo=1#birds", wait_until="domcontentloaded")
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
                    page.wait_for_selector("#birdy-q")
                    page.wait_for_selector(".birdyhit")
                    info = page.evaluate(
                        """() => ({
                            compact: document.documentElement.classList.contains('compact'),
                            overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
                            searchH: document.querySelector('#birdy-q').getBoundingClientRect().height,
                            openH: document.querySelector('button.openbirdy').getBoundingClientRect().height,
                            title: document.querySelector('.pagehead h1').textContent,
                        })"""
                    )
                    landscape_tablet = width > height and width >= 800 and height >= 480
                    if landscape_tablet:
                        self.assertFalse(info["compact"], (width, height, info))
                    else:
                        self.assertTrue(info["compact"], (width, height, info))
                    self.assertFalse(info["overflowX"], (width, height, info))
                    self.assertEqual(info["title"], "Birdy")
                    min_tap = 28 if landscape_tablet else 44
                    self.assertGreaterEqual(info["searchH"], min_tap, (width, height, info))
                    self.assertGreaterEqual(info["openH"], min_tap, (width, height, info))
                    page.fill("#birdy-q", "Tyto alba")
                    page.wait_for_function("() => { const text = document.querySelector('.birdyhits').innerText; return text.includes('Barn Owl') && !text.includes('Robin'); }")
                    page.locator("[data-act=clear-birdy]").click()
                    page.wait_for_function("() => document.querySelector('#birdy-q').value === ''")
                    page.locator("button.openbirdy").click()
                    page.wait_for_selector("[data-act=close-birdy]")
                    back = page.locator("[data-act=close-birdy]").bounding_box()
                    self.assertGreaterEqual(back["height"], min_tap, (width, height, back))
                    page.locator("[data-act=close-birdy]").click()
                    page.wait_for_selector("#birdy-q")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
