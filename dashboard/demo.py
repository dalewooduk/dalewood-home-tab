"""Fixed sample readings so the screens can be shown without the farm network."""

from __future__ import annotations

DEMO_CLOCK = "15:04"
DEMO_DATE_LINE = "Saturday"
DEMO_DATE_REST = "12 December"
DEMO_DATE_LONG = "Saturday 12 December"


def weather() -> dict:
    history = []
    temps = [1.8, 1.6, 1.4, 1.2, 1.1, 1.0, 1.2, 1.6, 2.1, 2.6, 3.0, 3.4, 3.6, 3.9, 4.1, 4.2]
    hours = [6, 7, 8, 9, 10, 11, 12, 13, 14, 14, 15, 15, 15, 15, 15, 15]
    for index, temp in enumerate(temps):
        history.append({"t": f"{hours[index]:02d}:{int(index % 2) * 30:02d}", "temp": temp})
    return {
        "ok": True,
        "source": "demo",
        "updated": "15:03",
        "place": "Cropton",
        "temp": 4.2,
        "feels": 1.1,
        "dew": 2.2,
        "condition": "Light rain",
        "icon": "rain",
        "high": 6,
        "low": 2,
        "highExact": 6.1,
        "lowExact": 1.8,
        "humidity": 87,
        "indoorTemp": 18.6,
        "indoorHumidity": 52,
        "pressure": 1008,
        "uv": 1,
        "uvLabel": "Low",
        "solar": 86,
        "rainRate": 0.4,
        "rainToday": 3.6,
        "windSpeed": 18,
        "windGust": 34,
        "windDeg": 247,
        "windDir": "WSW",
        "sunrise": "08:12",
        "sunset": "15:47",
        "hourly": [
            {"label": "Now", "temp": 4, "rain": 0.4, "code": "rain", "text": "Light rain"},
            {"label": "16:00", "temp": 4, "rain": 0.6, "code": "rain", "text": "Light rain"},
            {"label": "17:00", "temp": 4, "rain": 0.2, "code": "rain", "text": "Light rain"},
            {"label": "18:00", "temp": 3, "rain": 0, "code": "cloud", "text": "Cloudy"},
            {"label": "19:00", "temp": 3, "rain": 0, "code": "cloud", "text": "Cloudy"},
            {"label": "20:00", "temp": 2, "rain": 0, "code": "cloud", "text": "Cloudy"},
            {"label": "21:00", "temp": 2, "rain": 0, "code": "cloud", "text": "Cloudy"},
            {"label": "22:00", "temp": 2, "rain": 0, "code": "snow", "text": "Frosty"},
        ],
        "daily": [
            {"label": "Today", "high": 6, "low": 2, "code": "rain", "text": "Light rain", "rain": 3.6, "rainChance": 80, "wind": 18, "windDir": "WSW"},
            {"label": "Sun", "high": 5, "low": 1, "code": "cloud", "text": "Cloudy", "rain": 0.4, "rainChance": 30, "wind": 14, "windDir": "W"},
            {"label": "Mon", "high": 7, "low": 3, "code": "rain", "text": "Rain", "rain": 6.2, "rainChance": 75, "wind": 22, "windDir": "SW"},
            {"label": "Tue", "high": 4, "low": 0, "code": "snow", "text": "Frosty start", "rain": 1.1, "rainChance": 40, "wind": 12, "windDir": "NW"},
            {"label": "Wed", "high": 6, "low": 2, "code": "cloud-sun", "text": "Brighter", "rain": 0.0, "rainChance": 15, "wind": 10, "windDir": "N"},
        ],
        "history": history,
        "forecastSource": "ukmo",
        "error": "",
    }


def weather_history(metric: str = "temp", span: str = "24h") -> dict:
    hours = 24 if span != "7d" else 24 * 7
    step = 1 if span != "7d" else 3
    points = []
    for index in range(0, hours + 1, step):
        hour = index
        day = hour / 24
        wave = ((hour % 24) - 6) / 18
        temp = round(1.6 + 2.4 * max(0, min(1, wave)) + 0.4 * ((day % 3) - 1), 1)
        rain = round(0.2 + (0.6 if 10 <= (hour % 24) <= 16 else 0.0) + (0.3 if int(day) % 2 else 0), 1)
        wind = round(12 + 6 * abs(((hour % 12) / 12) - 0.5) * 2 + (day % 2), 1)
        label = f"{hour % 24:02d}:00" if span != "7d" else f"D{hour // 24 + 1} {hour % 24:02d}:00"
        value = {"temp": temp, "rain": rain, "wind": wind}.get(metric, temp)
        points.append({"t": label, "ts": index, "value": value, "temp": temp, "rain": rain, "wind": wind})
    units = {"temp": "°C", "rain": "mm/h", "wind": "km/h"}
    return {
        "ok": True,
        "metric": metric,
        "range": "7d" if span == "7d" else "24h",
        "unit": units.get(metric, ""),
        "source": "demo",
        "points": points,
        "error": "",
    }


