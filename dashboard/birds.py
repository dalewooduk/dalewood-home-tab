"""Recent detections from Birdy, BirdNET-Pi, or BirdNET-Go.

The owner's Birdy page is shown full screen. This module only looks for a
small JSON feed so the home screen can name the latest bird. If nothing
answers, the card says so and the full page still opens.
"""

from __future__ import annotations

import json
import re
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
                for bird in birds:
                    sci = bird.get("scientificName") or ""
                    if origin and sci and not bird.get("image"):
                        bird["image"] = origin + "/api/images/" + urllib.parse.quote(sci)
                return birds, today, ""
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
            last_error = str(exc)
            continue
    if last_error:
        return [], None, "BirdNET did not send a list of recent birds. The full page still opens."
    return [], None, ""
