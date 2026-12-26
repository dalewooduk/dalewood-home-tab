"""Recent detections from Birdy, BirdNET-Pi, or BirdNET-Go.

The owner's Birdy page is shown full screen. This module only looks for a
small JSON feed so the home screen can name the latest bird. Thumbnails come
from Birdy's image API, which answers with a picture address, not the picture
itself. If nothing answers, the card says so and the full page still opens.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

# Birdy (ideabake/birdy-pi) serves today's detections, newest first, at
# GET /api/detections/today on port 3001. The other paths are older BirdNET apps.
_PATHS = (
    "/api/detections/today",
    "/api/v2/detections/recent?limit=12",
    "/api/v2/detections?numResults=12",
    "/api/detections?limit=12",
    "/api/recent",
)


def _num(value) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _name(item: dict) -> str:
    species = item.get("species")
    if isinstance(species, dict):
        for key in ("commonName", "common_name", "name"):
            if species.get(key):
                return str(species[key])
    for key in ("commonName", "common_name", "com_name", "name", "vernacular", "label"):
        if item.get(key):
            return str(item[key])
    sci = item.get("sci_name") or item.get("scientificName") or item.get("species")
    return str(sci) if isinstance(sci, str) else ""


def _confidence(item: dict) -> int | None:
    for key in ("confidence", "score", "probability", "conf"):
        raw = _num(item.get(key))
        if raw is None and isinstance(item.get("species"), dict):
            raw = _num(item["species"].get(key))
        if raw is None:
            continue
        if raw <= 1:
            raw *= 100
        return max(0, min(100, round(raw)))
    return None


def _when(item: dict) -> str:
    for key in ("time", "timestamp", "seen", "detectedAt", "dateTime"):
        if item.get(key):
            return _pretty_time(str(item[key]))
    date = str(item.get("date") or "")
    clock = str(item.get("time") or "")
    if date or clock:
        return _pretty_time(f"{date} {clock}".strip())
    return ""


def _pretty_time(text: str) -> str:
    text = text.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%H:%M:%S", "%H:%M"):
        try:
            parsed = datetime.strptime(text.replace("Z", "+0000") if fmt.endswith("%z") else text, fmt)
            return parsed.strftime("%H:%M")
        except ValueError:
            continue
    match = re.search(r"(\d{1,2}:\d{2})", text)
    return match.group(1) if match else text[:16]


def _place(item: dict) -> str:
    for key in ("place", "location", "site", "source", "device", "mic"):
        value = item.get(key)
        if isinstance(value, str) and value and value.lower() not in {"birdnet", "birdnet-pi", "birdnetpi"}:
            return value
    return ""


def _image(item: dict) -> str:
    species = item.get("species") if isinstance(item.get("species"), dict) else {}
    for key in ("thumbnail", "image", "imageUrl", "img", "photo"):
        value = item.get(key) or species.get(key)
        if isinstance(value, str) and value.startswith(("http://", "https://", "/")):
            return value
    return ""


def parse_detections(payload) -> tuple[list[dict], int | None]:
    rows = payload
    today = None
    if isinstance(payload, dict):
        for key in ("detections", "results", "data", "birds", "items", "records"):
            if isinstance(payload.get(key), list):
                rows = payload[key]
                break
        else:
            rows = []
        for key in ("today", "todayCount", "count", "total"):
            if isinstance(payload.get(key), int):
                today = payload[key]
                break
    if not isinstance(rows, list):
        return [], None
    birds = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        name = _name(item).strip()
        if not name:
            continue
        sci = item.get("scientificName") or item.get("sci_name") or item.get("Sci_Name") or ""
        if not isinstance(sci, str):
            sci = ""
        birds.append(
            {
                "name": name,
                "scientificName": sci.strip(),
                "confidence": _confidence(item),
                "time": _when(item),
                "place": _place(item),
                "image": _image(item),
            }
        )
    if today is None:
        today = len(birds)
    return birds, today


def parse_any(payload) -> tuple[list[dict], int | None]:
    return parse_detections(payload)


def parse_notifications(payload) -> list[dict]:
    rows = payload
    if isinstance(payload, dict):
        for key in ("notifications", "items", "data", "results"):
            if isinstance(payload.get(key), list):
                rows = payload[key]
                break
        else:
            rows = []
    if not isinstance(rows, list):
        return []
    notes = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        name = str(item.get("commonName") or item.get("com_name") or item.get("name") or "").strip()
        if not name:
            title = str(item.get("title") or "")
            name = title.split(":")[-1].strip() if title else ""
        if not name:
            continue
        sci = item.get("scientificName") or item.get("sci_name") or ""
        notes.append(
            {
                "name": name,
                "scientificName": sci.strip() if isinstance(sci, str) else "",
                "confidence": _confidence(item),
                "time": _when(item) or _pretty_time(str(item.get("createdAt") or "")),
                "kind": str(item.get("kind") or "heard"),
                "title": str(item.get("title") or name),
                "body": str(item.get("body") or ""),
                "place": _place(item),
                "image": _image(item),
            }
        )
    return notes


def origin_of(base: str) -> str:
    raw = (base or "").strip()
    if not raw:
        return ""
    parts = urllib.parse.urlsplit(raw if "://" in raw else "http://" + raw)
    return urllib.parse.urlunsplit((parts.scheme or "http", parts.netloc, "", "", "")).rstrip("/")


def fetch_notifications(base: str, timeout: float = 4) -> list[dict]:
    origin = origin_of(base)
    if not origin:
        return []
    url = origin + "/api/notifications?limit=30"
    req = urllib.request.Request(url, headers={"User-Agent": "DalewoodHomeTab/1.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            body = res.read(500_000)
        payload = json.loads(body.decode("utf-8", "replace"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError):
        return []
    notes = parse_notifications(payload)
    if notes:
        _attach_species_images(notes, origin)
    return notes


def candidate_urls(base: str) -> list[str]:
    raw = (base or "").strip()
    if not raw:
        return []
    parts = urllib.parse.urlsplit(raw if "://" in raw else "http://" + raw)
    origin = urllib.parse.urlunsplit((parts.scheme or "http", parts.netloc, "", "", ""))
    urls = []
    root = origin.rstrip("/")
    for path in _PATHS:
        urls.append(root + path)
    # Some BirdNET-Pi installs serve the API on port 80 even when Birdy is on 3001.
    host = parts.hostname or ""
    if host and parts.port and parts.port != 80:
        for path in ("/api/detections?limit=8", "/scripts/recent.json"):
            urls.append(f"http://{host}{path}")
    return urls


# Birdy GET /api/images/:scientificName returns JSON {imageUrl, source}, not bytes.
# POST /api/images/batch returns {images: {scientificName: imageUrl|null}}.
_IMAGE_TTL_FOUND = 6 * 60 * 60
_IMAGE_TTL_MISS = 30 * 60
_IMAGE_CACHE_CAP = 256
_IMAGE_LOOKUP_LIMIT = 10
_IMAGE_GET_LIMIT = 3
_IMAGE_TIMEOUT = 3.0
_image_lock = threading.Lock()
_image_cache: dict[str, tuple[str, float, float]] = {}


class _BatchUnsupported(Exception):
    """Birdy did not accept POST /api/images/batch. Try one species at a time."""


def clear_image_cache() -> None:
    with _image_lock:
        _image_cache.clear()


def _cache_get(sci: str) -> str | None:
    """A cached picture address, '' when Birdy has none, or None if unknown."""
    now = time.monotonic()
    with _image_lock:
        item = _image_cache.get(sci)
        if not item:
            return None
        url, expires, _stored = item
        if now >= expires:
            _image_cache.pop(sci, None)
            return None
        return url


def _cache_put(sci: str, url: str) -> None:
    now = time.monotonic()
    ttl = _IMAGE_TTL_FOUND if url else _IMAGE_TTL_MISS
    with _image_lock:
        _image_cache[sci] = (url, now + ttl, now)
        extra = len(_image_cache) - _IMAGE_CACHE_CAP
        if extra > 0:
            oldest = sorted(_image_cache.items(), key=lambda kv: kv[1][2])[:extra]
            for key, _item in oldest:
                _image_cache.pop(key, None)


def _absolute_image(value) -> str:
    if isinstance(value, str) and value.startswith(("http://", "https://")):
        return value
    return ""


def _media_type(header: str) -> str:
    return (header or "").split(";", 1)[0].strip().lower()


def _read_response(res, limit: int) -> tuple[str, bytes]:
    ctype = _media_type(res.headers.get("Content-Type", ""))
    if ctype.startswith("image/"):
        return ctype, b""
    return ctype, res.read(limit)


def _species_needing_art(birds: list[dict]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for bird in birds:
        sci = str(bird.get("scientificName") or "").strip()
        if not sci or sci in seen:
            continue
        seen.add(sci)
        if _absolute_image(bird.get("image")):
            continue
        ordered.append(sci)
    return ordered


def _lookup_batch(origin: str, species: list[str], timeout: float) -> dict[str, str]:
    url = origin.rstrip("/") + "/api/images/batch"
    data = json.dumps({"species": species}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "User-Agent": "DalewoodHomeTab/1.0",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            _ctype, body = _read_response(res, 500_000)
        payload = json.loads(body.decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        raise _BatchUnsupported from exc
    except json.JSONDecodeError as exc:
        raise _BatchUnsupported from exc
    images = payload.get("images") if isinstance(payload, dict) else None
    if not isinstance(images, dict):
        raise _BatchUnsupported
    return {sci: _absolute_image(images.get(sci)) for sci in species}


def _lookup_one(origin: str, sci: str, timeout: float) -> str | None:
    """Picture address, '' when this species has none, or None if the ask failed."""
    endpoint = origin.rstrip("/") + "/api/images/" + urllib.parse.quote(sci, safe="")
    req = urllib.request.Request(
        endpoint,
        headers={"User-Agent": "DalewoodHomeTab/1.0", "Accept": "application/json, image/*;q=0.8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            ctype, body = _read_response(res, 300_000)
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 404, 410):
            return ""
        return None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    if ctype.startswith("image/"):
        return endpoint
    try:
        if "json" not in ctype and not body.lstrip().startswith(b"{"):
            return ""
        payload = json.loads(body.decode("utf-8", "replace"))
    except json.JSONDecodeError:
        return ""
    if not isinstance(payload, dict):
        return ""
    return _absolute_image(payload.get("imageUrl"))


def _attach_species_images(birds: list[dict], origin: str) -> None:
    if not origin or not birds:
        return
    names = _species_needing_art(birds)
    resolved: dict[str, str] = {}
    uncached: list[str] = []
    for sci in names:
        cached = _cache_get(sci)
        if cached is None:
            uncached.append(sci)
        else:
            resolved[sci] = cached
    fetch = uncached[:_IMAGE_LOOKUP_LIMIT]
    if fetch:
        batch: dict[str, str] | None = None
        unsupported = False
        try:
            batch = _lookup_batch(origin, fetch, _IMAGE_TIMEOUT)
        except _BatchUnsupported:
            unsupported = True
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
            batch = None
        if batch is not None:
            for sci, url in batch.items():
                _cache_put(sci, url)
                resolved[sci] = url
        elif unsupported:
            for sci in fetch[:_IMAGE_GET_LIMIT]:
                url = _lookup_one(origin, sci, _IMAGE_TIMEOUT)
                if url is None:
                    continue
                _cache_put(sci, url)
                resolved[sci] = url
    for bird in birds:
        sci = str(bird.get("scientificName") or "").strip()
        if not sci or sci not in resolved or _absolute_image(bird.get("image")):
            continue
        bird["image"] = resolved[sci]


def fetch_recent(base: str, timeout: float = 4) -> tuple[list[dict], int | None, str]:
    last_error = ""
    origin = ""
    raw = (base or "").strip()
    if raw:
        parts = urllib.parse.urlsplit(raw if "://" in raw else "http://" + raw)
        origin = urllib.parse.urlunsplit((parts.scheme or "http", parts.netloc, "", "", "")).rstrip("/")
    for url in candidate_urls(base)[:4]:
        req = urllib.request.Request(url, headers={"User-Agent": "DalewoodHomeTab/1.0", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                ctype = res.headers.get("Content-Type", "")
                body = res.read(1_000_000)
            if "json" not in ctype and not body.lstrip().startswith((b"{", b"[")):
                continue
            payload = json.loads(body.decode("utf-8", "replace"))
            birds, today = parse_any(payload)
            if birds:
                _attach_species_images(birds, origin)
                return birds, today, ""
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError) as exc:
            last_error = str(exc)
            continue
    if last_error:
        return [], None, "BirdNET did not send a list of recent birds. The full page still opens."
    return [], None, ""
