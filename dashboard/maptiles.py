"""Map tiles for the Flight Radar live view.

Tiles come from the free OpenStreetMap raster set. They are fetched by this
Pi, kept in a small disk cache, and served locally so Chromium never talks to
the tile host and a 1 GB Pi cannot fill up. The radar draws them with a dark
filter so towns, roads and the coast stay readable. Nothing here needs an
API key. If the tiles cannot be reached, the radar falls back to range rings.
"""

from __future__ import annotations

import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TILE_SIZE = 256
MIN_ZOOM = 7
MAX_ZOOM = 12
DEFAULT_LAT = 54.294
DEFAULT_LON = -0.840
DEFAULT_RANGE_MI = 50
RANGE_PRESETS = (5, 10, 25, 50, 100)
TILE_TIMEOUT = 4.0
TILE_MAX_BYTES = 180_000
MEMORY_CAP = 48
DISK_CAP = 80
DISK_MAX_AGE = 14 * 24 * 3600
USER_AGENT = "DalewoodHomeTab/1.0.13 (+https://github.com/dalewooduk/dalewood-home-tab)"
TILE_HOST = "tile.openstreetmap.org"
TILE_PATH = "/{z}/{x}/{y}.png"
ATTRIBUTION = "© OpenStreetMap"

_lock = threading.Lock()
_memory: dict[str, tuple[float, bytes]] = {}
_fetch_impl = None
_cache_dir: Path | None = None
_offline_until = 0.0


def set_cache_dir(path: Path | None) -> None:
    global _cache_dir
    _cache_dir = Path(path) if path else None
    if _cache_dir:
        _cache_dir.mkdir(parents=True, exist_ok=True)


def cache_dir() -> Path | None:
    return _cache_dir


def clear_cache() -> None:
    global _offline_until
    with _lock:
        _memory.clear()
        _offline_until = 0.0
    folder = _cache_dir
    if folder and folder.is_dir():
        for item in folder.glob("*.png"):
            try:
                item.unlink()
            except OSError:
                pass


def cache_sizes() -> dict:
    disk = 0
    folder = _cache_dir
    if folder and folder.is_dir():
        disk = sum(1 for _ in folder.glob("*.png"))
    with _lock:
        return {"memory": len(_memory), "disk": disk}


def clamp_zoom(zoom: int) -> int:
    return max(MIN_ZOOM, min(MAX_ZOOM, int(zoom)))


def clamp_range(miles: float) -> int:
    try:
        value = int(round(float(miles)))
    except (TypeError, ValueError):
        return DEFAULT_RANGE_MI
    if value in RANGE_PRESETS:
        return value
    return min(RANGE_PRESETS, key=lambda item: abs(item - value))


def lonlat_to_world(lon: float, lat: float, zoom: int) -> tuple[float, float]:
    """Web Mercator pixel in world space at this zoom. One tile is 256 px."""
    lat = max(-85.05112878, min(85.05112878, float(lat)))
    lon = float(lon)
    scale = TILE_SIZE * (2 ** int(zoom))
    x = (lon + 180.0) / 360.0 * scale
    sin_lat = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + sin_lat) / (1 - sin_lat)) / (4 * math.pi)) * scale
    return x, y


def world_to_lonlat(x: float, y: float, zoom: int) -> tuple[float, float]:
    scale = TILE_SIZE * (2 ** int(zoom))
    lon = float(x) / scale * 360.0 - 180.0
    n = math.pi - 2.0 * math.pi * float(y) / scale
    lat = math.degrees(math.atan(math.sinh(n)))
    return lat, lon


def miles_per_pixel(lat: float, zoom: int) -> float:
    metres = 156543.03392 * math.cos(math.radians(lat)) / (2 ** int(zoom))
    return metres / 1609.344


def zoom_for_range(lat: float, range_mi: float, width: int, height: int) -> int:
    """Pick a zoom so the chosen range ring fits in the shorter side of the view."""
    radius_px = max(80.0, min(int(width), int(height)) * 0.42)
    wanted = max(1.0, float(range_mi)) / radius_px
    for zoom in range(MAX_ZOOM, MIN_ZOOM - 1, -1):
        if miles_per_pixel(lat, zoom) >= wanted:
            return zoom
    return MIN_ZOOM


def tile_xy(lon: float, lat: float, zoom: int) -> tuple[int, int]:
    x, y = lonlat_to_world(lon, lat, zoom)
    n = 2 ** int(zoom)
    tx = int(math.floor(x / TILE_SIZE)) % n
    ty = int(math.floor(y / TILE_SIZE))
    ty = max(0, min(n - 1, ty))
    return tx, ty


def valid_tile(z: int, x: int, y: int) -> bool:
    if z < MIN_ZOOM or z > MAX_ZOOM:
        return False
    n = 2 ** z
    return 0 <= x < n and 0 <= y < n


def tile_url(z: int, x: int, y: int) -> str:
    return "https://" + TILE_HOST + TILE_PATH.format(z=int(z), x=int(x), y=int(y))


