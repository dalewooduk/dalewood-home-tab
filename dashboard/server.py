"""The local website the touch screen (and a mouse) talks to.

On the Pi it listens on this machine only. In Docker it can listen on every
interface so a tablet or phone can open it. Keys and passwords stay in the
settings file.
"""

from __future__ import annotations

import gc
import http.client
import json
import mimetypes
import os
import re
import select
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, aircraft_photos, birds, demo, discover, hostops, images, maptiles, photos, radar, spotify_api, versioncheck, weather
from .configstore import Store, config_path_from_env

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
CAMERA_ORIGIN = os.environ.get("DALEWOOD_CAMERAS", "http://127.0.0.1:8787")
GO2RTC_ORIGIN = os.environ.get("DALEWOOD_GO2RTC", "http://127.0.0.1:1984")

_store: Store
_weather = weather.WeatherCache()
_spotify_pending: dict[str, dict] = {}
_pending_lock = threading.Lock()
_history_path: Path
_photo_cache: Path
_frame_cache: dict[str, tuple[float, dict]] = {}
_screen = {"forced_off": False, "idle_off": False, "woken": False, "saved": 80}
_wake_watch = True
_preview_lock = threading.Lock()
_previews: dict[str, dict] = {}
PREVIEW_MAX_AGE = 25
LIVE_PROXY_CONNECT_TIMEOUT = 8
LIVE_PROXY_START_TIMEOUT = 45
PREVIEW_CACHE_CAP = 8
STILL_MAX_W = 800
STILL_MAX_H = 450
PLACEHOLDER_MAX_W = 1280
PLACEHOLDER_MAX_H = 720
SAVER_MAX_W = 1920
SAVER_MAX_H = 1200
HISTORY_CAP = 2200
HISTORY_MAX_AGE = 7 * 24 * 3600
_preview_flight: dict[str, threading.Event] = {}
_preview_gate = threading.BoundedSemaphore(1)
_bird_cache: dict = {"at": 0.0, "payload": None}
_bird_lock = threading.Lock()
_history_cache: dict = {"at": 0.0, "key": "", "payload": None}
_history_lock = threading.Lock()
_health_cache = {"at": 0.0, "cameras": False, "speaker": False}
HTTP_WORKERS = 12
HTTP_QUEUE = 8
PROXY_MAX_BYTES = 4_000_000
FRAME_CACHE_CAP = 16


class DashboardServer(ThreadingHTTPServer):
    """A small pool of request threads. A 1 GB Pi cannot host one thread per socket."""

    daemon_threads = True
    request_queue_size = 16
    allow_reuse_address = True

    def __init__(self, server_address, handler):
        super().__init__(server_address, handler)
        self._pool = ThreadPoolExecutor(max_workers=HTTP_WORKERS, thread_name_prefix="http")
        self._pending = threading.BoundedSemaphore(HTTP_WORKERS + HTTP_QUEUE)

    def process_request(self, request, client_address):
        if not self._pending.acquire(blocking=False):
            try:
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Content-Length: 27\r\n"
                    b"Connection: close\r\n\r\n"
                    b'{"error":"Dashboard busy."}'
                )
            except OSError:
                pass
            self.shutdown_request(request)
            return
        self._pool.submit(self._run_request, request, client_address)

    def _run_request(self, request, client_address):
        try:
            self.process_request_thread(request, client_address)
        finally:
            self._pending.release()

    def handle_error(self, request, client_address):
        err = sys.exc_info()[1]
        if isinstance(err, (BrokenPipeError, ConnectionResetError, TimeoutError, socket.timeout)):
            return
        super().handle_error(request, client_address)

    def server_close(self):
        super().server_close()
        self._pool.shutdown(wait=False, cancel_futures=True)