def radar() -> dict:
    featured = {
        "hex": "4076e8",
        "callsign": "BAW142",
        "registration": "G-XWBA",
        "type": "A320",
        "lat": 54.34,
        "lon": -0.72,
        "altitudeFt": 34000,
        "speedKt": 445,
        "speedMph": 512,
        "heading": 315,
        "verticalRate": 0,
        "phase": "cruising",
        "onGround": False,
        "distanceMi": 6.4,
        "bearing": 45,
        "bearingLabel": "NE",
        "military": False,
        "category": "narrowbody",
        "route": {
            "origin": "LHR",
            "destination": "MAN",
            "originCity": "London",
            "destinationCity": "Manchester",
            "airline": "BAW",
            "airlineName": "British Airways",
            "plausible": True,
        },
    }
    military = {
        "hex": "43c6f3",
        "callsign": "RRR1234",
        "registration": "ZZ330",
        "type": "A332",
        "lat": 54.22,
        "lon": -0.91,
        "altitudeFt": 28000,
        "speedKt": 410,
        "speedMph": 472,
        "heading": 90,
        "verticalRate": -200,
        "phase": "cruising",
        "onGround": False,
        "distanceMi": 4.1,
        "bearing": 220,
        "bearingLabel": "SW",
        "military": True,
        "category": "military",
        "route": {
            "origin": "",
            "destination": "",
            "originCity": "Military",
            "destinationCity": "Priority traffic",
            "airline": "",
            "airlineName": "Royal Air Force",
            "plausible": False,
        },
    }
    other = {
        "hex": "400d8c",
        "callsign": "EZY81",
        "registration": "G-EZAB",
        "type": "A319",
        "lat": 54.41,
        "lon": -0.66,
        "altitudeFt": 22000,
        "speedKt": 380,
        "speedMph": 437,
        "heading": 180,
        "verticalRate": -800,
        "phase": "descending",
        "onGround": False,
        "distanceMi": 11.2,
        "bearing": 30,
        "bearingLabel": "NE",
        "military": False,
        "category": "narrowbody",
        "route": {
            "origin": "GLA",
            "destination": "BHX",
            "originCity": "Glasgow",
            "destinationCity": "Birmingham",
            "airline": "EZY",
            "airlineName": "easyJet",
            "plausible": True,
        },
    }
    aircraft = [military, featured, other]
    return {
        "ok": True,
        "nearby": 4,
        "aircraft": aircraft,
        "featured": military,
        "error": "",
        "lat": 54.294,
        "lon": -0.840,
        "source": "demo",
    }


def birds() -> dict:
    return {
        "ok": True,
        "today": 37,
        "error": "",
        "birds": [
            {"name": "Robin", "scientificName": "Erithacus rubecula", "confidence": 96, "time": "14:52", "place": "Garden feeder", "image": "/assets/robin.jpg"},
            {"name": "Blue Tit", "scientificName": "Cyanistes caeruleus", "confidence": 91, "time": "14:37", "place": "Garden feeder", "image": "/assets/bluetit.jpg"},
            {"name": "Blackbird", "scientificName": "Turdus merula", "confidence": 88, "time": "14:10", "place": "Garden feeder", "image": "/assets/blackbird.jpg"},
            {"name": "Wren", "scientificName": "Troglodytes troglodytes", "confidence": 84, "time": "13:48", "place": "Hedge", "image": "/assets/wren.jpg"},
            {"name": "Barn Owl", "scientificName": "Tyto alba", "confidence": 79, "time": "06:12", "date": "2026-12-12", "place": "Barn", "image": "", "count": 4, "lastHeard": "2026-12-12 06:12"},
            {"name": "Buzzard", "scientificName": "Buteo buteo", "confidence": 82, "time": "11:05", "date": "2026-12-12", "place": "Moor", "image": "", "count": 7, "lastHeard": "2026-12-12 11:05"},
        ],
        "notifications": [
            {"name": "Robin", "scientificName": "Erithacus rubecula", "confidence": 96, "time": "14:52", "kind": "watched", "title": "Robin heard", "body": "On your watchlist · heard 14:52", "image": "/assets/robin.jpg"},
            {"name": "Blue Tit", "scientificName": "Cyanistes caeruleus", "confidence": 91, "time": "14:37", "kind": "heard", "title": "Blue Tit heard", "body": "Garden feeder", "image": "/assets/bluetit.jpg"},
            {"name": "Blackbird", "scientificName": "Turdus merula", "confidence": 88, "time": "14:10", "kind": "heard", "title": "Blackbird heard", "body": "Garden feeder", "image": "/assets/blackbird.jpg"},
            {"name": "Wren", "scientificName": "Troglodytes troglodytes", "confidence": 84, "time": "13:48", "kind": "back", "title": "Wren is back", "body": "First since 12 Nov · heard 13:48", "image": "/assets/wren.jpg"},
            {"name": "Robin", "scientificName": "Erithacus rubecula", "confidence": 93, "time": "13:21", "kind": "heard", "title": "Robin heard", "body": "Garden feeder", "image": "/assets/robin.jpg"},
            {"name": "Blue Tit", "scientificName": "Cyanistes caeruleus", "confidence": 86, "time": "12:58", "kind": "heard", "title": "Blue Tit heard", "body": "Garden feeder", "image": "/assets/bluetit.jpg"},
            {"name": "Barn Owl", "scientificName": "Tyto alba", "confidence": 79, "time": "06:12", "kind": "heard", "title": "Barn Owl heard", "body": "Barn · heard 06:12", "image": ""},
            {"name": "Buzzard", "scientificName": "Buteo buteo", "confidence": 82, "time": "11:05", "kind": "heard", "title": "Buzzard heard", "body": "Moor · heard 11:05", "image": ""},
        ],
    }


