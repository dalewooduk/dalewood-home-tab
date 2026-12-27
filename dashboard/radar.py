"""Nearby aircraft for the Home Flight Radar tile.

Positions come from the free ADS-B feeds at adsb.lol, with airplanes.live as a
fallback. Routes come from adsb.lol and adsbdb, and are remembered in memory
so the same callsign is not asked for twice. Nothing here needs an API key.
"""

from __future__ import annotations

import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_LAT = 54.294
DEFAULT_LON = -0.840
RADIUS_NM = 40
CACHE_SECONDS = 18
ROUTE_TTL = 6 * 60 * 60
ROUTE_CAP = 80
AIRCRAFT_CAP = 40

# ICAO type prefixes grouped into the silhouettes the Home tile can draw.
_WIDE = ("A30", "A31", "A33", "A34", "A35", "A38", "B74", "B76", "B77", "B78", "MD11", "IL96", "A3ST", "BLCF")
_NARROW = ("A18", "A19", "A20", "A21", "A22", "BCS", "BCS1", "BCS3", "B71", "B72", "B73", "B75", "MD8", "MD9", "E190", "E195", "E290", "E295")
_REGIONAL = ("E70", "E75", "CRJ", "CRJX", "E45", "E145", "RJ1", "ARJ", "SU9", "B46")
_TURBO = ("AT4", "AT5", "AT7", "DH8", "DHC", "SF34", "SB20", "JS31", "JS32", "BE20", "B190", "C208", "PC12", "TBM", "SW4")
_BIZ = ("GLF", "GLEX", "GL5T", "CL30", "CL35", "CL60", "C25", "C56", "C68", "C700", "E50", "E55", "FA7", "FA8", "LJ", "H25", "BE40", "PRM1")
_FIGHTER = ("EUFI", "F16", "F15", "F18", "F22", "F35", "HAWK", "TOR", "TYP", "JAS", "MIG", "SU27", "SU30", "SU35", "F5", "A10", "T38")
_MIL_TRANSPORT = ("C130", "C30J", "A400", "C17", "C5", "C27", "K35", "KC10", "KC46", "A332", " Voyager", "E3", "E7", "P8", "P3", "C160", "ANK", "IL76")
_HELI = ("H60", "H64", "H47", "H135", "H145", "H125", "H160", "EC", "EH10", "A109", "A139", "A169", "A189", "AS32", "AS35", "AS50", "AS65", "B06", "B407", "B429", "R44", "R66", "S76", "S92", "NH90", "LYNX", "WILD", "PUMA", "GAZL")

_lock = threading.Lock()
_cache: dict = {"at": 0.0, "payload": None, "key": ""}
_routes: dict[str, tuple[float, dict]] = {}
_fetch_lock = threading.Lock()


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlmb = math.radians(lon2 - lon1)
    y = math.sin(dlmb) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlmb)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass_point(degrees: float) -> str:
    names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return names[int((float(degrees) % 360) / 45 + 0.5) % 8]


def knots_to_mph(knots: float | None) -> float | None:
    if knots is None:
        return None
    return float(knots) * 1.150779


def aircraft_class(icao_type: str, military: bool = False) -> str:
    code = (icao_type or "").upper().replace("-", "").replace(" ", "")
    if not code:
        return "fighter" if military else "narrowbody"
    for prefix in _HELI:
        if code.startswith(prefix):
            return "helicopter"
    for prefix in _FIGHTER:
        if code.startswith(prefix):
            return "fighter"
    for prefix in _MIL_TRANSPORT:
        if prefix.strip() and code.startswith(prefix.strip()):
            return "military"
    if military and code.startswith(("C1", "C2", "C5", "A40", "K35", "KC")):
        return "military"
    for prefix in _WIDE:
        if code.startswith(prefix):
            return "widebody"
    for prefix in _TURBO:
        if code.startswith(prefix):
            return "turboprop"
    for prefix in _BIZ:
        if code.startswith(prefix):
            return "bizjet"
    for prefix in _REGIONAL:
        if code.startswith(prefix):
            return "regional"
    for prefix in _NARROW:
        if code.startswith(prefix):
            return "narrowbody"
    if military:
        return "fighter"
    return "narrowbody"


