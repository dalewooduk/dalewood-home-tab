"""Checks that stay on this computer: no farm network and no secrets required."""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from dashboard import birds, discover, hostops, photos, weather
from dashboard.cli import main as cli_main
from dashboard.configstore import Store, default_config
from dashboard.server import Handler
from http.server import ThreadingHTTPServer

import dashboard.server as server_mod


class WeatherTests(unittest.TestCase):
    def test_compass_and_uv(self):
        self.assertEqual(weather.compass_point(247), "WSW")
        self.assertEqual(weather.compass_point(0), "N")
        self.assertEqual(weather.uv_label(1), "Low")

    def test_cloud_realtime_units_come_out_metric(self):
        payload = {
            "code": 0,
            "data": {
                "outdoor": {
                    "temperature": {"value": "4.2", "unit": "°C", "time": "1700000000"},
                    "feels_like": {"value": "1.1", "unit": "°C"},
                    "dew_point": {"value": "2.2", "unit": "°C"},
                    "humidity": {"value": "87", "unit": "%"},
                },
                "indoor": {"temperature": {"value": "65.5", "unit": "°F"}, "humidity": {"value": "52", "unit": "%"}},
                "rainfall": {"rain_rate": {"value": "0.4", "unit": "mm/h"}, "daily": {"value": "0.14", "unit": "in"}},
                "wind": {"wind_speed": {"value": "5", "unit": "m/s"}, "wind_gust": {"value": "10", "unit": "mph"}, "wind_direction": {"value": "247"}},
                "pressure": {"relative": {"value": "29.77", "unit": "inHg"}},
                "solar_and_uvi": {"solar": {"value": "86", "unit": "W/m²"}, "uvi": {"value": "1"}},
            },
        }
        got = weather.parse_cloud_realtime(payload)
        self.assertAlmostEqual(got["temp"], 4.2, places=1)
        self.assertAlmostEqual(got["indoorTemp"], 18.6, places=1)
        self.assertAlmostEqual(got["rainToday"], 0.14 * 25.4, places=1)
        self.assertAlmostEqual(got["rainRate"], 0.4, places=1)
        self.assertAlmostEqual(got["windSpeed"], 18.0, places=1)
        self.assertEqual(got["windDir"] if "windDir" in got else weather.compass_point(got["windDeg"]), "WSW")
        self.assertGreater(got["pressure"], 1000)

    def test_gateway_live_data(self):
        payload = {
            "common_list": [
                {"id": "0x02", "val": "4.2", "unit": "C"},
                {"id": "0x07", "val": "87%"},
                {"id": "0x0B", "val": "5 m/s"},
                {"id": "0x0A", "val": "247"},
                {"id": "0x17", "val": "1"},
                {"id": "0x15", "val": "86 W/m2"},
            ],
            "rain": [{"id": "0x0E", "val": "0.4 mm/Hr"}, {"id": "0x10", "val": "3.6 mm"}],
            "wh25": [{"intemp": "18.6", "unit": "C", "inhumi": "52%", "rel": "1008 hPa"}],
        }
        got = weather.parse_gateway(payload)
        self.assertAlmostEqual(got["temp"], 4.2)
        self.assertAlmostEqual(got["windSpeed"], 18.0, places=1)
        self.assertAlmostEqual(got["rainToday"], 3.6)
        self.assertAlmostEqual(got["rainRate"], 0.4)
        self.assertAlmostEqual(got["indoorTemp"], 18.6)
        self.assertAlmostEqual(got["pressure"], 1008)

    def test_gateway_reads_piezo_rain_rate(self):
        payload = {
            "common_list": [{"id": "0x02", "val": "4.2", "unit": "C"}],
            "piezoRain": [{"id": "0x0E", "val": "1.6 mm/Hr"}, {"id": "0x10", "val": "2.4 mm"}],
        }
        got = weather.parse_gateway(payload)
        self.assertAlmostEqual(got["rainRate"], 1.6)
        self.assertAlmostEqual(got["rainToday"], 2.4)

    def test_gateway_prefers_the_raining_sensor_when_both_are_present(self):
        payload = {
            "common_list": [{"id": "0x02", "val": "4.2", "unit": "C"}],
            "rain": [{"id": "0x0E", "val": "0.0 mm/Hr"}, {"id": "0x10", "val": "0.0 mm"}],
            "piezoRain": [{"id": "0x0E", "val": "2.2 mm/Hr"}, {"id": "0x10", "val": "5.1 mm"}],
        }
        got = weather.parse_gateway(payload)
        self.assertAlmostEqual(got["rainRate"], 2.2)
        self.assertAlmostEqual(got["rainToday"], 5.1)

    def test_cloud_realtime_reads_piezo_rain_rate(self):
        payload = {
            "code": 0,
            "data": {
                "outdoor": {"temperature": {"value": "4.2", "unit": "°C"}},
                "rainfall": {"rain_rate": {"value": "0.0", "unit": "mm/h"}, "daily": {"value": "0.0", "unit": "mm"}},
                "rainfall_piezo": {"rain_rate": {"value": "1.8", "unit": "mm/h"}, "daily": {"value": "3.2", "unit": "mm"}},
            },
        }
        got = weather.parse_cloud_realtime(payload)
        self.assertAlmostEqual(got["rainRate"], 1.8)
        self.assertAlmostEqual(got["rainToday"], 3.2)
        assembled = weather.assemble(got, None, [], "Cropton")
        self.assertAlmostEqual(assembled["rainRate"], 1.8)
        js = (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn('data-home="rain-rate"', js)
        self.assertIn('setText("rain-rate", nice(w.rainRate))', js)
        self.assertIn('statTile("Rain rate", nice(w.rainRate) + " mm/h")', js)

    def test_history_list_converts_fahrenheit(self):
        payload = {"data": {"outdoor": {"temperature": {"unit": "°F", "list": {"1700000000": "39.6", "1700003600": "41.0"}}}}}
        points = weather.parse_cloud_history(payload)
        self.assertEqual(len(points), 2)
        self.assertAlmostEqual(points[0]["temp"], 4.2, places=1)


class PhotoAndBirdTests(unittest.TestCase):
    def test_folder_ids(self):
        self.assertEqual(photos.folder_id("https://drive.google.com/drive/folders/abcDEF-123_xyz"), "abcDEF-123_xyz")
        self.assertEqual(photos.folder_id("https://drive.google.com/open?id=abcDEF1234"), "abcDEF1234")
        self.assertEqual(photos.folder_id("abcDEF1234567890"), "abcDEF1234567890")
        self.assertEqual(photos.folder_id("not a link"), "")

    def test_embed_html(self):
        html = '<a href="https://drive.google.com/file/d/FILEID1234567890/view">x</a><div id="entry-OTHERID1234567890">'
        ids = photos.parse_embed_html(html)
        self.assertIn("FILEID1234567890", ids)
        self.assertIn("OTHERID1234567890", ids)

    def test_bird_shapes(self):
        go = {"detections": [{"commonName": "European Robin", "confidence": 0.96, "timestamp": "2026-12-12T14:52:00Z", "source": "Garden feeder"}]}
        rows, today = birds.parse_any(go)
        self.assertEqual(rows[0]["name"], "European Robin")
        self.assertEqual(rows[0]["confidence"], 96)
        self.assertEqual(rows[0]["time"], "14:52")
        self.assertEqual(today, 1)
        plain = [{"com_name": "Blue Tit", "confidence": 88, "time": "14:37"}]
        rows, _today = birds.parse_any(plain)
        self.assertEqual(rows[0]["name"], "Blue Tit")
        self.assertEqual(birds.parse_any({"nope": 1})[0], [])


class PersistenceTests(unittest.TestCase):
    def test_blank_secret_does_not_wipe_a_saved_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "config.json")
            store.save({"ecowitt": {"apiKey": "example-api-key", "mac": "00:11:22:33:44:55", "applicationKey": "example-app-key"}})
            kept = store.save({"ecowitt": {"apiKey": "", "applicationKey": ""}})
            self.assertEqual(kept["ecowitt"]["apiKey"], "example-api-key")
            self.assertEqual(kept["ecowitt"]["applicationKey"], "example-app-key")
            mode = stat.S_IMODE(store.path.stat().st_mode)
            self.assertEqual(mode, 0o600)

    def test_new_default_keys_merge_without_resetting_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"ecowitt": {"apiKey": "example-api-key", "mac": "AA:BB:CC:DD:EE:FF"}, "placeName": "Dalewood Farm"}\n', encoding="utf-8")
            os.chmod(path, 0o600)
            loaded = Store(path).snapshot()
            self.assertEqual(loaded["ecowitt"]["apiKey"], "example-api-key")
            self.assertIn("screensaverMinutes", loaded["display"])
            self.assertEqual(loaded["placeName"], "Dalewood Farm")

    def test_installer_and_kiosk_keep_logins(self):
        root = Path(__file__).resolve().parents[1]
        install = (root / "install.sh").read_text(encoding="utf-8")
        kiosk = (root / "kiosk" / "dalewood-kiosk.sh").read_text(encoding="utf-8")
        cli = (root / "dashboard" / "cli.py").read_text(encoding="utf-8")
        self.assertNotRegex(install, r"rm\s[^\n]*config\.json")
        self.assertNotRegex(install, r"rm\s[^\n]*chromium")
        self.assertIn("left as they are", install)
        self.assertIn("/usr/local/bin/dalewood-home-tab", install)
        self.assertNotIn("--incognito", kiosk)
        self.assertNotIn("--guest", kiosk)
        self.assertNotIn("--ozone-platform", kiosk)
        self.assertNotIn("UseOzonePlatform", kiosk)
        self.assertIn(".config/dalewood-home-tab/chromium", kiosk)
        self.assertIn("--touch-events=enabled", kiosk)
        self.assertIn("--renderer-process-limit=1", kiosk)
        self.assertIn("--js-flags=--max-old-space-size=128", kiosk)
        self.assertNotIn("max-old-space-size=96", kiosk)
        self.assertIn("SingletonLock", kiosk)
        self.assertIn("oom_score_adj", kiosk)
        self.assertIn("wake_backlight", kiosk)
        self.assertIn("/api/system/wake", kiosk)
        self.assertIn("brightnessctl set 80%", kiosk)
        self.assertIn("keep_display_awake", kiosk)
        self.assertIn("xset -dpms", kiosk)
        self.assertNotIn("--ozone-platform", kiosk)
        self.assertIn("for group in bluetooth netdev video audio render input", install)
        self.assertIn("input video", (root / "systemd" / "dalewood-home-tab.service").read_text(encoding="utf-8"))
        self.assertIn("usermod -aG", (root / "scripts" / "apply-update.sh").read_text(encoding="utf-8"))
        self.assertIn("zram", install)
        self.assertIn("MemoryMax", (root / "systemd" / "dalewood-home-tab.service").read_text(encoding="utf-8"))
        self.assertIn("config.json", cli)
        self.assertIn("chromium", cli)

    def test_home_stills_and_bird_poll_are_light(self):
        js = (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        self.assertIn("PREVIEW_MS = 30000", js)
        self.assertIn("PREVIEW_STALE_MS = 25000", js)
        self.assertIn("PREVIEW_STAGGER_MS = 400", js)
        self.assertIn("REFRESH_MS = 60000", js)
        self.assertIn("unloadHeavy", js)
        self.assertIn("Open Eufy Security", js)
        self.assertIn("BIRD_MS = 50000", js)
        self.assertIn('const STABLE = new Set(["home"', js)
        self.assertIn("patchHome", js)
        self.assertIn("home-still", js)
        self.assertIn("homeGrid", js)
        self.assertNotIn("cam-pills", js)
        self.assertNotIn("ptzmini", js)
        self.assertIn('spotifyOn ? api("/api/spotify/now"', js)
        self.assertIn("/api/cameras/preview/", js)
        self.assertIn("Camera offline", js)
        self.assertNotIn("touch-action:none", css.replace(" ", ""))
        self.assertIn("touch-action:manipulation", css.replace(" ", ""))
        self.assertIn("-webkit-overflow-scrolling:touch", css.replace(" ", ""))
        self.assertNotIn("backdrop-filter", css)
        self.assertNotIn("blur(2px)", css)
        self.assertNotIn("0 20px 50px", css)
        self.assertNotIn("24px 0 70px", css)
        self.assertIn("rgba(16,21,35,.96)", css.replace(" ", ""))
        server = (Path(__file__).resolve().parents[1] / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertLess(server.index("nosave=1"), server.index("frame.jpeg"))
        self.assertIn('profile = "sub"', server)
        self.assertIn("STILL_MAX_W = 800", server)
        self.assertIn("STILL_MAX_H = 450", server)
        self.assertIn("quality=84", server)
        self.assertIn("PREVIEW_MAX_AGE = 25", server)
        self.assertIn("_preview_gate", server)
        self.assertIn("HTTP_WORKERS = 12", server)
        self.assertIn("DashboardServer", server)
        self.assertIn("PREVIEW_CACHE_CAP = 8", server)
        self.assertIn("MALLOC_ARENA_MAX=2", (Path(__file__).resolve().parents[1] / "systemd" / "dalewood-home-tab.service").read_text(encoding="utf-8"))
        self.assertIn("watchingLive", js)
        self.assertIn('camQuality: "hd"', js)
        self.assertIn('data-quality="light"', js)
        self.assertIn('data-quality="med"', js)
        self.assertIn('data-quality="hd"', js)
        self.assertIn("/stream?profile=", js)
        self.assertIn("releaseStream", js)
        self.assertIn("full=1", js)
        self.assertIn(".cg{", css.replace(" ", ""))
        self.assertIn("zoom", js)
        self.assertIn("setPointerCapture", js)
        self.assertIn("denyFullscreen", js)
        self.assertNotIn("node.requestFullscreen", js)
        self.assertNotIn('allow="fullscreen"', js)
        cam_js = (Path(__file__).resolve().parents[1] / "camera" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn(".requestFullscreen()", cam_js)
        self.assertIn("nofullscreen", cam_js)
        self.assertIn("z-index:40020", (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "app.css").read_text(encoding="utf-8").replace(" ", ""))
        self.assertIn("Update now", js)
        install = (Path(__file__).resolve().parents[1] / "install.sh").read_text(encoding="utf-8")
        self.assertIn("dalewood-update.service", install)
        self.assertIn("start --no-block dalewood-update.service", install)
        updater = (Path(__file__).resolve().parents[1] / "scripts" / "apply-update.sh").read_text(encoding="utf-8")
        self.assertNotIn("config.json", updater)
        self.assertIn("dalewood-home-tab update", updater)
        self.assertIn("scroll-down", (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "index.html").read_text(encoding="utf-8"))


class SelectorTests(unittest.TestCase):
    def test_menu_tab_is_styled_by_its_id(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
        css = (root / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        self.assertIn('id="handle"', html)
        self.assertIn("#handle", css)
        self.assertIn("#handle i", css)

    def test_unknown_timezone_does_not_crash(self):
        zone = weather.local_zone("Not/AZone")
        self.assertIsNotNone(zone)
        parsed = weather.parse_open_meteo({"current": {}, "hourly": {}, "daily": {}}, "Not/AZone")
        self.assertEqual(parsed["hourly"], [])


class ConfigTests(unittest.TestCase):
    def test_file_is_private_and_blank_password_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            store = Store(path)
            saved = store.save({"cameras": [{"name": "Yard", "host": "192.168.1.80", "password": "not-a-real-password", "username": "admin"}]})
            mode = stat.S_IMODE(path.stat().st_mode)
            self.assertEqual(mode, 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            again = store.save({"cameras": [{"name": "Yard", "host": "192.168.1.80", "password": "", "username": "admin"}]})
            self.assertEqual(again["cameras"][0]["password"], "not-a-real-password")
            self.assertEqual(saved["placeName"], "Dalewood Farm")
            text = path.read_text()
            self.assertNotIn("sk_live", text)
            defaults = default_config()
            self.assertEqual(defaults["cameras"][0]["host"], "192.168.1.80")
            self.assertEqual(defaults["cameras"][1]["host"], "192.168.1.81")
            self.assertEqual(defaults["cameras"][2]["host"], "192.168.1.82")
            self.assertFalse(defaults["ecowitt"]["apiKey"])


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = Path(cls.tmp.name) / "config.json"
        server_mod._store = Store(path)
        server_mod._history_path = Path(cls.tmp.name) / "history.json"
        server_mod._photo_cache = Path(cls.tmp.name) / "photos"
        server_mod.maptiles.set_cache_dir(Path(cls.tmp.name) / "map-tiles")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as res:
            return res.status, res.read()

    def test_demo_weather_and_nav_hides_secrets(self):
        server_mod._store.save({"ecowitt": {"apiKey": "should-not-appear-in-nav", "applicationKey": "app", "mac": "001122334455"}})
        status, body = self.get("/api/weather?demo=1")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["temp"], 4.2)
        self.assertEqual(data["condition"], "Light rain")
        status, body = self.get("/api/nav")
        text = body.decode()
        self.assertNotIn("should-not-appear", text)
        self.assertNotIn("apiKey", text)
        self.assertIn("#home", text)
        status, page = self.get("/")
        self.assertIn(b"Dalewood Farm", page)
        status, birds_body = self.get("/api/birds?demo=1")
        self.assertEqual(json.loads(birds_body)["birds"][0]["name"], "Robin")
        server_mod._store.save({"display": {"screensaverMinutes": 0, "screenOffMinutes": 0, "keepAwake": {"cameras": False, "home": True}}})
        nav = json.loads(self.get("/api/nav")[1])
        self.assertEqual(nav["screensaverMinutes"], 0)
        self.assertEqual(nav["screenOffMinutes"], 0)
        self.assertFalse(nav["keepAwake"]["cameras"])
        self.assertTrue(nav["keepAwake"]["eufy"])
        self.assertTrue(nav["keepAwake"]["home"])
        self.assertFalse(nav["features"]["spotify"])
        self.assertFalse(nav["features"]["eufy"])
        blank = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/system/blank", data=b"{}", method="POST")
        with urllib.request.urlopen(blank, timeout=5) as res:
            blanked = json.loads(res.read())
        self.assertTrue(blanked["ok"])
        self.assertFalse(blanked["backlight"])
        self.assertTrue(server_mod._screen["idle_off"])
        wake = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/system/wake", data=b"{}", method="POST")
        with urllib.request.urlopen(wake, timeout=5) as res:
            self.assertEqual(res.status, 200)
        self.assertFalse(server_mod._screen["idle_off"])

    def test_version_endpoint_and_detached_update(self):
        os.environ["DALEWOOD_VERSION_FIXTURE"] = "1.0.19"
        try:
            status, body = self.get("/api/system/version")
            self.assertEqual(status, 200)
            data = json.loads(body)
            self.assertEqual(data["current"], "1.0.18")
            self.assertEqual(data["state"], "update-available")
            os.environ["DALEWOOD_VERSION_FIXTURE"] = "1.0.18"
            data = json.loads(self.get("/api/system/version")[1])
            self.assertEqual(data["state"], "up-to-date")
            os.environ["DALEWOOD_VERSION_FIXTURE"] = "nope"
            data = json.loads(self.get("/api/system/version")[1])
            self.assertEqual(data["state"], "unknown")
        finally:
            os.environ.pop("DALEWOOD_VERSION_FIXTURE", None)
        with tempfile.TemporaryDirectory() as tmp:
            flag = Path(tmp) / "started"
            os.environ["DALEWOOD_UPDATE_FAKE"] = str(flag)
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/system/update",
                    data=b"{}",
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as res:
                    payload = json.loads(res.read())
                self.assertTrue(payload["ok"])
                self.assertIn("reload", payload["message"])
                self.assertEqual(flag.read_text(encoding="utf-8"), "started")
            finally:
                os.environ.pop("DALEWOOD_UPDATE_FAKE", None)


class BirdyAndGatewayTests(unittest.TestCase):
    def test_birdy_today_is_newest_first(self):
        payload = [
            {"commonName": "Robin", "scientificName": "Erithacus rubecula", "time": "14:52:01", "confidence": 0.96},
            {"commonName": "Blue Tit", "scientificName": "Cyanistes caeruleus", "time": "14:37:10", "confidence": 0.8},
        ]
        rows, today = birds.parse_any(payload)
        self.assertEqual(rows[0]["name"], "Robin")
        self.assertEqual(rows[0]["time"], "14:52")
        self.assertEqual(rows[0]["confidence"], 96)
        self.assertEqual(rows[1]["name"], "Blue Tit")
        self.assertEqual(today, 2)
        urls = birds.candidate_urls("http://birdnetpi1.local:3001/")
        self.assertTrue(urls[0].endswith("/api/detections/today"))

    def test_arp_finds_the_station_mac(self):
        text = "192.168.1.50 dev eth0 lladdr aa:bb:cc:dd:ee:ff REACHABLE\n192.168.1.80 dev eth0 lladdr 11:22:33:44:55:66 STALE\n"
        self.assertEqual(discover.parse_arp(text, "aa-bb-cc-dd-ee-ff"), "192.168.1.50")
        self.assertEqual(discover.parse_arp(text, "00:00:00:00:00:00"), "")

    def test_lan_scan_accepts_ipv4_only(self):
        from unittest.mock import patch

        ula = "fd12:3456:789a::1"
        link = "fe80::1"
        loop6 = "::1"
        lan = "192.168.1.50"
        for ip in (ula, link, loop6, "fe80::1%eth0"):
            self.assertFalse(discover.is_private(ip), ip)
            self.assertFalse(discover._probe_ok(ip), ip)
            self.assertEqual(discover.hosts_on_same_lan(ip), [], ip)
        self.assertTrue(discover.is_private(lan))
        self.assertTrue(discover._probe_ok(lan))
        self.assertTrue(discover._probe_ok("127.0.0.1"))
        hosts = discover.hosts_on_same_lan(lan)
        self.assertEqual(len(hosts), 253)
        self.assertNotIn(lan, hosts)
        self.assertIn("192.168.1.1", hosts)
        self.assertLessEqual(len(hosts) + 1, 512)

        class FakeHost:
            stdout = f"{ula} {link} {loop6} {lan} 8.8.8.8\n"

        with patch.object(discover.subprocess, "run", return_value=FakeHost()):
            found = discover.local_addresses()
        self.assertEqual(found, [lan])
        self.assertNotIn(ula, found)
        self.assertNotIn(link, found)
        self.assertNotIn(loop6, found)

    def test_gateway_probe_accepts_livedata(self):
        class GatewayHandler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                if self.path.startswith("/get_livedata_info"):
                    body = b'{"common_list":[{"id":"0x02","val":"4.2","unit":"C"}]}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_error(404)

            def log_message(self, fmt, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), GatewayHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            self.assertTrue(discover.probe_gateway("127.0.0.1", timeout=1, port=port))
            self.assertFalse(discover.probe_gateway("8.8.8.8", timeout=0.2))
        finally:
            server.shutdown()

    def test_weather_cli_saves_privately_and_does_not_print_the_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = cli_main([
                    "set", "weather",
                    "--api-key", "example-api-key",
                    "--mac", "aabbccddeeff",
                    "--app-key", "example-app-key",
                    "--config", str(path),
                    "--no-restart",
                ])
            self.assertEqual(code, 0)
            self.assertNotIn("example-api-key", stdout.getvalue())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["ecowitt"]["apiKey"], "example-api-key")
            self.assertEqual(saved["ecowitt"]["mac"], "AA:BB:CC:DD:EE:FF")
            self.assertEqual(saved["ecowitt"]["applicationKey"], "example-app-key")
            self.assertEqual(saved["placeName"], "Dalewood Farm")

    def test_photo_and_spotify_cli_keep_other_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                '{"placeName": "Dalewood Farm", "ecowitt": {"apiKey": "example-api-key"}, '
                '"drive": {"apiKey": "drive-key-stays"}, "spotify": {"clientSecret": "secret-stays"}}\n',
                encoding="utf-8",
            )
            os.chmod(path, 0o600)
            stdout = io.StringIO()
            link = "https://drive.google.com/drive/folders/1AbCdefGHIjklMNOP?usp=sharing"
            with contextlib.redirect_stdout(stdout):
                code = cli_main(["set", "photos", "--drive-url", link, "--config", str(path), "--no-restart"])
            self.assertEqual(code, 0)
            self.assertNotIn("1AbCdefGHIjklMNOP", stdout.getvalue())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["drive"]["folder"], "https://drive.google.com/drive/folders/1AbCdefGHIjklMNOP")
            self.assertEqual(saved["drive"]["apiKey"], "drive-key-stays")
            self.assertEqual(saved["ecowitt"]["apiKey"], "example-api-key")
            self.assertEqual(saved["placeName"], "Dalewood Farm")
            with contextlib.redirect_stdout(io.StringIO()):
                code = cli_main([
                    "set", "photos", "--drive-url", "1AbCdefGHIjklMNOP",
                    "--config", str(path), "--no-restart",
                ])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["drive"]["folder"], "https://drive.google.com/drive/folders/1AbCdefGHIjklMNOP")
            with self.assertRaises(SystemExit):
                cli_main(["set", "photos", "--drive-url", "not a link", "--config", str(path), "--no-restart"])
            spot_out = io.StringIO()
            with contextlib.redirect_stdout(spot_out):
                code = cli_main([
                    "set", "spotify", "--client-id", "0123456789abcdef0123456789abcdef",
                    "--config", str(path), "--no-restart",
                ])
            self.assertEqual(code, 0)
            self.assertNotIn("0123456789abcdef", spot_out.getvalue())
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["spotify"]["clientId"], "0123456789abcdef0123456789abcdef")
            self.assertEqual(saved["spotify"]["clientSecret"], "secret-stays")
            self.assertEqual(saved["drive"]["folder"], "https://drive.google.com/drive/folders/1AbCdefGHIjklMNOP")
            with self.assertRaises(SystemExit):
                cli_main(["set", "spotify", "--client-id", "too short", "--config", str(path), "--no-restart"])

    def test_a_saved_gateway_is_not_scanned(self):
        import inspect

        self.assertLessEqual(discover.MAX_WORKERS, 16)
        body = inspect.getsource(server_mod._load_weather)
        self.assertNotIn("find_gateway", body)
        self.assertNotIn("scan_lan", body)
        self.assertIn("nosave=1", (Path(__file__).resolve().parents[1] / "dashboard" / "server.py").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "config.json")
            store.save({"ecowitt": {"gatewayIp": "192.168.1.50"}})
            server_mod._store = store
            called = []
            original = discover.find_gateway

            def boom(*_args, **_kwargs):
                called.append(True)
                return "10.1.1.1"

            discover.find_gateway = boom
            os.environ["DALEWOOD_DISCOVER_NOW"] = "1"
            try:
                server_mod._discover_once()
            finally:
                discover.find_gateway = original
                os.environ.pop("DALEWOOD_DISCOVER_NOW", None)
            self.assertEqual(called, [])

    def test_version_check_compares_numbers(self):
        from dashboard import versioncheck
        self.assertEqual(versioncheck.parse_version("1.0.0"), (1, 0, 0))
        self.assertIsNone(versioncheck.parse_version("not-a-version"))
        self.assertEqual(versioncheck.version_state("1.0.0", "1.0.0"), "up-to-date")
        self.assertEqual(versioncheck.version_state("1.0.0", "1.0.1"), "update-available")
        self.assertEqual(versioncheck.version_state("1.2", "1.2.0"), "up-to-date")
        self.assertEqual(versioncheck.version_state("1.0.0", ""), "unknown")
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(versioncheck.read_local_version(root), "1.0.18")

    def test_screen_timeout_defaults(self):
        display = default_config()["display"]
        self.assertFalse(default_config()["features"]["spotify"])
        self.assertFalse(default_config()["features"]["eufy"])
        self.assertEqual(display["screensaverMinutes"], 2)
        self.assertEqual(display["slideSeconds"], 180)
        self.assertEqual(display["screenOffDayMinutes"], 30)
        self.assertEqual(display["screenOffNightMinutes"], 5)
        self.assertTrue(display["keepAwake"]["cameras"])
        self.assertTrue(display["keepAwake"]["eufy"])
        self.assertNotIn("home", display["keepAwake"])
        from datetime import datetime
        self.assertEqual(server_mod.idle_settings({}, datetime(2026, 12, 27, 15, 0))["screenOffMinutes"], 30)
        self.assertEqual(server_mod.idle_settings({}, datetime(2026, 12, 27, 22, 0))["screenOffMinutes"], 5)
        self.assertEqual(server_mod.idle_settings({"screensaverMinutes": 0})["screensaverMinutes"], 0)
        self.assertEqual(hostops.clamp_brightness(0), 5)
        self.assertEqual(hostops.clamp_brightness(0, allow_off=True), 0)
        self.assertEqual(hostops.clamp_brightness(140, allow_off=True), 100)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"display": {"screensaverMinutes": 5, "brightness": 70}}\n', encoding="utf-8")
            loaded = Store(path).snapshot()
            self.assertEqual(loaded["display"]["screensaverMinutes"], 5)
            self.assertEqual(loaded["display"]["screenOffDayMinutes"], 30)
            self.assertEqual(loaded["display"]["screenOffNightMinutes"], 5)
            self.assertEqual(loaded["display"]["slideSeconds"], 180)
            self.assertTrue(loaded["display"]["keepAwake"]["cameras"])
            self.assertTrue(loaded["display"]["keepAwake"]["eufy"])
            self.assertFalse(loaded["features"]["spotify"])
            self.assertFalse(loaded["features"]["eufy"])
        js = (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        html = (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("powerblank", html)
        self.assertIn("swallowUntil", js)
        self.assertIn("keep-cameras", js)
        self.assertIn("state.screenOff", js)
        self.assertIn("touchstart", js)
        self.assertIn("mousedown", js)
        self.assertIn("syncBlankFromServer", js)
        self.assertIn("pc.close()", js)
        self.assertIn("oniceconnectionstatechange", js)
        self.assertIn("framesDecoded", js)
        self.assertIn("PLAYER_STALL_MS = 10000", js)
        self.assertIn("PLAYER_DISCONNECT_GRACE_MS = 4000", js)
        cam_js = (Path(__file__).resolve().parents[1] / "camera" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("iceconnectionstatechange", cam_js)
        self.assertIn("framesDecoded", cam_js)
        self.assertIn("srcObject = null", cam_js)

    def test_screensaver_pictures_are_shrunk(self):
        from dashboard import images

        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed in this check")
        big = io.BytesIO()
        Image.new("RGB", (4000, 3000), (20, 40, 60)).save(big, "JPEG", quality=90)
        small = images.shrink_jpeg(big.getvalue(), max_w=1280, max_h=800, quality=80)
        self.assertLess(len(small), len(big.getvalue()))
        opened = Image.open(io.BytesIO(small))
        self.assertLessEqual(opened.size[0], 1280)
        self.assertLessEqual(opened.size[1], 800)


class ScreenWakeTests(unittest.TestCase):
    def test_input_helpers_degrade_without_devices(self):
        missing = Path("/no/such/dalewood-input")
        self.assertEqual(hostops.input_event_paths(missing), [])
        self.assertEqual(hostops.open_input_devices(missing), [])
        hostops.close_input_devices([])
        self.assertFalse(hostops.drain_input_devices([]))

    def test_health_reports_blank_and_wake(self):
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "config.json"
        previous = getattr(server_mod, "_store", None)
        server_mod._store = Store(path)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            blank = urllib.request.Request(f"http://127.0.0.1:{port}/api/system/blank", data=b"{}", method="POST")
            with urllib.request.urlopen(blank, timeout=5) as res:
                self.assertEqual(res.status, 200)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as res:
                health = json.loads(res.read())
            self.assertTrue(health["screenOff"])
            wake = urllib.request.Request(f"http://127.0.0.1:{port}/api/system/wake", data=b"{}", method="POST")
            with urllib.request.urlopen(wake, timeout=5) as res:
                self.assertEqual(res.status, 200)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as res:
                health = json.loads(res.read())
            self.assertFalse(health["screenOff"])
        finally:
            httpd.shutdown()
            tmp.cleanup()
            if previous is not None:
                server_mod._store = previous
            server_mod._screen["idle_off"] = False
            server_mod._screen["forced_off"] = False

    def test_touch_on_an_input_node_wakes_the_blanked_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            fifo = Path(tmp) / "event0"
            os.mkfifo(fifo)
            previous = os.environ.get("DALEWOOD_INPUT_DIR")
            os.environ["DALEWOOD_INPUT_DIR"] = tmp
            server_mod._screen["idle_off"] = True
            server_mod._screen["forced_off"] = False
            server_mod._wake_watch = True
            worker = threading.Thread(target=server_mod._input_wake_loop, daemon=True)
            worker.start()
            writer = None
            try:
                deadline = time.time() + 2
                while time.time() < deadline:
                    try:
                        writer = os.open(str(fifo), os.O_WRONLY | os.O_NONBLOCK)
                        break
                    except OSError:
                        time.sleep(0.05)
                self.assertIsNotNone(writer)
                time.sleep(0.15)
                os.write(writer, b"\0" * 24)
                deadline = time.time() + 2
                while time.time() < deadline and server_mod._screen["idle_off"]:
                    time.sleep(0.05)
                self.assertFalse(server_mod._screen["idle_off"])
            finally:
                server_mod._wake_watch = False
                server_mod._screen["idle_off"] = False
                server_mod._screen["forced_off"] = False
                server_mod._wake_watch = True
                if writer is not None:
                    os.close(writer)
                if previous is None:
                    os.environ.pop("DALEWOOD_INPUT_DIR", None)
                else:
                    os.environ["DALEWOOD_INPUT_DIR"] = previous


class PreviewTests(unittest.TestCase):
    def test_snapshot_is_used_before_go2rtc(self):
        calls = []

        def fake(url, timeout):
            calls.append((url, timeout))
            if "snapshot" in url:
                return b"\xff\xd8camera"
            return b""

        original = server_mod._jpeg_from
        server_mod._jpeg_from = fake
        try:
            data = server_mod._fetch_still("yard cam")
        finally:
            server_mod._jpeg_from = original
        self.assertEqual(data, b"\xff\xd8camera")
        self.assertEqual(len(calls), 1)
        self.assertIn("/api/cameras/yard%20cam/snapshot?profile=sub&nosave=1", calls[0][0])

    def test_go2rtc_is_only_a_fallback(self):
        calls = []

        def fake(url, timeout):
            calls.append(url)
            if "frame.jpeg" in url:
                return b"\xff\xd8frame"
            return b""

        original = server_mod._jpeg_from
        server_mod._jpeg_from = fake
        try:
            data = server_mod._fetch_still("yard")
        finally:
            server_mod._jpeg_from = original
        self.assertEqual(data, b"\xff\xd8frame")
        self.assertEqual(len(calls), 2)
        self.assertIn("snapshot?profile=sub&nosave=1", calls[0])
        self.assertIn("frame.jpeg", calls[1])
        self.assertIn("cam_yard_sub", calls[1])

    def test_home_preview_is_shrunk_to_about_800_wide(self):
        import io

        from PIL import Image

        from dashboard import images

        buf = io.BytesIO()
        Image.new("RGB", (1920, 1080), (28, 74, 42)).save(buf, "JPEG", quality=90)
        out = images.shrink_jpeg(buf.getvalue(), max_w=800, max_h=450, quality=84)
        picture = Image.open(io.BytesIO(out))
        self.assertEqual(picture.size, (800, 450))
        self.assertGreater(len(out), 1000)
        self.assertLess(len(out), len(buf.getvalue()))

    def test_preview_cache_drops_the_oldest_camera(self):
        original_fetch = server_mod._fetch_still
        original_previews = dict(server_mod._previews)
        server_mod._previews.clear()
        server_mod._fetch_still = lambda cam_id, profile="sub": b"\xff\xd8" + cam_id.encode()
        try:
            for index in range(server_mod.PREVIEW_CACHE_CAP + 3):
                shot = server_mod._preview_still(f"cam{index}", force=True)
                self.assertTrue(shot["ok"])
            self.assertLessEqual(len(server_mod._previews), server_mod.PREVIEW_CACHE_CAP)
            self.assertNotIn("cam0", server_mod._previews)
            self.assertIn(f"cam{server_mod.PREVIEW_CACHE_CAP + 2}", server_mod._previews)
        finally:
            server_mod._fetch_still = original_fetch
            server_mod._previews.clear()
            server_mod._previews.update(original_previews)

    def test_repeated_shrink_does_not_climb_without_bound(self):
        import io

        from PIL import Image

        from dashboard import images

        buf = io.BytesIO()
        Image.new("RGB", (2560, 1440), (40, 90, 50)).save(buf, "JPEG", quality=88)
        raw = buf.getvalue()

        def rss_kb() -> int:
            with open("/proc/self/status", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1])
            return 0

        images.shrink_jpeg(raw, max_w=800, max_h=450, quality=84)
        before = rss_kb()
        for _ in range(24):
            out = images.shrink_jpeg(raw, max_w=1280, max_h=720, quality=80)
            self.assertGreater(len(out), 1000)
            self.assertLess(len(out), len(raw))
        after = rss_kb()
        self.assertLess(after - before, 20_000)

    def test_proxied_camera_snapshot_is_shrunk_unless_full(self):
        import io
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (1920, 1080), (20, 80, 40)).save(buf, "JPEG", quality=90)
        raw = buf.getvalue()

        class Cam(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        cam = ThreadingHTTPServer(("127.0.0.1", 0), Cam)
        thread = threading.Thread(target=cam.serve_forever, daemon=True)
        thread.start()
        original = server_mod.CAMERA_ORIGIN
        server_mod.CAMERA_ORIGIN = f"http://127.0.0.1:{cam.server_address[1]}"
        httpd = server_mod.DashboardServer(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        serve = threading.Thread(target=httpd.serve_forever, daemon=True)
        serve.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/cam/api/cameras/yard/snapshot?profile=main", timeout=8) as res:
                shrunk = res.read()
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/cam/api/cameras/yard/snapshot?profile=main&full=1", timeout=8) as res:
                full = res.read()
            picture = Image.open(io.BytesIO(shrunk))
            self.assertLessEqual(picture.size[0], 1280)
            self.assertLessEqual(picture.size[1], 720)
            self.assertLess(len(shrunk), len(raw))
            self.assertEqual(full, raw)
        finally:
            server_mod.CAMERA_ORIGIN = original
            httpd.shutdown()
            httpd.server_close()
            cam.shutdown()
            cam.server_close()

    def test_camera_page_uses_shrunk_stills_and_hd_stream(self):
        js = (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        self.assertIn('camQuality: "hd"', js)
        self.assertIn('if (state.camQuality === "hd") return "main";', js)
        self.assertIn('if (state.camQuality === "med") return "med";', js)
        self.assertIn("startPlayer(cam, liveProfile())", js)
        self.assertNotIn('startPlayer(cam, "main")', js)
        self.assertIn("watchingLive()", js)
        self.assertIn("keepStillVisible(video)", js)
        self.assertIn("videoHasPicture(video)", js)
        self.assertIn('data-ptz="0,0,1"', js)
        self.assertIn('data-ptz="0,0,-1"', js)
        self.assertIn("fs-zoom", js)
        self.assertIn("body.cam-expanded .fs-zoom", css)
        self.assertIn("min-height:52px", css.replace(" ", ""))

    def test_birds_fetch_survives_a_dropped_connection(self):
        def boom(*_args, **_kwargs):
            raise ConnectionResetError("Remote end closed connection without response")

        original = birds.urllib.request.urlopen
        birds.urllib.request.urlopen = boom
        try:
            found, today, error = birds.fetch_recent("http://birdnetpi1.local:3001/")
        finally:
            birds.urllib.request.urlopen = original
        self.assertEqual(found, [])
        self.assertIsNone(today)
        self.assertIn("BirdNET", error)


class DashboardServerTests(unittest.TestCase):
    def test_held_connections_cannot_spawn_unbounded_threads(self):
        import socket

        httpd = server_mod.DashboardServer(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        socks = []
        try:
            before = threading.active_count()
            for _ in range(server_mod.HTTP_WORKERS + server_mod.HTTP_QUEUE + 6):
                sock = socket.create_connection(("127.0.0.1", port), timeout=3)
                sock.sendall(b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
                sock.settimeout(0.4)
                try:
                    sock.recv(4096)
                except OSError:
                    pass
                socks.append(sock)
            time.sleep(0.2)
            # Pool threads plus the serve thread. Never one thread per held socket.
            self.assertLessEqual(threading.active_count(), before + server_mod.HTTP_WORKERS + 2)
            self.assertLess(threading.active_count(), before + len(socks))
        finally:
            for sock in socks:
                try:
                    sock.close()
                except OSError:
                    pass
            httpd.shutdown()
            httpd.server_close()


class _BirdyHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self._reply("GET", b"")

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        self._reply("POST", raw)

    def _reply(self, method, raw):
        path = urllib.parse.urlsplit(self.path).path
        self.server.hits.append((method, path, raw))
        if getattr(self.server, "slow_batch", False) and method == "POST":
            time.sleep(0.6)
        status, ctype, body = self.server.reply(method, path, raw)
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


def _birdy_server(reply):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _BirdyHandler)
    server.reply = reply
    server.hits = []
    server.slow_batch = False
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def _posts(server):
    return [json.loads(raw.decode()) for method, path, raw in server.hits if method == "POST" and path == "/api/images/batch"]


def _image_gets(server):
    return [path for method, path, _raw in server.hits if method == "GET" and path.startswith("/api/images/")]


class BirdImageTests(unittest.TestCase):
    def setUp(self):
        birds.clear_image_cache()

    def tearDown(self):
        birds.clear_image_cache()

    def test_batch_json_is_cached_and_only_the_top_species_are_asked(self):
        species = [
            ("Blackbird", "Turdus merula"),
            ("Blue Tit", "Cyanistes caeruleus"),
            ("Wren", "Troglodytes troglodytes"),
            ("Dunnock", "Prunella modularis"),
            ("Chaffinch", "Fringilla coelebs"),
            ("Great Tit", "Parus major"),
            ("Song Thrush", "Turdus philomelos"),
            ("Goldfinch", "Carduelis carduelis"),
            ("Nuthatch", "Sitta europaea"),
            ("Coal Tit", "Periparus ater"),
            ("Long-tailed Tit", "Aegithalos caudatus"),
        ]
        rows = [
            {"commonName": "Robin", "scientificName": "Erithacus rubecula", "confidence": 0.96, "time": "15:01:00", "image": "https://example.test/robin.jpg"},
            {"commonName": "Blackbird", "scientificName": "Turdus merula", "confidence": 0.9, "time": "15:00:00"},
            {"commonName": "Blackbird", "scientificName": "Turdus merula", "confidence": 0.8, "time": "14:59:00"},
        ]
        for name, sci in species[1:]:
            rows.append({"commonName": name, "scientificName": sci, "confidence": 0.7, "time": "14:40:00"})

        def reply(method, path, raw):
            if path == "/api/detections/today":
                return 200, "application/json", json.dumps(rows)
            if method == "POST" and path == "/api/images/batch":
                asked = json.loads(raw.decode())["species"]
                images = {}
                for sci in asked:
                    if sci == "Cyanistes caeruleus":
                        images[sci] = None
                    else:
                        images[sci] = "https://upload.wikimedia.org/wikipedia/commons/" + urllib.parse.quote(sci) + ".jpg"
                return 200, "application/json; charset=utf-8", json.dumps({"images": images, "source": "wikipedia"})
            return 404, "text/plain", "no"

        server = _birdy_server(reply)
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}/"
            found, today, error = birds.fetch_recent(base, timeout=2)
            self.assertEqual(error, "")
            self.assertEqual(today, len(rows))
            self.assertEqual(found[0]["image"], "https://example.test/robin.jpg")
            self.assertEqual(found[1]["image"], "https://upload.wikimedia.org/wikipedia/commons/Turdus%20merula.jpg")
            self.assertEqual(found[2]["image"], found[1]["image"])
            blue = next(bird for bird in found if bird["name"] == "Blue Tit")
            self.assertEqual(blue["image"], "")
            tail = next(bird for bird in found if bird["name"] == "Long-tailed Tit")
            self.assertEqual(tail["image"], "")
            posts = _posts(server)
            self.assertEqual(len(posts), 1)
            self.assertEqual(len(posts[0]["species"]), 10)
            self.assertEqual(posts[0]["species"][0], "Turdus merula")
            self.assertEqual(posts[0]["species"].count("Turdus merula"), 1)
            self.assertNotIn("Erithacus rubecula", posts[0]["species"])
            self.assertNotIn("Aegithalos caudatus", posts[0]["species"])
            self.assertEqual(_image_gets(server), [])
            again, _today, _error = birds.fetch_recent(base, timeout=2)
            posts = _posts(server)
            self.assertEqual(len(posts), 2)
            self.assertEqual(posts[1]["species"], ["Aegithalos caudatus"])
            tail = next(bird for bird in again if bird["name"] == "Long-tailed Tit")
            self.assertTrue(tail["image"].startswith("https://upload.wikimedia.org/"))
            birds.fetch_recent(base, timeout=2)
            self.assertEqual(len(_posts(server)), 2)
        finally:
            server.shutdown()
            server.server_close()

    def test_an_expired_thumbnail_is_asked_again(self):
        found_ttl, miss_ttl = birds._IMAGE_TTL_FOUND, birds._IMAGE_TTL_MISS
        birds._IMAGE_TTL_FOUND = 0.05
        birds._IMAGE_TTL_MISS = 0.05
        rows = [{"commonName": "Wren", "scientificName": "Troglodytes troglodytes", "confidence": 0.8, "time": "14:10:00"}]

        def reply(method, path, raw):
            if path == "/api/detections/today":
                return 200, "application/json", json.dumps(rows)
            if method == "POST":
                return 200, "application/json", json.dumps({"images": {"Troglodytes troglodytes": None}})
            return 404, "text/plain", "no"

        server = _birdy_server(reply)
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}/"
            first, _today, _error = birds.fetch_recent(base, timeout=2)
            self.assertEqual(first[0]["image"], "")
            self.assertEqual(len(_posts(server)), 1)
            birds.fetch_recent(base, timeout=2)
            self.assertEqual(len(_posts(server)), 1)
            time.sleep(0.08)
            birds.fetch_recent(base, timeout=2)
            self.assertEqual(len(_posts(server)), 2)
        finally:
            birds._IMAGE_TTL_FOUND = found_ttl
            birds._IMAGE_TTL_MISS = miss_ttl
            server.shutdown()
            server.server_close()

    def test_get_json_and_image_bytes_when_batch_is_missing(self):
        rows = [
            {"commonName": "Robin", "scientificName": "Erithacus rubecula", "confidence": 0.96, "time": "14:52:00"},
            {"commonName": "Blackbird", "scientificName": "Turdus merula", "confidence": 0.9, "time": "14:40:00"},
            {"commonName": "Dunnock", "scientificName": "Prunella modularis", "confidence": 0.7, "time": "14:20:00"},
        ]

        def reply(method, path, raw):
            if path == "/api/detections/today":
                return 200, "application/json", json.dumps(rows)
            if method == "POST" and path == "/api/images/batch":
                return 404, "application/json", json.dumps({"error": "not found"})
            if method == "GET" and path.startswith("/api/images/"):
                name = urllib.parse.unquote(path.split("/api/images/", 1)[1])
                if name == "Erithacus rubecula":
                    body = {"imageUrl": "https://upload.wikimedia.org/wikipedia/commons/robin.jpg", "source": "wikipedia"}
                    return 200, "application/json; charset=utf-8", json.dumps(body)
                if name == "Turdus merula":
                    return 200, "image/jpeg; charset=binary", b"\xff\xd8\xff"
                return 200, "text/html", "<html>no picture</html>"
            return 404, "text/plain", "no"

        server = _birdy_server(reply)
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}/"
            found, _today, error = birds.fetch_recent(base, timeout=2)
            self.assertEqual(error, "")
            self.assertEqual(found[0]["image"], "https://upload.wikimedia.org/wikipedia/commons/robin.jpg")
            self.assertTrue(found[1]["image"].startswith(base.rstrip("/")))
            self.assertTrue(found[1]["image"].endswith("/api/images/Turdus%20merula"))
            self.assertEqual(found[2]["image"], "")
            self.assertEqual(_image_gets(server), [
                "/api/images/Erithacus%20rubecula",
                "/api/images/Turdus%20merula",
                "/api/images/Prunella%20modularis",
            ])
            birds.fetch_recent(base, timeout=2)
            self.assertEqual(len(_posts(server)), 1)
            self.assertEqual(len(_image_gets(server)), 3)
        finally:
            server.shutdown()
            server.server_close()

    def test_a_slow_batch_is_not_stored_as_a_miss(self):
        timeout = birds._IMAGE_TIMEOUT
        birds._IMAGE_TIMEOUT = 0.25
        rows = [{"commonName": "Robin", "scientificName": "Erithacus rubecula", "confidence": 0.9, "time": "14:52:00"}]

        def reply(method, path, raw):
            if path == "/api/detections/today":
                return 200, "application/json", json.dumps(rows)
            if method == "POST":
                return 200, "application/json", json.dumps({
                    "images": {"Erithacus rubecula": "https://upload.wikimedia.org/wikipedia/commons/robin.jpg"},
                })
            return 200, "application/json", json.dumps({"imageUrl": "https://upload.wikimedia.org/should-not-be-used.jpg"})

        server = _birdy_server(reply)
        server.slow_batch = True
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}/"
            found, _today, _error = birds.fetch_recent(base, timeout=2)
            self.assertEqual(found[0]["image"], "")
            self.assertEqual(_image_gets(server), [])
            server.slow_batch = False
            found, _today, _error = birds.fetch_recent(base, timeout=2)
            self.assertEqual(found[0]["image"], "https://upload.wikimedia.org/wikipedia/commons/robin.jpg")
        finally:
            birds._IMAGE_TIMEOUT = timeout
            server.shutdown()
            server.server_close()

    def test_image_cache_drops_the_oldest_and_can_be_used_from_two_threads(self):
        cap = birds._IMAGE_CACHE_CAP
        birds._IMAGE_CACHE_CAP = 2
        try:
            birds._cache_put("A a", "https://example.test/a.jpg")
            birds._cache_put("B b", "https://example.test/b.jpg")
            birds._cache_put("C c", "https://example.test/c.jpg")
            self.assertIsNone(birds._cache_get("A a"))
            self.assertEqual(birds._cache_get("C c"), "https://example.test/c.jpg")
        finally:
            birds._IMAGE_CACHE_CAP = cap
            birds.clear_image_cache()
        errors = []

        def work(i):
            try:
                for n in range(40):
                    birds._cache_put(f"Species {i} {n}", "https://example.test/x.jpg")
                    birds._cache_get(f"Species {i} {n}")
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=work, args=(i,)) for i in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(2)
        self.assertEqual(errors, [])

    def test_home_card_uses_a_letter_when_the_picture_is_missing(self):
        root = Path(__file__).resolve().parents[1]
        js = (root / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (root / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        overlay_js = (root / "extension" / "overlay.js").read_text(encoding="utf-8")
        overlay_css = (root / "extension" / "overlay.css").read_text(encoding="utf-8")
        self.assertIn("function birdLetter", js)
        self.assertIn("replaceWith(s)", js)
        self.assertNotIn("this.style.display='none'", js)
        self.assertIn("birdHomeBody", js)
        self.assertIn(".hero > .birdmark", css)
        self.assertLess(overlay_js.index("installFingerScroll();"), overlay_js.index("armIdle = function"))
        self.assertIn("window.scrollBy", overlay_js)
        self.assertIn("Math.abs(dy) < 8", overlay_js)
        self.assertIn("dragSuppressClick", overlay_js)
        self.assertIn("scrollingElement", overlay_js)
        self.assertIn("user-select: none", overlay_css)
        self.assertIn("-webkit-user-select: none", overlay_css)
        self.assertIn("user-select: text", overlay_css)
        self.assertIn("[contenteditable]", overlay_css)


if __name__ == "__main__":
    unittest.main()