def main() -> None:
    global _store, _history_path, _photo_cache
    path = config_path_from_env()
    _store = Store(path)
    _history_path = path.parent / "weather-history.json"
    _photo_cache = path.parent / "photos"
    maptiles.set_cache_dir(path.parent / "map-tiles")
    port = int(os.environ.get("DALEWOOD_PORT", "8090"))
    host = hostops.listen_host()
    try:
        threading.stack_size(1024 * 1024)
    except (ValueError, RuntimeError):
        pass
    _restore_on_boot()
    threading.Thread(target=_camera_sync_loop, name="camera-sync", daemon=True).start()
    if hostops.pi_hardware():
        threading.Thread(target=_schedule_loop, name="screen-schedule", daemon=True).start()
        threading.Thread(target=_input_wake_loop, name="input-wake", daemon=True).start()
    threading.Thread(target=_sample_loop, name="weather-sample", daemon=True).start()
    threading.Thread(target=_trim_loop, name="memory-trim", daemon=True).start()
    if os.environ.get("DALEWOOD_NO_DISCOVER") != "1":
        threading.Thread(target=_discover_once, name="gateway-discover", daemon=True).start()
    server = DashboardServer((host, port), Handler)
    shown = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    print(f"Dalewood Home Tab is ready at http://{shown}:{port}")
    if host in {"0.0.0.0", "::"}:
        print(f"On the network: http://<this-computer>:{port}")
    print(f"Settings file: {path}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
        server.shutdown()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 20

    def log_message(self, fmt: str, *args) -> None:
        # Keep the journal readable. Never log query strings; they can hold codes.
        # Successful GETs are the kiosk heartbeat and would fill the journal.
        if self.command == "GET":
            return
        path = self.path.split("?", 1)[0]
        print(f"{self.command} {path}")

    def do_GET(self):  # noqa: N802
        self._route()

    def do_POST(self):  # noqa: N802
        self._route()

    def do_PUT(self):  # noqa: N802
        self._route()

    def do_DELETE(self):  # noqa: N802
        self._route()

    def _route(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        try:
            if path.startswith("/cam/"):
                self._proxy_camera()
                return
            if path in ("/", "/index.html"):
                self._file(STATIC / "index.html")
                return
            if path == "/keyboard.js":
                self._file(ROOT / "extension" / "keyboard.js")
                return
            if path.startswith("/media/local/"):
                self._local_photo(urllib.parse.unquote(path[len("/media/local/") :]))
                return
            if path.startswith("/media/sized/drive/"):
                self._drive_photo(urllib.parse.unquote(path[len("/media/sized/drive/") :].split("?")[0]))
                return
            if path == "/media/aircraft":
                self._aircraft_photo(query)
                return
            if path == "/media/map-tile":
                self._map_tile(query)
                return
            if path.startswith("/api/cameras/preview/"):
                self._camera_preview(urllib.parse.unquote(path[len("/api/cameras/preview/") :].split("?")[0]), query)
                return
            if path == "/api/birdy/search":
                self._birdy_search(query)
                return
            if path == "/api/birdy/clip":
                self._birdy_clip(query)
                return
            if path.startswith(("/assets/", "/fonts/", "/demo/", "/icons/")) or path in (
                "/app.css",
                "/app.js",
                "/favicon.svg",
                "/manifest.json",
                "/manifest.webmanifest",
            ):
                if path == "/manifest.webmanifest":
                    self._file(STATIC / "manifest.json")
                    return
                self._static(path)
                return
            routes = {
                "/api/health": self._health,
                "/api/nav": self._nav,
                "/api/config": self._config,
                "/api/weather": self._weather_route,
                "/api/weather/history": self._weather_history_route,
                "/api/radar": self._radar_route,
                "/api/radar/photo-meta": self._radar_photo_meta,
                "/api/birds": self._birds_route,
                "/api/birdy/search": self._birdy_search,
                "/api/spotify/now": self._spotify_now,
                "/api/spotify/login": self._spotify_login,
                "/api/spotify/callback": self._spotify_callback,
                "/api/spotify/command": self._spotify_command,
                "/api/spotify/logout": self._spotify_logout,
                "/api/photos": self._photos_route,
                "/api/frame-check": self._frame_check,
                "/api/system": self._system,
                "/api/system/brightness": self._brightness,
                "/api/system/wifi": self._wifi,
                "/api/system/wake": self._wake,
                "/api/system/blank": self._blank,
                "/api/system/update": self._update,
                "/api/system/version": self._version,
                "/api/bluetooth": self._bluetooth,
                "/api/bluetooth/scan": self._bluetooth_scan,
                "/api/bluetooth/use": self._bluetooth_use,
            }
            handler = routes.get(path)
            if handler:
                handler(query)
                return
            self._send(404, {"error": "That page is not on the dashboard."})
        except BrokenPipeError:
            return
        except Exception as exc:  # noqa: BLE001 — last resort so the screen shows a sentence
            self._send(500, {"error": _plain(exc)})

    # ----- helpers -----

    def _demo(self, query: dict) -> bool:
        return (query.get("demo") or ["0"])[0] == "1"

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > 1_000_000:
            raise ValueError("That was too much to save.")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Settings must be a JSON object.")
        return data

    def _send(self, status: int, payload, *, cors: bool = False, content_type: str = "application/json") -> None:
        if not isinstance(payload, (bytes, bytearray)):
            data = json.dumps(payload).encode()
        else:
            data = bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def _file(self, path: Path, cache: str = "no-cache") -> None:
        if not path.is_file():
            self._send(404, {"error": "Missing file."})
            return
        data = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        elif path.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif path.suffix == ".svg":
            ctype = "image/svg+xml"
        elif path.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif path.suffix in {".json", ".webmanifest"}:
            ctype = "application/manifest+json" if "manifest" in path.name else "application/json"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def _static(self, url_path: str) -> None:
        rel = url_path.lstrip("/")
        if ".." in rel.split("/"):
            self._send(404, {"error": "Missing file."})
            return
        path = (STATIC / rel).resolve()
        if not str(path).startswith(str(STATIC.resolve())):
            self._send(404, {"error": "Missing file."})
            return
        cache = "no-cache" if path.suffix in {".js", ".css", ".html"} else "public, max-age=3600"
        self._file(path, cache=cache)

    # ----- API -----

    def _health(self, query: dict) -> None:
        cameras, speaker = _health_bits()
        self._send(
            200,
            {
                "ok": True,
                "version": __version__,
                "cameras": cameras,
                "speaker": speaker,
                "screenOff": bool(_screen["idle_off"] or _screen["forced_off"]),
            },
        )

    def _nav(self, query: dict) -> None:
        cfg = _store.snapshot()
        port = self.server.server_address[1]
        host_header = (self.headers.get("Host") or "").strip()
        if host_header and hostops.listen_host() not in {"127.0.0.1", "localhost", "::1"}:
            base = "http://" + host_header
        else:
            base = f"http://127.0.0.1:{port}"
        display = cfg.get("display") or {}
        idle = idle_settings(display, _local_now(cfg))
        self._send(
            200,
            {
                "home": base + "/#home",
                "weather": base + "/#weather",
                "cameras": base + "/#cameras",
                "spotify": base + "/#spotify",
                "birds": base + "/#birds",
                "settings": base + "/#settings",
                "bluetooth": base + "/#bluetooth",
                "screensaver": base + "/#screensaver",
                "eufy": cfg.get("eufy", {}).get("url") or "https://mysecurity.eufylife.com",
                "features": _features(cfg),
                "birdUrl": cfg.get("birdnet", {}).get("url") or "",
                "screensaverMinutes": idle["screensaverMinutes"],
                "screenOffMinutes": idle["screenOffMinutes"],
                "screenOffDayMinutes": idle["screenOffDayMinutes"],
                "screenOffNightMinutes": idle["screenOffNightMinutes"],
                "keepAwake": idle["keepAwake"],
                "cursorHideSeconds": int(display.get("cursorHideSeconds") or 4),
            },
            cors=True,
        )

    def _config(self, query: dict) -> None:
        if self.command == "GET":
            self._send(200, _store.snapshot())
            return
        if self.command != "PUT":
            self._send(405, {"error": "Use Save on the settings screen."})
            return
        saved = _store.save(self._body())
        threading.Thread(target=_sync_cameras, args=(saved,), daemon=True).start()
        self._send(200, saved)

    def _weather_route(self, query: dict) -> None:
        cfg = _store.snapshot()
        if self._demo(query):
            payload = demo.weather()
            payload["place"] = cfg.get("placeDetail") or "Cropton"
            self._send(200, payload)
            return
        cached = _weather.get(55)
        if cached:
            self._send(200, cached)
            return
        payload = _weather.put(_load_weather(cfg))
        if payload.get("temp") is not None:
            _append_sample(payload)
        self._send(200, payload)

    def _weather_history_route(self, query: dict) -> None:
        metric = (query.get("metric") or ["temp"])[0]
        span = (query.get("range") or ["24h"])[0]
        if metric not in {"temp", "rain", "wind"}:
            metric = "temp"
        if span not in {"24h", "7d"}:
            span = "24h"
        if self._demo(query):
            self._send(200, demo.weather_history(metric, span))
            return
        self._send(200, _load_weather_history(metric, span))

    def _radar_route(self, query: dict) -> None:
        cfg = _store.snapshot()
        lat = float(cfg.get("latitude") or radar.DEFAULT_LAT)
        lon = float(cfg.get("longitude") or radar.DEFAULT_LON)
        if self._demo(query):
            self._send(200, demo.radar())
            return
        radius_nm = radar.RADIUS_NM
        raw_range = (query.get("range") or [""])[0]
        if raw_range:
            try:
                radius_nm = radar.miles_to_nm(maptiles.clamp_range(float(raw_range)))
            except (TypeError, ValueError):
                radius_nm = radar.RADIUS_NM
        self._send(200, radar.snapshot(lat, lon, radius_nm=radius_nm))

    def _radar_photo_args(self, query: dict) -> tuple[str, str, str, bool]:
        hex_id = (query.get("hex") or [""])[0]
        registration = (query.get("reg") or [""])[0]
        icao_type = (query.get("type") or [""])[0]
        military = (query.get("mil") or [""])[0] in {"1", "true", "yes"}
        return hex_id, registration, icao_type, military

    def _radar_photo_meta(self, query: dict) -> None:
        hex_id, registration, icao_type, military = self._radar_photo_args(query)
        meta = aircraft_photos.lookup(hex_id, registration, icao_type, military)
        payload = {
            "ok": bool(meta.get("ok")),
            "source": meta.get("source") or "svg",
            "photographer": meta.get("photographer") or "",
            "credit": meta.get("credit") or "",
            "kind": meta.get("kind") or "svg",
            "typeName": meta.get("typeName") or "",
            "url": aircraft_photos.local_photo_url(hex_id, registration, icao_type, military),
        }
        self._send(200, payload)

    def _aircraft_photo(self, query: dict) -> None:
        hex_id, registration, icao_type, military = self._radar_photo_args(query)
        data, _meta = aircraft_photos.thumbnail(hex_id, registration, icao_type, military)
        if not data:
            self._send(404, {"error": "No aircraft photo."})
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=180")
        self.end_headers()
        self.wfile.write(data)

    def _map_tile(self, query: dict) -> None:
        try:
            z = int((query.get("z") or ["0"])[0])
            x = int((query.get("x") or ["-1"])[0])
            y = int((query.get("y") or ["-1"])[0])
        except (TypeError, ValueError):
            self._send(400, {"error": "Bad map tile."})
            return
        if not maptiles.valid_tile(z, x, y):
            self._send(400, {"error": "Bad map tile."})
            return
        data = maptiles.fetch_tile(z, x, y)
        if not data:
            self._send(503, {"error": "Map tiles are offline.", "fallback": True})
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=86400")
        self.end_headers()
        self.wfile.write(data)

    def _birds_route(self, query: dict) -> None:
        if self._demo(query):
            self._send(200, demo.birds())
            return
        now = time.time()
        cached = _bird_cache.get("payload")
        if cached and now - float(_bird_cache.get("at") or 0) < 45:
            self._send(200, cached)
            return
        if not _bird_lock.acquire(blocking=False):
            self._send(200, cached or {"ok": False, "birds": [], "notifications": [], "today": None, "error": ""})
            return
        try:
            cfg = _store.snapshot()
            url = (cfg.get("birdnet") or {}).get("url") or ""
            found, today, error = birds.fetch_recent(url)
            notes = birds.fetch_notifications(url)
            if not notes:
                notes = [
                    {
                        "name": bird.get("name"),
                        "scientificName": bird.get("scientificName") or "",
                        "confidence": bird.get("confidence"),
                        "time": bird.get("time"),
                        "kind": "heard",
                        "title": (bird.get("name") or "Bird") + " heard",
                        "body": bird.get("place") or "",
                        "image": bird.get("image") or "",
                    }
                    for bird in found
                ]
            else:
                by_sci = {str(bird.get("scientificName") or ""): bird for bird in found}
                by_name = {str(bird.get("name") or ""): bird for bird in found}
                for note in notes:
                    match = by_sci.get(str(note.get("scientificName") or "")) or by_name.get(str(note.get("name") or ""))
                    if match:
                        if note.get("confidence") is None:
                            note["confidence"] = match.get("confidence")
                        if not note.get("image"):
                            note["image"] = match.get("image") or ""
            payload = {"ok": bool(found or notes), "birds": found, "notifications": notes, "today": today, "error": error}
            _bird_cache["at"] = time.time()
            _bird_cache["payload"] = payload
            self._send(200, payload)
        finally:
            _bird_lock.release()

    def _birdy_search(self, query: dict) -> None:
        q = birds.normalize_query((query.get("q") or [""])[0])
        if self._demo(query):
            self._send(200, demo.birdy_search(q))
            return
        cfg = _store.snapshot()
        url = (cfg.get("birdnet") or {}).get("url") or ""
        payload = birds.search(url, q)
        payload["results"] = [_public_bird_media(row) for row in payload.get("results") or []]
        self._send(200, payload)

    def _birdy_clip(self, query: dict) -> None:
        file_name = (query.get("file") or [""])[0]
        clip_id = (query.get("id") or [""])[0]
        cfg = _store.snapshot()
        origin = birds.origin_of((cfg.get("birdnet") or {}).get("url") or "")
        target = birds.clip_url(origin, file_name, clip_id)
        if not target:
            self._send(400, {"error": "That clip is not available."})
            return
        req = urllib.request.Request(target, headers={"User-Agent": "DalewoodHomeTab/1.0", "Accept": "audio/*,*/*;q=0.8"})
        range_header = self.headers.get("Range")
        if range_header:
            req.add_header("Range", range_header)
        try:
            with urllib.request.urlopen(req, timeout=12) as res:
                final = birds.origin_of(res.geturl())
                if final != origin:
                    self._send(502, {"error": "That clip could not be fetched."})
                    return
                body = res.read(6_000_000)
                ctype = res.headers.get("Content-Type") or "audio/mpeg"
                status = getattr(res, "status", 200) or 200
                content_range = res.headers.get("Content-Range") or ""
        except urllib.error.HTTPError as exc:
            self._send(exc.code if exc.code in (404, 416) else 502, {"error": "That clip could not be fetched."})
            return
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            self._send(502, {"error": "That clip could not be fetched."})
            return
        self.send_response(status if status in (200, 206) else 200)
        self.send_header("Content-Type", ctype.split(";", 1)[0].strip() or "audio/mpeg")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, max-age=120")
        if content_range:
            self.send_header("Content-Range", content_range)
        self.end_headers()
        self.wfile.write(body)

    def _camera_preview(self, cam_id: str, query: dict) -> None:
        """One shrunk still for a home thumbnail. Reused for about 25 seconds."""
        if not cam_id or "/" in cam_id or ".." in cam_id:
            self._send(404, {"error": "That camera is not in the list."})
            return
        force = (query.get("fresh") or ["0"])[0] == "1"
        asked = (query.get("profile") or ["sub"])[0]
        profile = "main" if asked in {"main", "med"} else "sub"
        shot = _preview_still(cam_id, force=force, profile=profile)
        if not shot.get("ok") or not shot.get("bytes"):
            self._send(502, {"error": "Camera offline", "offline": True})
            return
        data = shot["bytes"]
        stamp = time.strftime("%H:%M", time.localtime(shot["at"]))
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=20")
        self.send_header("X-Updated", stamp)
        self.end_headers()
        self.wfile.write(data)

    def _spotify_now(self, query: dict) -> None:
        if self._demo(query):
            self._send(200, demo.spotify())
            return
        access = _spotify_access()
        if not access:
            self._send(
                200,
                {
                    "connected": False,
                    "playing": False,
                    "title": "",
                    "artist": "",
                    "album": "",
                    "art": "",
                    "progress": 0,
                    "progressMs": 0,
                    "durationMs": 0,
                    "volume": 50,
                    "device": "",
                    "devices": [],
                    "error": "Sign in to Spotify from Settings to use the buttons. The Pi can still show up as a speaker in the Spotify app.",
                    "demo": False,
                },
            )
            return
        try:
            self._send(200, spotify_api.now_playing(access))
        except PermissionError:
            self._send(200, {"connected": False, "playing": False, "title": "", "artist": "", "error": "Spotify needs you to sign in again.", "devices": [], "demo": False})
        except Exception as exc:  # noqa: BLE001
            self._send(200, {"connected": True, "playing": False, "title": "", "artist": "", "error": _plain(exc), "devices": [], "demo": False})

    def _spotify_login(self, query: dict) -> None:
        cfg = _store.snapshot()
        client_id = (cfg.get("spotify") or {}).get("clientId") or ""
        if not client_id:
            self._redirect("/#settings?spotify=need-id")
            return
        verifier = spotify_api.code_verifier()
        state = spotify_api.code_verifier()[:24]
        port = self.server.server_address[1]
        host_header = (self.headers.get("Host") or "").strip()
        if host_header and hostops.listen_host() not in {"127.0.0.1", "localhost", "::1"}:
            redirect_uri = f"http://{host_header}/api/spotify/callback"
        else:
            redirect_uri = f"http://127.0.0.1:{port}/api/spotify/callback"
        with _pending_lock:
            _spotify_pending[state] = {"verifier": verifier, "redirect": redirect_uri, "at": time.time()}
        url = spotify_api.authorize_url(client_id=client_id, redirect_uri=redirect_uri, verifier=verifier, state=state)
        self._redirect(url)

    def _spotify_callback(self, query: dict) -> None:
        code = (query.get("code") or [""])[0]
        state = (query.get("state") or [""])[0]
        error = (query.get("error") or [""])[0]
        if error or not code:
            self._redirect("/#settings?spotify=cancelled")
            return
        with _pending_lock:
            pending = _spotify_pending.pop(state, None)
        if not pending:
            self._redirect("/#settings?spotify=expired")
            return
        cfg = _store.snapshot()
        spot = cfg.get("spotify") or {}
        try:
            token = spotify_api.exchange_code(
                code=code,
                redirect_uri=pending["redirect"],
                verifier=pending["verifier"],
                client_id=spot.get("clientId") or "",
                client_secret=spot.get("clientSecret") or "",
            )
        except Exception:
            self._redirect("/#settings?spotify=failed")
            return
        _store.update_spotify_tokens(
            refresh=token.get("refresh_token") or "",
            access=token.get("access_token") or "",
            expires_at=int(token.get("expires_at") or 0),
        )
        self._redirect("/#spotify?linked=1")

    def _spotify_command(self, query: dict) -> None:
        if self._demo(query) or (self.headers.get("X-Dalewood-Demo") == "1"):
            self._send(200, {"ok": True, "demo": True})
            return
        body = self._body() if self.command == "POST" else {}
        if self._demo({"demo": ["1"] if body.get("demo") else ["0"]}):
            self._send(200, {"ok": True, "demo": True})
            return
        access = _spotify_access()
        if not access:
            self._send(400, {"error": "Sign in to Spotify from Settings first."})
            return
        try:
            spotify_api.command(access, str(body.get("action") or ""), body.get("value"), str(body.get("deviceId") or ""))
        except Exception as exc:  # noqa: BLE001
            self._send(400, {"error": _plain(exc)})
            return
        self._send(200, {"ok": True})

    def _spotify_logout(self, query: dict) -> None:
        _store.update_spotify_tokens(refresh="", access="", expires_at=0)
        self._send(200, {"ok": True})

    def _photos_route(self, query: dict) -> None:
        if self._demo(query):
            self._send(200, {"photos": demo.photos(), "error": ""})
            return
        cfg = _store.snapshot()
        drive = cfg.get("drive") or {}
        error = ""
        items: list[dict] = []
        folder = drive.get("folder") or ""
        api_key = drive.get("apiKey") or ""
        if folder:
            try:
                ids = photos.list_with_api_key(folder, api_key) if api_key else photos.list_public_folder(folder)
                for ident in ids[:40]:
                    items.append(
                        {
                            "id": ident,
                            "url": "/media/sized/drive/" + urllib.parse.quote(ident),
                            "title": "",
                        }
                    )
            except Exception as exc:  # noqa: BLE001
                error = _plain(exc)
        local_dir = drive.get("localDir") or str(Path.home() / "Pictures" / "Dalewood")
        for path in photos.local_images(local_dir):
            items.append({"id": path.name, "url": "/media/local/" + urllib.parse.quote(path.name), "title": path.stem})
        # Local files are served below only when the name matches. Register route? 
        self._send(200, {"photos": items, "error": error})

    def _frame_check(self, query: dict) -> None:
        url = (query.get("url") or [""])[0]
        self._send(200, _can_frame(url))

    def _system(self, query: dict) -> None:
        if self._demo(query):
            self._send(200, demo.system())
            return
        docker = hostops.docker_mode()
        pi = hostops.pi_hardware()
        level, supported = (None, False) if docker else hostops.brightness_get()
        devices, bt_error = ([], "Bluetooth speakers are set up on the Pi.") if docker else hostops.bluetooth_devices()
        cfg = _store.snapshot()
        wifi = hostops.wifi_status()
        self._send(
            200,
            {
                "wifi": wifi,
                "networks": [] if docker else hostops.wifi_networks(),
                "brightness": level if level is not None else (cfg.get("display") or {}).get("brightness"),
                "brightnessSupported": bool(supported and pi),
                "bluetooth": devices,
                "bluetoothError": bt_error,
                "bluetoothOk": (not bt_error) and pi,
                "speaker": False if docker else hostops.service_active("raspotify"),
                "version": __version__,
                "demo": False,
                "docker": docker,
                "piHardware": pi,
                "updateSupported": pi and not docker,
                "wifiSupported": pi and bool(hostops.which("nmcli")),
                "bluetoothSupported": pi and bool(hostops.which("bluetoothctl")),
            },
        )

    def _brightness(self, query: dict) -> None:
        if hostops.docker_mode():
            self._send(200, {"ok": True, "message": "Brightness is controlled on the Pi touch display.", "supported": False})
            return
        body = self._body()
        try:
            message = hostops.brightness_set(int(body.get("value")))
        except Exception as exc:  # noqa: BLE001
            self._send(400, {"error": _plain(exc)})
            return
        cfg = _store.snapshot()
        display = dict(cfg.get("display") or {})
        display["brightness"] = int(body.get("value"))
        _store.save({"display": display})
        _screen["saved"] = int(body.get("value"))
        self._send(200, {"ok": True, "message": message})

    def _wifi(self, query: dict) -> None:
        if hostops.docker_mode():
            self._send(400, {"error": "Wi-Fi is joined on the Pi. This NAS copy uses the network the NAS is already on."})
            return
        body = self._body()
        try:
            message = hostops.wifi_connect(str(body.get("ssid") or ""), str(body.get("password") or ""))
        except Exception as exc:  # noqa: BLE001
            self._send(400, {"error": _plain(exc)})
            return
        self._send(200, {"ok": True, "message": message})

    def _wake(self, query: dict) -> None:
        _wake_screen()
        self._send(200, {"ok": True})

    def _blank(self, query: dict) -> None:
        worked = _blank_screen()
        self._send(200, {"ok": True, "backlight": worked})

    def _version(self, query: dict) -> None:
        current = versioncheck.read_local_version(ROOT) or __version__
        if self._demo(query):
            self._send(200, {"current": current, "latest": current, "state": "up-to-date", "error": ""})
            return
        latest = ""
        error = ""
        try:
            latest = versioncheck.fetch_remote_version(timeout=6).strip()
        except Exception:
            error = "Could not check for a newer version. The Pi may be offline."
        state = versioncheck.version_state(current, latest)
        self._send(200, {"current": current, "latest": latest, "state": state, "error": error})

    def _update(self, query: dict) -> None:
        if self.command == "GET":
            self._send(200, _update_status())
            return
        if self._demo(query):
            self._send(200, {"ok": True, "message": "This is a preview. On the Pi, Update now downloads the latest dashboard."})
            return
        if hostops.docker_mode():
            self._send(400, {"error": "On the NAS, pull a new Docker image to update. Settings in the config folder are kept."})
            return
        try:
            message = hostops.start_detached_update()
        except Exception as exc:  # noqa: BLE001
            self._send(400, {"error": _plain(exc)})
            return
        self._send(200, {"ok": True, "message": message})

    def _bluetooth(self, query: dict) -> None:
        if self._demo(query):
            payload = demo.system()
            self._send(200, {"devices": payload["bluetooth"], "error": ""})
            return
        if hostops.docker_mode():
            self._send(200, {"devices": [], "error": "Bluetooth speakers are set up on the Pi."})
            return
        devices, error = hostops.bluetooth_devices()
        self._send(200, {"devices": devices, "error": error})

    def _bluetooth_scan(self, query: dict) -> None:
        if self._demo(query):
            payload = demo.system()
            self._send(200, {"devices": payload["bluetooth"], "error": ""})
            return
        if hostops.docker_mode():
            self._send(200, {"devices": [], "error": "Bluetooth speakers are set up on the Pi."})
            return
        devices, error = hostops.bluetooth_scan()
        self._send(200, {"devices": devices, "error": error})

    def _bluetooth_use(self, query: dict) -> None:
        body = self._body()
        if body.get("demo"):
            self._send(200, {"ok": True, "message": "This is a preview. On the Pi it connects the speaker."})
            return
        if hostops.docker_mode():
            self._send(400, {"error": "Bluetooth speakers are set up on the Pi."})
            return
        try:
            message = hostops.bluetooth_use(str(body.get("mac") or ""))
        except Exception as exc:  # noqa: BLE001
            self._send(400, {"error": _plain(exc)})
            return
        self._send(200, {"ok": True, "message": message})

    def _local_photo(self, name: str) -> None:
        if not name or "/" in name or "\\" in name or name.startswith("."):
            self._send(404, {"error": "That picture is not on this Pi."})
            return
        cfg = _store.snapshot()
        directory = Path((cfg.get("drive") or {}).get("localDir") or (Path.home() / "Pictures" / "Dalewood")).expanduser()
        path = (directory / name).resolve()
        if not str(path).startswith(str(directory.resolve())) or not path.is_file():
            self._send(404, {"error": "That picture is not on this Pi."})
            return
        self._jpeg_bytes(images.shrink_jpeg(path.read_bytes(), max_w=SAVER_MAX_W, max_h=SAVER_MAX_H, quality=82))

    def _jpeg_bytes(self, data: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=86400")
        self.end_headers()
        self.wfile.write(data)

    def _drive_photo(self, file_id: str) -> None:
        if not file_id or "/" in file_id or len(file_id) > 80:
            self._send(404, {"error": "That picture is not available."})
            return
        cache = _photo_cache / "drive"
        cache.mkdir(parents=True, exist_ok=True)
        dest = cache / (file_id + ".jpg")
        if dest.is_file() and dest.stat().st_size > 0:
            self._jpeg_bytes(dest.read_bytes())
            return
        url = "https://drive.google.com/thumbnail?id=" + urllib.parse.quote(file_id) + "&sz=w1920"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "DalewoodHomeTab/1.0"})
            with urllib.request.urlopen(req, timeout=12) as res:
                raw = res.read(8_000_000)
        except Exception:
            self._send(502, {"error": "That Drive picture could not be fetched."})
            return
        jpeg = images.shrink_jpeg(raw, max_w=SAVER_MAX_W, max_h=SAVER_MAX_H, quality=82)
        try:
            dest.write_bytes(jpeg)
        except OSError:
            pass
        self._jpeg_bytes(jpeg)

    def _redirect(self, url: str) -> None:
        self.send_response(302)
        self.send_header("Location", url)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _proxy_camera(self) -> None:
        if self.headers.get("Upgrade", "").lower() == "websocket":
            self._proxy_websocket()
            return
        path = urllib.parse.urlsplit(self.path).path
        if path.startswith("/cam/rtc/"):
            self._proxy_camera_stream()
            return
        upstream = CAMERA_ORIGIN.rstrip("/") + self.path[len("/cam") :]
        length = int(self.headers.get("Content-Length") or 0)
        data = self.rfile.read(length) if length else None
        req = urllib.request.Request(upstream, data=data, method=self.command)
        if self.headers.get("Content-Type"):
            req.add_header("Content-Type", self.headers["Content-Type"])
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                body = res.read(PROXY_MAX_BYTES)
                ctype = res.headers.get("Content-Type") or ""
                disp = res.headers.get("Content-Disposition") or ""
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                full = (query.get("full") or ["0"])[0] == "1"
                if (
                    self.command == "GET"
                    and "/snapshot" in urllib.parse.urlsplit(self.path).path
                    and not full
                    and "attachment" not in disp.lower()
                    and body[:2] == b"\xff\xd8"
                ):
                    body = images.shrink_jpeg(body, max_w=PLACEHOLDER_MAX_W, max_h=PLACEHOLDER_MAX_H, quality=80)
                    ctype = "image/jpeg"
                self.send_response(res.status)
                if ctype:
                    self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
        except urllib.error.HTTPError as exc:
            body = exc.read(PROXY_MAX_BYTES)
            self.send_response(exc.code)
            self.send_header("Content-Type", exc.headers.get("Content-Type") or "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception:
            message = json.dumps({"error": "The camera program is not running yet. It starts with the dashboard."}).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(message)))
            self.end_headers()
            self.wfile.write(message)

    def _clear_socket_timeout(self) -> None:
        try:
            self.connection.settimeout(None)
        except OSError:
            pass

    def _proxy_camera_stream(self) -> None:
        """Pass live go2rtc responses through without buffering the whole body.

        MSE fallbacks such as stream.mp4 and stream.mjpeg stay open for as long
        as the tablet is watching. urllib would wait for the end of the body.
        HD main streams can take several seconds to send the first keyframe, so
        the handler's short socket timeout is cleared before the wait.
        """
        parsed = urllib.parse.urlsplit(CAMERA_ORIGIN)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = self.path[len("/cam") :]
        length = int(self.headers.get("Content-Length") or 0)
        data = self.rfile.read(length) if length else None
        headers = {}
        if self.headers.get("Content-Type"):
            headers["Content-Type"] = self.headers["Content-Type"]
        if self.headers.get("Accept"):
            headers["Accept"] = self.headers["Accept"]
        self._clear_socket_timeout()
        try:
            conn = http.client.HTTPConnection(host, port, timeout=LIVE_PROXY_START_TIMEOUT)
            conn.request(self.command, path, body=data, headers=headers)
            res = conn.getresponse()
        except Exception:
            message = json.dumps({"error": "The camera program is not running yet. It starts with the dashboard."}).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(message)))
            self.end_headers()
            self.wfile.write(message)
            return
        self._clear_socket_timeout()
        try:
            if conn.sock:
                conn.sock.settimeout(None)
        except OSError:
            pass
        self.send_response(res.status)
        ctype = res.getheader("Content-Type")
        if ctype:
            self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            while True:
                chunk = res.read1(65536) if hasattr(res, "read1") else res.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                try:
                    self.wfile.flush()
                except Exception:
                    break
        except (BrokenPipeError, ConnectionResetError, TimeoutError, socket.timeout):
            pass
        finally:
            conn.close()

    def _proxy_websocket(self) -> None:
        parsed = urllib.parse.urlsplit(CAMERA_ORIGIN)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = self.path[len("/cam") :]
        self._clear_socket_timeout()
        try:
            upstream = socket.create_connection((host, port), timeout=LIVE_PROXY_CONNECT_TIMEOUT)
        except OSError:
            self._send(502, {"error": "The camera program is not running yet."})
            return
        lines = [f"GET {path} HTTP/1.1", f"Host: {host}:{port}"]
        for key in (
            "Upgrade",
            "Connection",
            "Sec-WebSocket-Key",
            "Sec-WebSocket-Version",
            "Sec-WebSocket-Protocol",
            "Sec-WebSocket-Extensions",
            "Origin",
        ):
            value = self.headers.get(key)
            if value:
                lines.append(f"{key}: {value}")
        upstream.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        header = b""
        while b"\r\n\r\n" not in header and len(header) < 65536:
            chunk = upstream.recv(4096)
            if not chunk:
                break
            header += chunk
        self._clear_socket_timeout()
        self.connection.sendall(header)
        client = self.connection
        client.setblocking(False)
        upstream.setblocking(False)
        sockets = [client, upstream]
        pending = {client: bytearray(), upstream: bytearray()}
        try:
            while True:
                waiting_write = [sock for sock in sockets if pending[sock]]
                readable, writable, _ = select.select(sockets, waiting_write, [], 120)
                if not readable and not writable:
                    break
                for sock in writable:
                    buf = pending[sock]
                    if not buf:
                        continue
                    try:
                        sent = sock.send(buf)
                    except BlockingIOError:
                        continue
                    except OSError:
                        return
                    if sent:
                        del buf[:sent]
                for sock in readable:
                    other = upstream if sock is client else client
                    try:
                        data = sock.recv(65536)
                    except BlockingIOError:
                        continue
                    except OSError:
                        return
                    if not data:
                        return
                    pending[other].extend(data)
                    try:
                        sent = other.send(pending[other])
                    except BlockingIOError:
                        continue
                    except OSError:
                        return
                    if sent:
                        del pending[other][:sent]
        finally:
            upstream.close()