def birdy_search(query: str = "") -> dict:
    from . import birds as birds_mod

    q = birds_mod.normalize_query(query)
    payload = birds()
    rows = []
    for item in payload["birds"] + payload["notifications"]:
        row = {
            "name": item.get("name") or "",
            "scientificName": item.get("scientificName") or "",
            "confidence": item.get("confidence"),
            "time": item.get("time") or "",
            "date": item.get("date") or "2026-12-12",
            "place": item.get("place") or item.get("body") or "",
            "image": item.get("image") or "",
            "fileName": "",
            "id": "",
            "audio": "",
            "count": item.get("count"),
            "lastHeard": item.get("lastHeard") or ((item.get("date") or "2026-12-12") + " " + (item.get("time") or "")).strip(),
            "title": item.get("title") or ((item.get("name") or "Bird") + " heard"),
            "body": item.get("body") or item.get("place") or "",
        }
        if birds_mod.matches_query(row, q):
            rows.append(row)
    # Keep one row per hearing, newest first, without repeating the same clock time.
    seen = set()
    unique = []
    for row in rows:
        key = (row["name"], row["time"], row["scientificName"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    counts: dict[str, int] = {}
    for row in unique:
        counts[row["name"]] = counts.get(row["name"], 0) + 1
    for row in unique:
        if row.get("count") is None:
            row["count"] = counts.get(row["name"])
    species = []
    seen_species = set()
    for row in unique:
        if row["name"] in seen_species:
            continue
        seen_species.add(row["name"])
        species.append(
            {
                "name": row["name"],
                "scientificName": row["scientificName"],
                "count": row.get("count"),
                "lastHeard": row.get("lastHeard") or "",
            }
        )
    return {
        "ok": True,
        "query": q,
        "results": unique,
        "species": species,
        "today": payload["today"],
        "error": "" if unique else "No demo birds match that search.",
        "source": "demo",
        "demo": True,
    }


def spotify() -> dict:
    return {
        "connected": True,
        "playing": True,
        "title": "Heather on the Hill",
        "artist": "The Moorland Folk",
        "album": "Dales Mornings",
        "art": "",
        "progress": 0.42,
        "progressMs": 88000,
        "durationMs": 210000,
        "volume": 55,
        "device": "Kitchen speaker",
        "devices": [
            {"id": "demo-pi", "name": "Dalewood Farm", "isActive": False},
            {"id": "demo-kitchen", "name": "Kitchen speaker", "isActive": True},
        ],
        "error": "",
        "demo": True,
    }


def photos() -> list[dict]:
    return [
        {"id": "moor", "url": "/assets/moor.jpg", "title": "Cropton moor"},
        {"id": "moor2", "url": "/assets/moor2.jpg", "title": "The dale"},
        {"id": "yard", "url": "/assets/yard.jpg", "title": "Sheep pasture"},
        {"id": "barn", "url": "/assets/barn.jpg", "title": "Stone barn"},
        {"id": "drive", "url": "/assets/drive.jpg", "title": "Driveway"},
    ]


def eufy_events() -> list[dict]:
    return [
        {"name": "Driveway", "detail": "Person · 14:41", "image": "/assets/drive.jpg"},
        {"name": "Field Gate", "detail": "Vehicle · 13:22", "image": "/assets/gate.jpg"},
        {"name": "Barn Side", "detail": "Motion · 06:58", "image": "/assets/barnside.jpg"},
    ]


def system() -> dict:
    return {
        "wifi": {"ssid": "Dalewood Farm", "signal": 86, "ip": "192.168.1.20", "connected": True},
        "networks": [
            {"ssid": "Dalewood Farm", "signal": 86, "security": "WPA2", "inUse": True},
            {"ssid": "Cropton Guest", "signal": 42, "security": "WPA2", "inUse": False},
        ],
        "brightness": 80,
        "brightnessSupported": True,
        "bluetooth": [
            {"mac": "00:11:22:33:44:55", "name": "Kitchen speaker", "connected": True, "paired": True},
            {"mac": "00:11:22:33:44:66", "name": "Yard speaker", "connected": False, "paired": True},
        ],
        "bluetoothOk": True,
        "version": "1.0.16",
        "demo": True,
    }