def is_military(item: dict) -> bool:
    try:
        flags = int(item.get("dbFlags") or 0)
    except (TypeError, ValueError):
        flags = 0
    if flags & 1:
        return True
    blob = " ".join(str(item.get(key) or "") for key in ("flight", "r", "t", "desc", "ownOp", "category")).upper()
    markers = ("RAF", "RRF", "RRR", "ASCOT", "NATO", "GAF", "CFC", "CNV", "RCH", "PAT", "IAM", "BAF", "HAF")
    call = str(item.get("flight") or "").strip().upper()
    if any(call.startswith(mark) for mark in markers):
        return True
    kind = aircraft_class(str(item.get("t") or ""), False)
    if kind in {"fighter", "military"}:
        return True
    return "MIL" in blob


def _num(value) -> float | None:
    if value is None or value == "" or value == "ground":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_aircraft(item: dict, lat: float, lon: float) -> dict | None:
    if not isinstance(item, dict):
        return None
    ac_lat = _num(item.get("lat"))
    ac_lon = _num(item.get("lon"))
    if ac_lat is None or ac_lon is None:
        return None
    alt_raw = item.get("alt_baro")
    on_ground = alt_raw == "ground" or item.get("alt_baro") == "ground"
    alt = None if on_ground else _num(alt_raw)
    if alt is None and not on_ground:
        alt = _num(item.get("alt_geom"))
    gs = _num(item.get("gs"))
    track = _num(item.get("track"))
    if track is None:
        track = _num(item.get("true_heading") or item.get("mag_heading"))
    rate = _num(item.get("baro_rate") or item.get("geom_rate"))
    dist = _num(item.get("dst"))
    if dist is not None:
        dist_mi = dist * 1.150779
    else:
        dist_mi = haversine_miles(lat, lon, ac_lat, ac_lon)
    bearing = _num(item.get("dir"))
    if bearing is None:
        bearing = bearing_deg(lat, lon, ac_lat, ac_lon)
    military = is_military(item)
    icao_type = str(item.get("t") or "").strip().upper()
    callsign = str(item.get("flight") or item.get("hex") or "").strip().upper()
    if rate is None:
        phase = "cruising"
    elif rate > 250:
        phase = "climbing"
    elif rate < -250:
        phase = "descending"
    else:
        phase = "cruising"
    if on_ground:
        phase = "ground"
    return {
        "hex": str(item.get("hex") or "").strip().lower(),
        "callsign": callsign,
        "registration": str(item.get("r") or "").strip().upper(),
        "type": icao_type,
        "lat": round(ac_lat, 5),
        "lon": round(ac_lon, 5),
        "altitudeFt": None if alt is None else int(round(alt)),
        "speedKt": None if gs is None else round(gs, 1),
        "speedMph": None if gs is None else int(round(knots_to_mph(gs))),
        "heading": None if track is None else int(round(track)) % 360,
        "verticalRate": None if rate is None else int(round(rate)),
        "phase": phase,
        "onGround": bool(on_ground),
        "distanceMi": round(dist_mi, 1),
        "bearing": int(round(bearing)) % 360,
        "bearingLabel": compass_point(bearing),
        "military": military,
        "category": aircraft_class(icao_type, military),
        "squawk": str(item.get("squawk") or ""),
        "seen": _num(item.get("seen")),
    }


def pick_featured(aircraft: list[dict]) -> dict | None:
    """Nearest military aircraft wins. Otherwise the nearest airborne flight."""
    flying = [item for item in aircraft if item and not item.get("onGround")]
    pool = flying or list(aircraft)
    if not pool:
        return None
    military = [item for item in pool if item.get("military")]
    chosen = military or pool
    return min(chosen, key=lambda item: (float(item.get("distanceMi") or 1e9), str(item.get("callsign") or "")))