def project(lat: float, lon: float, origin_lat: float, origin_lon: float, zoom: int, width: int, height: int) -> tuple[float, float]:
    ox, oy = lonlat_to_world(origin_lon, origin_lat, zoom)
    px, py = lonlat_to_world(lon, lat, zoom)
    return (width / 2.0) + (px - ox), (height / 2.0) + (py - oy)


def layout(lat: float, lon: float, range_mi: float, width: int, height: int, zoom: int | None = None) -> dict:
    width = max(320, int(width))
    height = max(240, int(height))
    range_mi = clamp_range(range_mi)
    zoom = clamp_zoom(zoom if zoom is not None else zoom_for_range(lat, range_mi, width, height))
    cx, cy = lonlat_to_world(lon, lat, zoom)
    left = cx - width / 2.0
    top = cy - height / 2.0
    n = 2 ** zoom
    x0 = int(math.floor(left / TILE_SIZE))
    y0 = int(math.floor(top / TILE_SIZE))
    x1 = int(math.floor((left + width - 1) / TILE_SIZE))
    y1 = int(math.floor((top + height - 1) / TILE_SIZE))
    tiles = []
    for ty in range(y0, y1 + 1):
        if ty < 0 or ty >= n:
            continue
        for tx in range(x0, x1 + 1):
            wrapped = tx % n
            tiles.append({
                "z": zoom,
                "x": wrapped,
                "y": ty,
                "left": int(round(tx * TILE_SIZE - left)),
                "top": int(round(ty * TILE_SIZE - top)),
            })
    home_x, home_y = project(lat, lon, lat, lon, zoom, width, height)
    ring_px = float(range_mi) / max(1e-9, miles_per_pixel(lat, zoom))
    return {
        "lat": float(lat),
        "lon": float(lon),
        "zoom": zoom,
        "rangeMi": range_mi,
        "width": width,
        "height": height,
        "homeX": home_x,
        "homeY": home_y,
        "ringPx": ring_px,
        "tiles": tiles,
        "attribution": ATTRIBUTION,
        "tileUrl": "/media/map-tile?z={z}&x={x}&y={y}",
    }


def _tile_key(z: int, x: int, y: int) -> str:
    return f"{int(z)}-{int(x)}-{int(y)}"


def _disk_path(z: int, x: int, y: int) -> Path | None:
    if not _cache_dir:
        return None
    return _cache_dir / f"{_tile_key(z, x, y)}.png"


def _memory_get(key: str) -> bytes | None:
    with _lock:
        item = _memory.get(key)
        if not item:
            return None
        stored, data = item
        if time.time() - stored > DISK_MAX_AGE:
            _memory.pop(key, None)
            return None
        return data


def _memory_put(key: str, data: bytes) -> None:
    with _lock:
        _memory[key] = (time.time(), data)
        extra = len(_memory) - MEMORY_CAP
        if extra > 0:
            oldest = sorted(_memory.items(), key=lambda kv: kv[1][0])[:extra]
            for old, _item in oldest:
                _memory.pop(old, None)


def _disk_get(z: int, x: int, y: int) -> bytes | None:
    path = _disk_path(z, x, y)
    if not path or not path.is_file():
        return None
    try:
        age = time.time() - path.stat().st_mtime
        if age > DISK_MAX_AGE:
            path.unlink()
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if not data.startswith(b"\x89PNG"):
        return None
    return data


def _disk_put(z: int, x: int, y: int, data: bytes) -> None:
    path = _disk_path(z, x, y)
    if not path:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        files = sorted(path.parent.glob("*.png"), key=lambda item: item.stat().st_mtime)
        extra = len(files) - DISK_CAP
        for old in files[: max(0, extra)]:
            try:
                old.unlink()
            except OSError:
                pass
    except OSError:
        return


def _http_get(url: str) -> bytes:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host != TILE_HOST:
        raise ValueError("Tiles can only come from the dark map host.")
    if _fetch_impl is not None:
        return _fetch_impl(url, TILE_TIMEOUT, TILE_MAX_BYTES)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "image/png"})
    with urllib.request.urlopen(req, timeout=TILE_TIMEOUT) as res:
        data = res.read(TILE_MAX_BYTES + 1)
    if len(data) > TILE_MAX_BYTES:
        raise ValueError("That map tile was too large.")
    return data


def mark_offline() -> None:
    global _offline_until
    with _lock:
        _offline_until = time.time() + 45


def is_offline() -> bool:
    with _lock:
        return time.time() < _offline_until


def fetch_tile(z: int, x: int, y: int) -> bytes:
    if not valid_tile(z, x, y):
        return b""
    key = _tile_key(z, x, y)
    cached = _memory_get(key)
    if cached:
        return cached
    disk = _disk_get(z, x, y)
    if disk:
        _memory_put(key, disk)
        return disk
    if is_offline() and _fetch_impl is None:
        return b""
    url = tile_url(z, x, y)
    try:
        data = _http_get(url)
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        mark_offline()
        return b""
    if not data.startswith(b"\x89PNG"):
        mark_offline()
        return b""
    _memory_put(key, data)
    _disk_put(z, x, y, data)
    return data
