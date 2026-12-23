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
            {"label": "Today", "high": 6, "low": 2, "code": "rain", "text": "Light rain"},
            {"label": "Sun", "high": 5, "low": 1, "code": "cloud", "text": "Cloudy"},
            {"label": "Mon", "high": 7, "low": 3, "code": "rain", "text": "Rain"},
            {"label": "Tue", "high": 4, "low": 0, "code": "snow", "text": "Frosty start"},
            {"label": "Wed", "high": 6, "low": 2, "code": "cloud-sun", "text": "Brighter"},
        ],
        "history": history,
        "error": "",
    }


def birds() -> dict:
    return {
        "ok": True,
        "today": 37,
        "error": "",
        "birds": [
            {"name": "Robin", "confidence": 96, "time": "14:52", "place": "Garden feeder", "image": "/assets/robin.jpg"},
            {"name": "Blue Tit", "confidence": 91, "time": "14:37", "place": "Garden feeder", "image": "/assets/bluetit.jpg"},
            {"name": "Blackbird", "confidence": 88, "time": "14:10", "place": "Garden feeder", "image": "/assets/blackbird.jpg"},
            {"name": "Wren", "confidence": 84, "time": "13:48", "place": "Hedge", "image": "/assets/wren.jpg"},
        ],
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
        "version": "1.0.6",
        "demo": True,
    }