def parse_feed(payload: dict, lat: float, lon: float) -> list[dict]:
    rows = []
    raw = []
    if isinstance(payload, dict):
        raw = payload.get("ac") or payload.get("aircraft") or []
    if not isinstance(raw, list):
        return []
    for item in raw:
        parsed = parse_aircraft(item, lat, lon)
        if parsed:
            rows.append(parsed)
    rows.sort(key=lambda item: (0 if item.get("military") else 1, float(item.get("distanceMi") or 1e9)))
    return rows[:AIRCRAFT_CAP]


def parse_route_adsblol(payload, callsign: str) -> dict:
    rows = payload if isinstance(payload, list) else []
    wanted = (callsign or "").strip().upper()
    chosen = None
    for item in rows:
        if isinstance(item, dict) and str(item.get("callsign") or "").strip().upper() == wanted:
            chosen = item
            break
    if chosen is None and rows and isinstance(rows[0], dict):
        chosen = rows[0]
    if not chosen:
        return {}
    airports = chosen.get("_airports") if isinstance(chosen.get("_airports"), list) else []
    origin = airports[0] if airports else {}
    dest = airports[-1] if len(airports) > 1 else {}
    iata = str(chosen.get("_airport_codes_iata") or "")
    parts = [part for part in iata.replace(" ", "").split("-") if part]
    return {
        "origin": (origin.get("iata") or (parts[0] if parts else "") or "").upper(),
        "destination": (dest.get("iata") or (parts[-1] if len(parts) > 1 else "") or "").upper(),
        "originCity": origin.get("location") or origin.get("name") or "",
        "destinationCity": dest.get("location") or dest.get("name") or "",
        "airline": chosen.get("airline_code") or "",
        "airlineName": "",
        "plausible": bool(chosen.get("plausible", True)),
    }


def parse_route_adsbdb(payload: dict) -> dict:
    response = payload.get("response") if isinstance(payload, dict) else None
    route = response.get("flightroute") if isinstance(response, dict) else None
    if not isinstance(route, dict):
        return {}
    origin = route.get("origin") if isinstance(route.get("origin"), dict) else {}
    dest = route.get("destination") if isinstance(route.get("destination"), dict) else {}
    airline = route.get("airline") if isinstance(route.get("airline"), dict) else {}
    return {
        "origin": str(origin.get("iata_code") or origin.get("icao_code") or "").upper(),
        "destination": str(dest.get("iata_code") or dest.get("icao_code") or "").upper(),
        "originCity": origin.get("municipality") or origin.get("name") or "",
        "destinationCity": dest.get("municipality") or dest.get("name") or "",
        "airline": airline.get("icao") or airline.get("iata") or "",
        "airlineName": airline.get("name") or "",
        "plausible": True,
    }


def fallback_route(flight: dict) -> dict:
    if flight.get("military"):
        return {
            "origin": "",
            "destination": "",
            "originCity": "Military",
            "destinationCity": "Priority traffic",
            "airline": "",
            "airlineName": "Military",
            "plausible": False,
        }
    return {
        "origin": "",
        "destination": "",
        "originCity": "Route unknown",
        "destinationCity": "",
        "airline": "",
        "airlineName": "",
        "plausible": False,
    }


def _get_json(url: str, timeout: float = 8, data: bytes | None = None) -> dict | list:
    headers = {"User-Agent": "DalewoodHomeTab/1.0", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read().decode("utf-8", "replace"))


