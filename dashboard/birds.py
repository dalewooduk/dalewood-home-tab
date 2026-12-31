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


def _date(item: dict) -> str:
    for key in ("date", "Date"):
        value = item.get(key)
        if isinstance(value, str) and len(value) >= 10 and value[4] == "-":
            return value[:10]
    for key in ("timestamp", "detectedAt", "dateTime", "createdAt", "lastSeen", "lastHeard"):
        value = str(item.get(key) or "")
        if len(value) >= 10 and value[4] == "-":
            return value[:10]
    return ""


def _clip_name(item: dict) -> str:
    for key in ("fileName", "File_Name", "filename", "clipName", "Clip_Name", "audioFile", "clip"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            name = value.strip().replace("\\", "/").rsplit("/", 1)[-1]
            if safe_clip_file(name):
                return name
    return ""


def _clip_id(item: dict) -> str:
    for key in ("id", "ID", "detectionId", "noteId"):
        value = item.get(key)
        if value is None or value == "":
            continue
        text = str(value).strip()
        if safe_clip_id(text):
            return text
    return ""


def _count(item: dict) -> int | None:
    for key in ("count", "detections", "totalDetections", "n", "allTimeDetections"):
        raw = item.get(key)
        if isinstance(raw, bool) or raw is None or raw == "":
            continue
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value >= 0:
            return value
    return None


def _last_heard(item: dict) -> str:
    for key in ("lastHeard", "lastSeen", "lastDetection"):
        value = item.get(key)
        if isinstance(value, dict):
            stamp = " ".join(part for part in (_date(value), _when(value)) if part).strip()
            if stamp:
                return stamp
        if isinstance(value, str) and value.strip():
            text = value.strip()
            pretty = _pretty_time(text)
            date = text[:10] if len(text) >= 10 and text[4] == "-" else ""
            if date and pretty and pretty != date:
                return f"{date} {pretty}"
            return pretty or text[:16]
    date = _date(item)
    clock = _when(item)
    return " ".join(part for part in (date, clock) if part)


_CLIP_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._':-]{0,180}\.(mp3|wav|flac|ogg|m4a)$", re.I)
_CLIP_ID = re.compile(r"^[0-9]{1,12}$")
_SCI_NAME = re.compile(r"^[A-Za-z][A-Za-z .'-]{0,80}$")
QUERY_MAX = 80
RESULT_CAP = 40
SPECIES_LOOKUP_CAP = 6


def safe_clip_file(name: str) -> bool:
    text = (name or "").strip()
    return bool(text) and ".." not in text and "/" not in text and "\\" not in text and bool(_CLIP_FILE.match(text))


def safe_clip_id(value: str) -> bool:
    return bool(_CLIP_ID.match((value or "").strip()))


def safe_scientific_name(value: str) -> bool:
    return bool(_SCI_NAME.match((value or "").strip()))


def normalize_query(raw: str) -> str:
    text = re.sub(r"\s+", " ", str(raw or "").strip())
    text = "".join(ch for ch in text if ch.isprintable())
    return text[:QUERY_MAX]


def matches_query(item: dict, query: str) -> bool:
    needle = normalize_query(query).casefold()
    if not needle:
        return True
    hay = " ".join(
        str(item.get(key) or "")
        for key in ("name", "commonName", "scientificName", "title", "body")
    ).casefold()
    return needle in hay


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
                "date": _date(item),
                "place": _place(item),
                "image": _image(item),
                "fileName": _clip_name(item),
                "id": _clip_id(item),
                "count": _count(item),
                "lastHeard": _last_heard(item),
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
                "date": _date(item),
                "kind": str(item.get("kind") or "heard"),
                "title": str(item.get("title") or name),
                "body": str(item.get("body") or ""),
                "place": _place(item),
                "image": _image(item),
                "fileName": _clip_name(item),
                "id": _clip_id(item),
                "count": _count(item),
                "lastHeard": _last_heard(item),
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


def clip_url(origin: str, file_name: str = "", clip_id: str = "") -> str:
    root = (origin or "").rstrip("/")
    if not root:
        return ""
    if file_name and safe_clip_file(file_name):
        return root + "/api/audio/" + urllib.parse.quote(file_name)
    if clip_id and safe_clip_id(clip_id):
        return root + "/api/v2/audio/" + clip_id
    return ""


def _json_request(url: str, timeout: float, payload: dict | None = None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"User-Agent": "DalewoodHomeTab/1.0", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            ctype = res.headers.get("Content-Type", "")
            body = res.read(1_000_000)
        if "json" not in ctype and not body.lstrip().startswith((b"{", b"[")):
            return None
        return json.loads(body.decode("utf-8", "replace"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError):
        return None


def _rows_from(payload) -> list[dict]:
    rows, _today = parse_detections(payload)
    return rows


def _birdy_species_catalog(origin: str, timeout: float) -> list[dict]:
    payload = _json_request(origin.rstrip("/") + "/api/likelihood/species", timeout)
    rows = payload.get("species") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    species = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        name = str(item.get("commonName") or item.get("name") or "").strip()
        sci = str(item.get("scientificName") or item.get("sci_name") or "").strip()
        if not name and not sci:
            continue
        species.append(
            {
                "name": name or sci,
                "scientificName": sci,
                "count": _count(item),
                "lastHeard": _last_heard(item),
                "date": _date(item) or str(item.get("lastSeen") or "")[:10],
            }
        )
    return species


def _birdy_species_detections(origin: str, scientific_name: str, timeout: float) -> list[dict]:
    if not safe_scientific_name(scientific_name):
        return []
    url = (
        origin.rstrip("/")
        + "/api/detections/species/"
        + urllib.parse.quote(scientific_name, safe="")
        + "?limit=24"
    )
    return _rows_from(_json_request(url, timeout))


def _birdy_summary(origin: str, timeout: float) -> dict[str, dict]:
    payload = _json_request(origin.rstrip("/") + "/api/detections/summary/today", timeout)
    rows = payload.get("species") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return {}
    stats = {}
    for item in rows:
        if not isinstance(item, dict):
            continue
        sci = str(item.get("scientificName") or "").strip()
        name = str(item.get("commonName") or item.get("name") or "").strip()
        key = sci or name
        if not key:
            continue
        stats[key] = {
            "count": _count(item),
            "lastHeard": _last_heard(item) or str(item.get("lastSeen") or ""),
        }
        if name:
            stats[name] = stats[key]
    return stats


def _birdnet_go_search(origin: str, query: str, timeout: float) -> list[dict]:
    payload = _json_request(
        origin.rstrip("/") + "/api/v2/search",
        timeout,
        {"species": query, "page": 1, "sortBy": "date_desc"},
    )
    rows = _rows_from(payload)
    if rows:
        return rows
    recent = _json_request(origin.rstrip("/") + "/api/v2/detections/recent?limit=80", timeout)
    return [row for row in _rows_from(recent) if matches_query(row, query)]


def _birdnet_go_recent(origin: str, timeout: float) -> list[dict]:
    payload = _json_request(origin.rstrip("/") + "/api/v2/detections/recent?limit=30", timeout)
    return _rows_from(payload)


def _dedupe(rows: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    unique = []
    for row in rows:
        key = (
            str(row.get("scientificName") or ""),
            str(row.get("name") or ""),
            str(row.get("date") or ""),
            str(row.get("time") or ""),
            str(row.get("fileName") or ""),
            str(row.get("id") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
        if len(unique) >= RESULT_CAP:
            break
    return unique


def _apply_species_stats(rows: list[dict], stats: dict[str, dict]) -> None:
    counts: dict[str, int] = {}
    latest: dict[str, str] = {}
    for row in rows:
        key = str(row.get("scientificName") or row.get("name") or "")
        if not key:
            continue
        counts[key] = counts.get(key, 0) + 1
        stamp = str(row.get("lastHeard") or " ".join(part for part in (row.get("date"), row.get("time")) if part))
        if stamp and stamp > latest.get(key, ""):
            latest[key] = stamp
    for row in rows:
        sci = str(row.get("scientificName") or "")
        name = str(row.get("name") or "")
        info = stats.get(sci) or stats.get(name) or {}
        if row.get("count") is None:
            row["count"] = info.get("count") if info.get("count") is not None else counts.get(sci or name)
        if not row.get("lastHeard"):
            row["lastHeard"] = info.get("lastHeard") or latest.get(sci or name) or ""


def search(base: str, query: str = "", timeout: float = 4) -> dict:
    """Search Birdy / BirdNET-Go detections by common or scientific name.

    Empty query returns the recent feed so the Birdy screen is useful at once.
    Birdy has no free-text search box of its own, so matching species come from
    `/api/likelihood/species` and `/api/detections/species/:name`. BirdNET-Go
    uses `POST /api/v2/search`. If neither answers a query, recent detections
    are filtered here.
    """
    q = normalize_query(query)
    origin = origin_of(base)
    empty = {"ok": False, "query": q, "results": [], "species": [], "today": None, "error": "", "source": ""}
    if not origin:
        empty["error"] = "Birdy address is not set."
        return empty

    results: list[dict] = []
    species: list[dict] = []
    source = ""
    error = ""
    today = None
    stats: dict[str, dict] = {}

    catalog = _birdy_species_catalog(origin, timeout)
    if catalog:
        source = "birdy"
        stats.update({str(item.get("scientificName") or item.get("name")): item for item in catalog})
        stats.update({str(item.get("name") or ""): item for item in catalog if item.get("name")})

    if q:
        matched = [item for item in catalog if matches_query(item, q)][:SPECIES_LOOKUP_CAP]
        species = matched
        for item in matched:
            results.extend(_birdy_species_detections(origin, str(item.get("scientificName") or ""), timeout))
        today_rows, today, today_error = fetch_recent(base, timeout=timeout)
        results.extend(row for row in today_rows if matches_query(row, q))
        if today_error and not results:
            error = today_error
        go_rows = _birdnet_go_search(origin, q, timeout)
        if go_rows:
            source = source or "birdnet-go"
            results.extend(go_rows)
        if not results:
            notes = fetch_notifications(base, timeout=timeout)
            results.extend(note for note in notes if matches_query(note, q))
        if not results:
            pool = today_rows or _birdnet_go_recent(origin, timeout)
            results.extend(row for row in pool if matches_query(row, q))
    else:
        found, today, error = fetch_recent(base, timeout=timeout)
        notes = fetch_notifications(base, timeout=timeout)
        results = found or notes or _birdnet_go_recent(origin, timeout)
        if found:
            source = source or "birdy"
        elif results:
            source = source or "birdnet-go"
        summary = _birdy_summary(origin, timeout)
        stats.update(summary)
        species = catalog[:12]
        if not species:
            seen = set()
            for row in results:
                key = str(row.get("scientificName") or row.get("name") or "")
                if not key or key in seen:
                    continue
                seen.add(key)
                species.append(
                    {
                        "name": row.get("name") or key,
                        "scientificName": row.get("scientificName") or "",
                        "count": row.get("count"),
                        "lastHeard": row.get("lastHeard") or "",
                    }
                )

    results = _dedupe(results)
    if results:
        _attach_species_images(results, origin)
        _apply_species_stats(results, stats)
        error = ""
    elif not error:
        error = "Birdy did not send any matching birds." if q else "Birdy did not send a list of recent birds."
    return {
        "ok": bool(results),
        "query": q,
        "results": results,
        "species": species,
        "today": today,
        "error": error,
        "source": source,
    }