def _public_bird_media(row: dict) -> dict:
    out = dict(row)
    file_name = str(out.get("fileName") or "")
    clip_id = str(out.get("id") or "")
    audio = ""
    if file_name and birds.safe_clip_file(file_name):
        audio = "/api/birdy/clip?file=" + urllib.parse.quote(file_name)
    elif clip_id and birds.safe_clip_id(clip_id):
        audio = "/api/birdy/clip?id=" + urllib.parse.quote(clip_id)
    out["audio"] = audio
    image = str(out.get("image") or "")
    if image.startswith(("http://", "https://", "/assets/", "/api/birdy/")):
        out["image"] = image
    else:
        out["image"] = ""
    return out


def _plain(exc: Exception) -> str:
    text = str(exc).strip() or "Something went wrong."
    text = re.sub(r"(api[_-]?key|application[_-]?key|client_secret|refresh_token|password)=?[^\s&]*", r"\1=…", text, flags=re.I)
    return text[:240]


def _camera_up() -> bool:
    try:
        urllib.request.urlopen(CAMERA_ORIGIN.rstrip("/") + "/api/status", timeout=1.5).read(200)
        return True
    except Exception:
        return False


def _health_bits() -> tuple[bool, bool]:
    now = time.time()
    if now - float(_health_cache.get("at") or 0) < 5:
        return bool(_health_cache.get("cameras")), bool(_health_cache.get("speaker"))
    cameras = _camera_up()
    speaker = hostops.service_active("raspotify")
    _health_cache["at"] = now
    _health_cache["cameras"] = cameras
    _health_cache["speaker"] = speaker
    return cameras, speaker