def fetch_positions(lat: float, lon: float, radius_nm: int = RADIUS_NM) -> tuple[list[dict], str]:
    urls = (
        f"https://api.adsb.lol/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{int(radius_nm)}",
        f"https://api.airplanes.live/v2/point/{lat:.4f}/{lon:.4f}/{int(radius_nm)}",
    )
    last_error = ""
    for url in urls:
        try:
            payload = _get_json(url, timeout=8)
            if isinstance(payload, dict):
                return parse_feed(payload, lat, lon), ""
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError) as exc:
            last_error = str(exc)
            continue
    return [], last_error or "The radar feed did not answer."


def _route_cache_get(callsign: str) -> dict | None:
    now = time.time()
    with _lock:
        item = _routes.get(callsign)
        if not item:
            return None
        stored, route = item
        if now - stored > ROUTE_TTL:
            _routes.pop(callsign, None)
            return None
        return dict(route)


def _route_cache_put(callsign: str, route: dict) -> None:
    with _lock:
        _routes[callsign] = (time.time(), dict(route))
        extra = len(_routes) - ROUTE_CAP
        if extra > 0:
            oldest = sorted(_routes.items(), key=lambda kv: kv[1][0])[:extra]
            for key, _item in oldest:
                _routes.pop(key, None)


def lookup_route(callsign: str, lat: float, lon: float, military: bool = False) -> dict:
    ident = (callsign or "").strip().upper()
    if not ident:
        return fallback_route({"military": military})
    cached = _route_cache_get(ident)
    if cached is not None:
        return cached
    route: dict = {}
    try:
        body = json.dumps({"planes": [{"callsign": ident, "lat": lat, "lng": lon}]}).encode("utf-8")
        payload = _get_json("https://api.adsb.lol/api/0/routeset", timeout=7, data=body)
        route = parse_route_adsblol(payload, ident)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError):
        route = {}
    if not route.get("origin") or not route.get("destination"):
        try:
            payload = _get_json("https://api.adsbdb.com/v0/callsign/" + urllib.parse.quote(ident), timeout=7)
            extra = parse_route_adsbdb(payload if isinstance(payload, dict) else {})
            if extra:
                route = extra
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError):
            pass
    if not route.get("origin") and not route.get("destination"):
        route = fallback_route({"military": military})
    _route_cache_put(ident, route)
    return route


def miles_to_nm(miles: float) -> int:
    return max(10, int(round(float(miles) / 1.150779)))


def snapshot(lat: float, lon: float, *, demo: bool = False, radius_nm: int | None = None) -> dict:
    if demo:
        from . import demo as demo_mod

        return demo_mod.radar()
    radius = int(radius_nm or RADIUS_NM)
    key = f"{lat:.3f},{lon:.3f},{radius}"
    now = time.time()
    with _lock:
        cached = _cache.get("payload")
        if cached and _cache.get("key") == key and now - float(_cache.get("at") or 0) < CACHE_SECONDS:
            return cached
    if not _fetch_lock.acquire(blocking=False):
        with _lock:
            return _cache.get("payload") or {"ok": False, "aircraft": [], "featured": None, "nearby": 0, "error": ""}
    try:
        aircraft, error = fetch_positions(lat, lon, radius)
        featured = pick_featured(aircraft)
        route = {}
        if featured:
            route = lookup_route(featured.get("callsign") or "", featured.get("lat") or lat, featured.get("lon") or lon, bool(featured.get("military")))
            featured = dict(featured)
            featured["route"] = route
        payload = {
            "ok": bool(aircraft) or not error,
            "nearby": len(aircraft),
            "aircraft": aircraft,
            "featured": featured,
            "error": "" if aircraft else (error or ""),
            "lat": lat,
            "lon": lon,
            "source": "adsb",
        }
        with _lock:
            _cache["at"] = time.time()
            _cache["payload"] = payload
            _cache["key"] = key
        return payload
    finally:
        _fetch_lock.release()


def clear_cache() -> None:
    with _lock:
        _cache["at"] = 0.0
        _cache["payload"] = None
        _cache["key"] = ""
        _routes.clear()
    try:
        from . import aircraft_photos

        aircraft_photos.clear_cache()
    except Exception:
        pass
