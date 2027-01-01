"""Aircraft photos for the Flight Radar tile.

Looks up a real picture of the airframe from the free Planespotters.net photo
API, then a Wikipedia / Wikimedia picture of the aircraft type. Thumbnails are
fetched on this Pi, shrunk, and kept in a small memory cache so the browser
never talks to those sites and a 1 GB Pi cannot fill up. Nothing here needs
an API key.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import images

USER_AGENT = "DalewoodHomeTab/1.0.19 (+https://github.com/dalewooduk/dalewood-home-tab)"
PHOTO_TIMEOUT = 3.5
META_TTL = 6 * 60 * 60
MISS_TTL = 20 * 60
META_CAP = 48
THUMB_CAP = 16
THUMB_MAX_BYTES = 900_000
DOWNLOAD_MAX_BYTES = 1_800_000
THUMB_W = 640
THUMB_H = 400

_HEX_RE = re.compile(r"^~?[0-9a-fA-F]{1,8}$")
_REG_RE = re.compile(r"^[A-Z0-9-]{2,12}$")
_TYPE_RE = re.compile(r"^[A-Z0-9]{2,8}$")

_ALLOWED_HOSTS = {
    "api.planespotters.net",
    "t.plnspttrs.net",
    "cdn.planespotters.net",
    "www.planespotters.net",
    "en.wikipedia.org",
    "commons.wikimedia.org",
    "upload.wikimedia.org",
    "thumb.wikimedia.org",
}

# ICAO type codes mapped to Wikipedia pages that usually have a clear photo.
_TYPE_PAGES = {
    "EUFI": "Eurofighter Typhoon",
    "TYP": "Eurofighter Typhoon",
    "A400": "Airbus A400M Atlas",
    "A40M": "Airbus A400M Atlas",
    "C17": "Boeing C-17 Globemaster III",
    "C17A": "Boeing C-17 Globemaster III",
    "HAWK": "BAE Systems Hawk",
    "F15": "McDonnell Douglas F-15 Eagle",
    "F15E": "McDonnell Douglas F-15 Eagle",
    "F35": "Lockheed Martin F-35 Lightning II",
    "F35A": "Lockheed Martin F-35 Lightning II",
    "F35B": "Lockheed Martin F-35 Lightning II",
    "H47": "Boeing CH-47 Chinook",
    "CH47": "Boeing CH-47 Chinook",
    "B738": "Boeing 737 Next Generation",
    "B737": "Boeing 737 Next Generation",
    "B38M": "Boeing 737 MAX",
    "A320": "Airbus A320 family",
    "A20N": "Airbus A320neo family",
    "A319": "Airbus A320 family",
    "A321": "Airbus A320 family",
    "A21N": "Airbus A320neo family",
    "A359": "Airbus A350",
    "A35K": "Airbus A350",
    "B77W": "Boeing 777",
    "B772": "Boeing 777",
    "B77L": "Boeing 777",
    "B789": "Boeing 787 Dreamliner",
    "B788": "Boeing 787 Dreamliner",
    "B78X": "Boeing 787 Dreamliner",
    "E190": "Embraer E-Jet family",
    "E195": "Embraer E-Jet family",
    "AT76": "ATR 72",
    "AT75": "ATR 72",
    "AT72": "ATR 72",
    "DH8D": "De Havilland Canada Dash 8",
    "DH8C": "De Havilland Canada Dash 8",
    "A332": "Airbus A330",
    "A333": "Airbus A330",
    "A339": "Airbus A330neo",
    "A388": "Airbus A380",
    "B744": "Boeing 747",
    "C130": "Lockheed C-130 Hercules",
    "C30J": "Lockheed Martin C-130J Super Hercules",
    "K35R": "Boeing KC-135 Stratotanker",
    "H145": "Airbus Helicopters H145",
    "H135": "Airbus Helicopters H135",
}

_PREFIX_PAGES = (
    ("EUFI", "Eurofighter Typhoon"),
    ("A400", "Airbus A400M Atlas"),
    ("C17", "Boeing C-17 Globemaster III"),
    ("HAWK", "BAE Systems Hawk"),
    ("F35", "Lockheed Martin F-35 Lightning II"),
    ("F15", "McDonnell Douglas F-15 Eagle"),
    ("H47", "Boeing CH-47 Chinook"),
    ("B77", "Boeing 777"),
    ("B78", "Boeing 787 Dreamliner"),
    ("B74", "Boeing 747"),
    ("B73", "Boeing 737 Next Generation"),
    ("B38", "Boeing 737 MAX"),
    ("A35", "Airbus A350"),
    ("A33", "Airbus A330"),
    ("A32", "Airbus A320 family"),
    ("A31", "Airbus A320 family"),
    ("A20", "Airbus A320neo family"),
    ("A21", "Airbus A320neo family"),
    ("E19", "Embraer E-Jet family"),
    ("E29", "Embraer E-Jet E2 family"),
    ("AT7", "ATR 72"),
    ("AT4", "ATR 42"),
    ("DH8", "De Havilland Canada Dash 8"),
    ("C130", "Lockheed C-130 Hercules"),
    ("C30", "Lockheed Martin C-130J Super Hercules"),
)

_lock = threading.Lock()
_meta: dict[str, tuple[float, dict]] = {}
_thumbs: dict[str, tuple[float, bytes]] = {}
_inflight: dict[str, threading.Event] = {}
_fetch_impl = None  # tests replace this


def type_page(icao_type: str, military: bool = False) -> str:
    code = (icao_type or "").upper().replace("-", "").replace(" ", "")
    if military and code in {"A332", "A333", "A330", "A339"}:
        return "Airbus A330 MRTT"
    if code in _TYPE_PAGES:
        return _TYPE_PAGES[code]
    for prefix, page in _PREFIX_PAGES:
        if code.startswith(prefix):
            if military and prefix == "A33":
                return "Airbus A330 MRTT"
            return page
    return ""


def clean_hex(value: str) -> str:
    text = str(value or "").strip()
    if not _HEX_RE.fullmatch(text):
        return ""
    return text.lower()


def clean_reg(value: str) -> str:
    text = str(value or "").strip().upper().replace(" ", "")
    if not _REG_RE.fullmatch(text):
        return ""
    return text


def clean_type(value: str) -> str:
    text = str(value or "").strip().upper().replace("-", "").replace(" ", "")
    if not _TYPE_RE.fullmatch(text):
        return ""
    return text


def cache_key(hex_id: str = "", registration: str = "", icao_type: str = "", military: bool = False) -> str:
    return "|".join((
        clean_hex(hex_id),
        clean_reg(registration),
        clean_type(icao_type),
        "1" if military else "0",
    ))


def photo_query(hex_id: str = "", registration: str = "", icao_type: str = "", military: bool = False) -> str:
    params = {}
    hex_clean = clean_hex(hex_id)
    reg_clean = clean_reg(registration)
    type_clean = clean_type(icao_type)
    if hex_clean:
        params["hex"] = hex_clean
    if reg_clean:
        params["reg"] = reg_clean
    if type_clean:
        params["type"] = type_clean
    if military:
        params["mil"] = "1"
    return urllib.parse.urlencode(params)


def host_allowed(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    return host in _ALLOWED_HOSTS


def parse_planespotters(payload: dict) -> dict:
    photos = payload.get("photos") if isinstance(payload, dict) else None
    if not isinstance(photos, list) or not photos:
        return {}
    item = photos[0] if isinstance(photos[0], dict) else {}
    large = item.get("thumbnail_large") if isinstance(item.get("thumbnail_large"), dict) else {}
    small = item.get("thumbnail") if isinstance(item.get("thumbnail"), dict) else {}
    src = str(large.get("src") or small.get("src") or "").strip()
    if not src or not host_allowed(src):
        return {}
    photographer = str(item.get("photographer") or "").strip()
    link = str(item.get("link") or "").strip()
    if link and not host_allowed(link) and not link.startswith("https://www.planespotters.net/"):
        link = ""
    return {
        "ok": True,
        "source": "planespotters",
        "imageUrl": src,
        "photographer": photographer,
        "credit": ("Photo: " + photographer) if photographer else "Photo: Planespotters.net",
        "link": link,
        "kind": "airframe",
    }


def _wiki_thumb(url: str) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    # Wikipedia REST thumbs are often 330px. 500px and 960px are allowed sizes.
    rewritten = re.sub(r"/\d+px-", "/960px-", text, count=1)
    return rewritten if host_allowed(rewritten) else text


def parse_wikipedia_summary(payload: dict) -> dict:
    if not isinstance(payload, dict):
        return {}
    thumb = payload.get("thumbnail") if isinstance(payload.get("thumbnail"), dict) else {}
    original = payload.get("originalimage") if isinstance(payload.get("originalimage"), dict) else {}
    src = _wiki_thumb(str(thumb.get("source") or ""))
    if not src:
        src = str(original.get("source") or "").strip()
    if not src or not host_allowed(src):
        return {}
    title = str(payload.get("title") or payload.get("displaytitle") or "").strip()
    return {
        "ok": True,
        "source": "wikipedia",
        "imageUrl": src,
        "photographer": "",
        "credit": "Photo: Wikimedia Commons",
        "link": str(payload.get("content_urls", {}).get("desktop", {}).get("page") or ""),
        "kind": "type",
        "typeName": title,
    }


def _cache_get(store: dict, key: str, ttl: float):
    now = time.time()
    with _lock:
        item = store.get(key)
        if not item:
            return None
        stored, value = item
        age_limit = ttl
        if isinstance(value, dict) and not value.get("ok"):
            age_limit = MISS_TTL
        if now - stored > age_limit:
            store.pop(key, None)
            return None
        store[key] = (now, value)  # LRU touch
        if isinstance(value, dict):
            return dict(value)
        return value


def _cache_put(store: dict, key: str, value, cap: int) -> None:
    with _lock:
        store[key] = (time.time(), value if not isinstance(value, dict) else dict(value))
        extra = len(store) - cap
        if extra > 0:
            oldest = sorted(store.items(), key=lambda kv: kv[1][0])[:extra]
            for old_key, _item in oldest:
                store.pop(old_key, None)


def cache_sizes() -> dict:
    with _lock:
        return {"meta": len(_meta), "thumbs": len(_thumbs)}


def clear_cache() -> None:
    with _lock:
        _meta.clear()
        _thumbs.clear()
        _inflight.clear()


def _http_get(url: str, timeout: float, max_bytes: int, accept: str) -> tuple[bytes, str]:
    if _fetch_impl is not None:
        return _fetch_impl(url, timeout, max_bytes, accept)
    if not host_allowed(url):
        raise ValueError("That picture address is not allowed.")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        final = res.geturl()
        if final and not host_allowed(final):
            raise ValueError("That picture address is not allowed.")
        data = res.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("The picture was too large.")
        return data, str(res.headers.get("Content-Type") or "")


def _get_json(url: str) -> dict:
    raw, _ctype = _http_get(url, PHOTO_TIMEOUT, 250_000, "application/json")
    payload = json.loads(raw.decode("utf-8", "replace"))
    return payload if isinstance(payload, dict) else {}


def _planespotters_lookup(hex_id: str, registration: str) -> dict:
    urls = []
    if hex_id and not hex_id.startswith("~"):
        urls.append("https://api.planespotters.net/pub/photos/hex/" + urllib.parse.quote(hex_id))
    if registration:
        urls.append("https://api.planespotters.net/pub/photos/reg/" + urllib.parse.quote(registration))
    last_error = None
    saw_answer = False
    for url in urls:
        try:
            payload = _get_json(url)
            saw_answer = True
            parsed = parse_planespotters(payload)
            if parsed:
                return parsed
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError) as exc:
            last_error = exc
            continue
    if last_error and not saw_answer:
        raise last_error
    return {}


def _wikipedia_lookup(icao_type: str, military: bool) -> dict:
    page = type_page(icao_type, military)
    if not page:
        return {}
    url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(page.replace(" ", "_"))
    payload = _get_json(url)
    parsed = parse_wikipedia_summary(payload)
    if parsed:
        parsed["typeName"] = page
    return parsed


def lookup(hex_id: str = "", registration: str = "", icao_type: str = "", military: bool = False) -> dict:
    """Find photo metadata. Never raises: a miss becomes an SVG fallback."""
    hex_clean = clean_hex(hex_id)
    reg_clean = clean_reg(registration)
    type_clean = clean_type(icao_type)
    key = cache_key(hex_clean, reg_clean, type_clean, military)
    cached = _cache_get(_meta, key, META_TTL)
    if cached is not None:
        return cached

    wait_event = None
    mine = False
    with _lock:
        existing = _inflight.get(key)
        if existing is None:
            wait_event = threading.Event()
            _inflight[key] = wait_event
            mine = True
        else:
            wait_event = existing
    if not mine:
        wait_event.wait(PHOTO_TIMEOUT * 3 + 1)
        cached = _cache_get(_meta, key, META_TTL)
        if cached is not None:
            return cached

    result = {
        "ok": False,
        "source": "svg",
        "imageUrl": "",
        "photographer": "",
        "credit": "",
        "link": "",
        "kind": "svg",
        "typeName": type_page(type_clean, military),
        "hex": hex_clean,
        "registration": reg_clean,
        "type": type_clean,
    }
    offline = False
    try:
        try:
            found = _planespotters_lookup(hex_clean, reg_clean)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError):
            found = {}
            offline = True
        if not found and not offline:
            try:
                found = _wikipedia_lookup(type_clean, military)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError):
                found = {}
                offline = True
        if found:
            result.update(found)
            result["ok"] = True
            result["hex"] = hex_clean
            result["registration"] = reg_clean
            result["type"] = type_clean
        elif offline:
            result["error"] = "offline"
    finally:
        _cache_put(_meta, key, result, META_CAP)
        with _lock:
            event = _inflight.pop(key, None)
        if event:
            event.set()
    return dict(result)


def _shrink(data: bytes) -> bytes:
    if not data:
        return data
    shrunk = images.shrink_jpeg(data, max_w=THUMB_W, max_h=THUMB_H, quality=78)
    if shrunk and len(shrunk) <= THUMB_MAX_BYTES:
        return shrunk
    if len(data) <= THUMB_MAX_BYTES:
        return data
    return shrunk or data[:THUMB_MAX_BYTES]


def thumbnail(hex_id: str = "", registration: str = "", icao_type: str = "", military: bool = False) -> tuple[bytes, dict]:
    meta = lookup(hex_id, registration, icao_type, military)
    if not meta.get("ok") or not meta.get("imageUrl"):
        return b"", meta
    key = cache_key(hex_id, registration, icao_type, military)
    cached = _cache_get(_thumbs, key, META_TTL)
    if isinstance(cached, (bytes, bytearray)) and cached:
        return bytes(cached), meta
    url = str(meta.get("imageUrl") or "")
    try:
        raw, ctype = _http_get(url, PHOTO_TIMEOUT, DOWNLOAD_MAX_BYTES, "image/jpeg,image/*;q=0.8")
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return b"", meta
    if not raw or (ctype and "json" in ctype):
        return b"", meta
    jpeg = _shrink(raw)
    if jpeg:
        _cache_put(_thumbs, key, jpeg, THUMB_CAP)
    return jpeg, meta


def local_photo_url(hex_id: str = "", registration: str = "", icao_type: str = "", military: bool = False) -> str:
    query = photo_query(hex_id, registration, icao_type, military)
    return "/media/aircraft" + (("?" + query) if query else "")