def _spotify_access() -> str:
    cfg = _store.snapshot()
    spot = cfg.get("spotify") or {}
    refresh = spot.get("refreshToken") or ""
    access = spot.get("accessToken") or ""
    expires = int(spot.get("expiresAt") or 0)
    if access and expires > time.time() + 15:
        return access
    if not refresh or not spot.get("clientId"):
        return ""
    token = spotify_api.refresh_access(
        refresh_token=refresh,
        client_id=spot.get("clientId") or "",
        client_secret=spot.get("clientSecret") or "",
    )
    _store.update_spotify_tokens(
        refresh=token.get("refresh_token") or refresh,
        access=token.get("access_token") or "",
        expires_at=int(token.get("expires_at") or 0),
    )
    return token.get("access_token") or ""


def _jpeg_from(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "DalewoodHomeTab/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        data = res.read(4_000_000)
    if data[:2] == b"\xff\xd8":
        return data
    return b""


def _preview_key(cam_id: str, profile: str) -> str:
    return cam_id if profile != "main" else cam_id + ":main"


def _fetch_still(cam_id: str, profile: str = "sub") -> bytes:
    """One camera still.

    The camera's own JPEG comes first. A go2rtc frame is only used when that
    snapshot does not come back. Callers shrink and cache it.
    """
    if profile == "med":
        profile = "main"
    elif profile != "main":
        profile = "sub"
    snap = (
        CAMERA_ORIGIN.rstrip("/")
        + "/api/cameras/"
        + urllib.parse.quote(cam_id)
        + "/snapshot?profile="
        + profile
        + "&nosave=1&full=1"
    )
    try:
        data = _jpeg_from(snap, 6)
        if data:
            return data
    except Exception:
        pass
    name = urllib.parse.quote("cam_" + cam_id + "_" + profile)
    try:
        return _jpeg_from(f"{GO2RTC_ORIGIN.rstrip('/')}/api/frame.jpeg?src={name}", 3)
    except Exception:
        return b""


def _preview_still(cam_id: str, force: bool = False, profile: str = "sub") -> dict:
    if profile == "med":
        profile = "main"
    elif profile != "main":
        profile = "sub"
    key = _preview_key(cam_id, profile)
    now = time.time()
    with _preview_lock:
        cached = _previews.get(key)
        min_age = 20 if force else PREVIEW_MAX_AGE
        if cached and cached.get("ok") and now - cached["at"] < min_age:
            return cached
        event = _preview_flight.get(key)
        if event is not None:
            owner = False
        else:
            event = threading.Event()
            _preview_flight[key] = event
            owner = True
    if not owner:
        event.wait(20)
        with _preview_lock:
            return _previews.get(key) or {"bytes": b"", "at": now, "ok": False}
    got_gate = _preview_gate.acquire(timeout=18)
    if not got_gate:
        with _preview_lock:
            event.set()
            _preview_flight.pop(key, None)
            cached = _previews.get(key)
        return cached or {"bytes": b"", "at": now, "ok": False}
    try:
        data = _fetch_still(cam_id, profile)
        if data:
            if profile == "main":
                data = images.shrink_jpeg(data, max_w=PLACEHOLDER_MAX_W, max_h=PLACEHOLDER_MAX_H, quality=80)
            else:
                data = images.shrink_jpeg(data, max_w=STILL_MAX_W, max_h=STILL_MAX_H, quality=84)
            shot = {"bytes": data, "at": time.time(), "ok": True}
        else:
            with _preview_lock:
                previous = _previews.get(key)
            if previous and previous.get("bytes"):
                shot = previous
            else:
                shot = {"bytes": b"", "at": time.time(), "ok": False}
        with _preview_lock:
            _previews[key] = shot
            extra = len(_previews) - PREVIEW_CACHE_CAP
            if extra > 0:
                oldest = sorted(_previews.items(), key=lambda item: float(item[1].get("at") or 0))
                for old_key, _shot in oldest:
                    if extra <= 0:
                        break
                    if old_key == key:
                        continue
                    _previews.pop(old_key, None)
                    extra -= 1
        return shot
    finally:
        _preview_gate.release()
        with _preview_lock:
            event.set()
            _preview_flight.pop(key, None)


def _load_weather(cfg: dict) -> dict:
    eco = cfg.get("ecowitt") or {}
    place = cfg.get("placeDetail") or "Cropton"
    tz_name = cfg.get("timezone") or "Europe/London"
    station = None
    history = [item for item in _read_history() if item.get("temp") is not None]
    error = ""
    # Never search the network here. A background task does that once and saves the address.
    gateway = (eco.get("gatewayIp") or "").strip()
    if gateway:
        try:
            station = weather.fetch_gateway(gateway)
        except Exception as exc:  # noqa: BLE001
            error = _plain(exc)
    cloud_ready = all((eco.get("applicationKey"), eco.get("apiKey"), eco.get("mac")))
    if station is None and cloud_ready:
        try:
            station = weather.fetch_cloud(eco["applicationKey"], eco["apiKey"], eco["mac"])
            error = ""
            try:
                history = weather.fetch_cloud_history(eco["applicationKey"], eco["apiKey"], eco["mac"], tz_name) or history
            except Exception:
                pass
        except Exception as exc:  # noqa: BLE001
            error = _plain(exc)
    forecast = None
    try:
        forecast = weather.fetch_forecast(
            float(cfg.get("latitude") or radar.DEFAULT_LAT),
            float(cfg.get("longitude") or radar.DEFAULT_LON),
            tz_name,
            str((cfg.get("metoffice") or {}).get("apiKey") or ""),
        )
    except Exception:
        forecast = None
    if station is None and not cloud_ready and not gateway:
        if eco.get("apiKey") and eco.get("mac") and not eco.get("applicationKey"):
            error = (
                "The Ecowitt website also needs the Application Key. "
                "On ecowitt.net open your profile, then Private Center, and copy it. "
                "If the gateway box is on this Wi-Fi it is used on its own, with no keys."
            )
        else:
            error = "Add the Ecowitt API key and the station MAC, or wait while the gateway is looked for on the Wi-Fi."
    return weather.assemble(station, forecast, history, place, error)


def _read_history() -> list[dict]:
    try:
        data = json.loads(_history_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    cutoff = int(time.time()) - HISTORY_MAX_AGE
    rows = []
    for item in data:
        if not isinstance(item, dict) or "ts" not in item:
            continue
        try:
            ts = int(item["ts"])
        except (TypeError, ValueError):
            continue
        if ts < cutoff:
            continue
        if item.get("temp") is None and item.get("rainToday") is None and item.get("windSpeed") is None:
            continue
        rows.append(item)
    return rows[-HISTORY_CAP:]


def _append_sample(reading) -> None:
    if isinstance(reading, (int, float)):
        reading = {"temp": float(reading)}
    if not isinstance(reading, dict):
        return
    rows = _read_history()
    now = int(time.time())
    if rows and now - int(rows[-1]["ts"]) < 240:
        return
    sample = {"ts": now}
    if reading.get("temp") is not None:
        sample["temp"] = round(float(reading["temp"]), 1)
    if reading.get("rainToday") is not None:
        sample["rainToday"] = round(float(reading["rainToday"]), 1)
    if reading.get("rainRate") is not None:
        sample["rainRate"] = round(float(reading["rainRate"]), 1)
    if reading.get("windSpeed") is not None:
        sample["windSpeed"] = round(float(reading["windSpeed"]), 1)
    if reading.get("windGust") is not None:
        sample["windGust"] = round(float(reading["windGust"]), 1)
    if "temp" not in sample and "rainToday" not in sample and "windSpeed" not in sample:
        return
    rows.append(sample)
    rows = rows[-HISTORY_CAP:]
    _history_path.parent.mkdir(parents=True, exist_ok=True)
    _history_path.write_text(json.dumps(rows), encoding="utf-8")
    os.chmod(_history_path, 0o600)


def _metric_value(row: dict, metric: str, span: str):
    if metric == "temp":
        return row.get("temp")
    if metric == "wind":
        return row.get("windSpeed") if row.get("windSpeed") is not None else row.get("wind")
    if span == "7d":
        return row.get("rainToday") if row.get("rainToday") is not None else row.get("rain")
    return row.get("rainRate") if row.get("rainRate") is not None else row.get("rainToday")


def _points_from_rows(rows: list[dict], metric: str, span: str) -> list[dict]:
    points = []
    for row in rows:
        value = _metric_value(row, metric, span)
        if value is None:
            continue
        try:
            ts = int(row["ts"])
        except (KeyError, TypeError, ValueError):
            continue
        stamp = datetime.fromtimestamp(ts)
        label = stamp.strftime("%H:%M") if span == "24h" else stamp.strftime("%a %H:%M")
        points.append({"ts": ts, "t": label, "value": round(float(value), 1)})
    return points


def _load_weather_history(metric: str, span: str) -> dict:
    key = metric + ":" + span
    now = time.time()
    cached = _history_cache.get("payload")
    if cached and _history_cache.get("key") == key and now - float(_history_cache.get("at") or 0) < 180:
        return cached
    if not _history_lock.acquire(blocking=False):
        return cached or {"ok": False, "metric": metric, "range": span, "points": [], "unit": "", "source": "", "error": "History is still loading."}
    try:
        cfg = _store.snapshot()
        eco = cfg.get("ecowitt") or {}
        tz_name = cfg.get("timezone") or "Europe/London"
        hours = 24 if span == "24h" else 24 * 7
        cutoff = int(now) - hours * 3600
        rows: list[dict] = []
        source = "local"
        error = ""
        cloud_ready = all((eco.get("applicationKey"), eco.get("apiKey"), eco.get("mac")))
        if cloud_ready:
            try:
                rows = weather.fetch_cloud_history_range(eco["applicationKey"], eco["apiKey"], eco["mac"], tz_name, hours)
                source = "ecowitt"
            except Exception as exc:  # noqa: BLE001
                error = _plain(exc)
                rows = []
        local = [item for item in _read_history() if int(item.get("ts") or 0) >= cutoff]
        if not rows:
            rows = local
            source = "local"
        elif local:
            have = {int(item["ts"]) // 300 for item in rows if item.get("ts") is not None}
            for item in local:
                bucket = int(item["ts"]) // 300
                if bucket not in have:
                    rows.append(item)
            rows.sort(key=lambda item: int(item.get("ts") or 0))
            source = "ecowitt+local"
        points = _points_from_rows(rows, metric, span)
        units = {"temp": "°C", "rain": "mm" if span == "7d" else "mm/h", "wind": "km/h"}
        payload = {
            "ok": bool(points),
            "metric": metric,
            "range": span,
            "unit": units[metric],
            "source": source,
            "points": points[-400:],
            "error": "" if points else (error or "No history yet. The graph fills in as the station reports."),
        }
        _history_cache["at"] = time.time()
        _history_cache["key"] = key
        _history_cache["payload"] = payload
        return payload
    finally:
        _history_lock.release()


def _discover_once() -> None:
    """Look for the gateway once, in the background, then stop.

    If Settings already has a gateway address, do nothing. A scan is never
    started from a page request.
    """
    time.sleep(0 if os.environ.get("DALEWOOD_DISCOVER_NOW") == "1" else 20)
    try:
        eco = (_store.snapshot().get("ecowitt") or {})
        if (eco.get("gatewayIp") or "").strip():
            return
        found = discover.find_gateway(eco.get("mac") or "", "")
        if found:
            _store.save({"ecowitt": {"gatewayIp": found}})
    except Exception:
        return


def _trim_loop() -> None:
    """Keep the dashboard from sitting on yesterday's camera JPEGs."""
    while True:
        time.sleep(30)
        try:
            gc.collect()
            images.release_memory()
        except Exception:
            continue


def _sample_loop() -> None:
    while True:
        time.sleep(300)
        try:
            payload = _load_weather(_store.snapshot())
            if payload.get("source") != "demo" and (payload.get("temp") is not None or payload.get("windSpeed") is not None):
                _append_sample(payload)
                _weather.put(payload)
        except Exception:
            continue


def _sync_cameras(cfg: dict) -> bool:
    cams = cfg.get("cameras") or []
    try:
        with urllib.request.urlopen(CAMERA_ORIGIN.rstrip("/") + "/api/cameras", timeout=3) as res:
            existing = json.loads(res.read().decode())
    except Exception:
        return False
    by_host = {str(item.get("host")): item for item in existing if isinstance(item, dict)}
    for cam in cams:
        host = str(cam.get("host") or "").strip()
        if not host:
            continue
        body = {
            "name": cam.get("name") or host,
            "host": host,
            "httpPort": int(cam.get("httpPort") or 80),
            "rtspPort": int(cam.get("rtspPort") or 554),
            "username": cam.get("username") or "admin",
            "channel": int(cam.get("channel") or 1),
            "model": cam.get("model") or "",
        }
        if cam.get("password"):
            body["password"] = cam["password"]
        payload = json.dumps(body).encode()
        current = by_host.get(host)
        if current:
            url = CAMERA_ORIGIN.rstrip("/") + "/api/cameras/" + urllib.parse.quote(str(current.get("id")))
            method = "PUT"
        else:
            url = CAMERA_ORIGIN.rstrip("/") + "/api/cameras"
            method = "POST"
        req = urllib.request.Request(url, data=payload, method=method, headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=8).read()
        except Exception:
            return False
    return True


def _camera_sync_loop() -> None:
    last = ""
    while True:
        try:
            cfg = _store.snapshot()
            signature = json.dumps(cfg.get("cameras") or [], sort_keys=True)
            if signature != last and _sync_cameras(cfg):
                last = signature
        except Exception:
            pass
        time.sleep(20)


def _minutes(text: str) -> int | None:
    if not hostops.valid_clock(text):
        return None
    hour, minute = text.split(":")
    return int(hour) * 60 + int(minute)


def _local_now(cfg: dict | None = None) -> datetime:
    zone_name = str((cfg or {}).get("timezone") or "Europe/London")
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(zone_name))
    except Exception:
        return datetime.now()


def _in_off_window(now: datetime, start: str, end: str) -> bool:
    begin = _minutes(start)
    finish = _minutes(end)
    if begin is None or finish is None or begin == finish:
        return False
    current = now.hour * 60 + now.minute
    if begin < finish:
        return begin <= current < finish
    return current >= begin or current < finish


def _features(cfg: dict | None) -> dict:
    raw = (cfg or {}).get("features")
    raw = raw if isinstance(raw, dict) else {}
    return {"spotify": bool(raw.get("spotify")), "eufy": bool(raw.get("eufy"))}


def _clock_minutes(text: str, fallback: str) -> int:
    parsed = _minutes(text) if text else None
    if parsed is None:
        parsed = _minutes(fallback)
    return int(parsed or 0)


def is_day_timeout_window(hour: int, minute: int = 0, start: str = "10:00", end: str = "21:00") -> bool:
    """Daytime is start inclusive and end exclusive, in local clock minutes."""
    current = int(hour) * 60 + int(minute)
    begin = _clock_minutes(start, "10:00")
    finish = _clock_minutes(end, "21:00")
    if begin == finish:
        return True
    if begin < finish:
        return begin <= current < finish
    return current >= begin or current < finish


def screen_off_minutes_at(display: dict | None, hour: int, minute: int = 0) -> int:
    """Daytime 10:00–21:00 uses the day wait. Night uses the night wait. Zero means never."""
    display = display or {}

    def num(key: str, default: int) -> int:
        if key not in display or display.get(key) in (None, ""):
            return default
        try:
            return max(0, int(display.get(key)))
        except (TypeError, ValueError):
            return default

    day = num("screenOffDayMinutes", 30)
    night = num("screenOffNightMinutes", 5)
    if "screenOffDayMinutes" not in display and "screenOffNightMinutes" not in display:
        if "screenOffMinutes" in display:
            only = num("screenOffMinutes", 10)
            day = night = only
        else:
            day, night = 30, 5
    start = str(display.get("dayTimeoutFrom") or "10:00")
    end = str(display.get("dayTimeoutUntil") or "21:00")
    return day if is_day_timeout_window(hour, minute, start, end) else night


def idle_settings(display: dict | None, now: datetime | None = None) -> dict:
    """Screensaver and screen-off waits. Zero means never. A missing value uses the default."""
    display = display or {}

    def num(key: str, default: int) -> int:
        if key not in display or display.get(key) in (None, ""):
            return default
        try:
            return max(0, int(display.get(key)))
        except (TypeError, ValueError):
            return default

    keep = {"cameras": True, "eufy": True}
    incoming = display.get("keepAwake")
    if isinstance(incoming, dict):
        for key, value in incoming.items():
            keep[str(key)] = bool(value)
    when = now or datetime.now()
    day = num("screenOffDayMinutes", 30)
    night = num("screenOffNightMinutes", 5)
    if "screenOffDayMinutes" not in display and "screenOffNightMinutes" not in display:
        if "screenOffMinutes" in display:
            only = num("screenOffMinutes", 10)
            day = night = only
        else:
            day, night = 30, 5
    current = screen_off_minutes_at(
        {
            "screenOffDayMinutes": day,
            "screenOffNightMinutes": night,
            "dayTimeoutFrom": display.get("dayTimeoutFrom") or "10:00",
            "dayTimeoutUntil": display.get("dayTimeoutUntil") or "21:00",
        },
        when.hour,
        when.minute,
    )
    slide = num("slideSeconds", 180)
    if slide <= 0:
        slide = 180
    return {
        "screensaverMinutes": num("screensaverMinutes", 2),
        "screenOffMinutes": current,
        "screenOffDayMinutes": day,
        "screenOffNightMinutes": night,
        "slideSeconds": slide,
        "keepAwake": keep,
    }


def _screen_is_off() -> bool:
    return bool(_screen["idle_off"] or _screen["forced_off"])


def _restore_on_boot() -> None:
    """A restart must not leave the Touch Display at 0% from the last blank."""
    if hostops.docker_mode():
        return
    try:
        cfg = _store.snapshot()
        level = int((cfg.get("display") or {}).get("brightness") or 80)
    except Exception:
        level = 80
    try:
        hostops.brightness_set(level)
    except Exception:
        return


def _input_wake_loop() -> None:
    """Wake the backlight from OS touch/mouse even if Chromium is frozen."""
    while _wake_watch:
        try:
            if not _screen_is_off():
                time.sleep(0.35)
                continue
            handles = hostops.open_input_devices()
            if not handles:
                time.sleep(0.5)
                continue
            try:
                hostops.drain_input_devices(handles)
                while _screen_is_off():
                    readable, _, _ = select.select(handles, [], [], 0.4)
                    if not readable:
                        continue
                    saw = hostops.drain_input_devices(readable)
                    if not saw:
                        # A hung-up node stays readable with no bytes. Do not spin.
                        time.sleep(0.2)
                        continue
                    if _screen_is_off():
                        _wake_screen()
                    break
            finally:
                hostops.close_input_devices(handles)
        except Exception:
            time.sleep(0.5)


def _schedule_loop() -> None:
    while True:
        time.sleep(30)
        try:
            cfg = _store.snapshot()
            display = cfg.get("display") or {}
            if not display.get("screenOffEnabled"):
                if _screen["forced_off"] and not _screen["idle_off"]:
                    _restore_brightness()
                _screen["forced_off"] = False
                continue
            off = _in_off_window(datetime.now(), str(display.get("screenOffFrom") or ""), str(display.get("screenOffUntil") or ""))
            if off and not _screen["woken"] and not _screen["forced_off"] and not _screen["idle_off"]:
                _screen["saved"] = int(display.get("brightness") or 80)
                try:
                    hostops.brightness_set(5)
                    _screen["forced_off"] = True
                except Exception:
                    pass
            elif not off:
                if _screen["forced_off"] and not _screen["idle_off"]:
                    _restore_brightness()
                _screen["forced_off"] = False
                _screen["woken"] = False
        except Exception:
            continue


def _restore_brightness() -> None:
    hostops.brightness_set(int(_screen["saved"] or 80))


def _blank_screen() -> bool:
    if not _screen["idle_off"]:
        try:
            cfg = _store.snapshot()
            _screen["saved"] = int((cfg.get("display") or {}).get("brightness") or _screen["saved"] or 80)
        except Exception:
            pass
    _screen["idle_off"] = True
    try:
        hostops.brightness_set(0, allow_off=True)
        return True
    except Exception:
        return False


def _wake_screen() -> None:
    if not _screen["idle_off"] and not _screen["forced_off"]:
        return
    _screen["idle_off"] = False
    _screen["forced_off"] = False
    _screen["woken"] = True
    try:
        _restore_brightness()
    except Exception:
        return


def _can_frame(url: str) -> dict:
    if not url.startswith(("http://", "https://")):
        return {"embed": False, "reason": "That address needs to start with http:// or https://."}
    cached = _frame_cache.get(url)
    if cached and time.time() - cached[0] < 3600:
        return cached[1]
    result = {"embed": True, "reason": ""}
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "DalewoodHomeTab/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as res:
            xfo = (res.headers.get("X-Frame-Options") or "").lower()
            csp = (res.headers.get("Content-Security-Policy") or "").lower()
            if "deny" in xfo or "sameorigin" in xfo:
                result = {
                    "embed": False,
                    "reason": "This website does not allow itself to be shown inside the dashboard. It will open on its own, with the Dalewood menu still on the left.",
                }
            elif "frame-ancestors" in csp and "frame-ancestors *" not in csp:
                result = {
                    "embed": False,
                    "reason": "This website does not allow itself to be shown inside the dashboard. It will open on its own, with the Dalewood menu still on the left.",
                }
    except Exception:
        # Still try the iframe. A LAN name often fails this check from a cold boot
        # and then answers a moment later.
        result = {"embed": True, "reason": ""}
    if len(_frame_cache) >= FRAME_CACHE_CAP:
        oldest = min(_frame_cache, key=lambda key: _frame_cache[key][0])
        _frame_cache.pop(oldest, None)
    _frame_cache[url] = (time.time(), result)
    return result


def _update_status() -> dict:
    path = Path("/var/lib/dalewood-home-tab/update-status.json")
    if not path.is_file():
        return {"state": "idle", "error": ""}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"state": "idle", "error": ""}
    if not isinstance(data, dict):
        return {"state": "idle", "error": ""}
    return {"state": str(data.get("state") or "idle"), "error": str(data.get("error") or "")[:200]}
