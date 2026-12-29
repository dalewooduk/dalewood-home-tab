"""Ecowitt cloud API v3, the local gateway, and a free forecast for the valley."""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def local_zone(name: str):
    """A clock zone that still works on a Windows laptop with no tz database."""
    for candidate in (name or "", "Europe/London", "UTC"):
        if not candidate:
            continue
        try:
            return ZoneInfo(candidate)
        except Exception:
            continue
    return timezone.utc

COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]

WMO = {
    0: ("Clear", "sun"),
    1: ("Mainly clear", "sun"),
    2: ("Partly cloudy", "cloud-sun"),
    3: ("Cloudy", "cloud"),
    45: ("Fog", "fog"),
    48: ("Fog", "fog"),
    51: ("Light drizzle", "drizzle"),
    53: ("Drizzle", "drizzle"),
    55: ("Heavy drizzle", "drizzle"),
    56: ("Freezing drizzle", "drizzle"),
    57: ("Freezing drizzle", "drizzle"),
    61: ("Light rain", "rain"),
    63: ("Rain", "rain"),
    65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"),
    67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"),
    73: ("Snow", "snow"),
    75: ("Heavy snow", "snow"),
    77: ("Snow grains", "snow"),
    80: ("Rain showers", "rain"),
    81: ("Rain showers", "rain"),
    82: ("Heavy showers", "rain"),
    85: ("Snow showers", "snow"),
    86: ("Snow showers", "snow"),
    95: ("Thunderstorm", "storm"),
    96: ("Thunderstorm", "storm"),
    99: ("Thunderstorm", "storm"),
}


def compass_point(degrees: float) -> str:
    return COMPASS[int((float(degrees) % 360) / 22.5 + 0.5) % 16]


def uv_label(value: float) -> str:
    if value < 3:
        return "Low"
    if value < 6:
        return "Moderate"
    if value < 8:
        return "High"
    if value < 11:
        return "Very high"
    return "Extreme"


def _num(text) -> float | None:
    if text is None:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", str(text).replace(",", ""))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _unit_of(value, explicit: str = "") -> str:
    explicit = (explicit or "").strip()
    if explicit:
        return explicit
    match = re.search(r"-?\d+(?:\.\d+)?\s*(.*)$", str(value).strip())
    return (match.group(1) if match else "").strip()


def to_celsius(value: float | None, unit: str) -> float | None:
    if value is None:
        return None
    u = unit.lower().replace("º", "°")
    if "f" in u:
        return (value - 32) * 5 / 9
    return value


def to_mm(value: float | None, unit: str) -> float | None:
    if value is None:
        return None
    u = unit.lower()
    if "in" in u:
        return value * 25.4
    return value


def to_kmh(value: float | None, unit: str) -> float | None:
    if value is None:
        return None
    u = unit.lower()
    if "mph" in u:
        return value * 1.60934
    if "m/s" in u or u in {"ms", "mps"}:
        return value * 3.6
    if "knot" in u or "kn" == u:
        return value * 1.852
    return value


def to_hpa(value: float | None, unit: str) -> float | None:
    if value is None:
        return None
    u = unit.lower().replace(" ", "")
    if "inhg" in u:
        return value * 33.8639
    if "mmhg" in u:
        return value * 1.33322
    return value


def norm_mac(text: str) -> str:
    hexes = re.sub(r"[^0-9A-Fa-f]", "", text or "")
    if len(hexes) != 12:
        return (text or "").strip()
    return ":".join(hexes[i : i + 2] for i in range(0, 12, 2)).upper()


def _cloud_metric(group: dict, key: str) -> tuple[float | None, str]:
    node = group.get(key) if isinstance(group, dict) else None
    if not isinstance(node, dict):
        return None, ""
    return _num(node.get("value")), str(node.get("unit") or "")


def _rain_items(block) -> list:
    if isinstance(block, list):
        return block
    if isinstance(block, dict):
        items = []
        for key, val in block.items():
            if isinstance(val, dict) and (val.get("id") or val.get("val") is not None):
                item = dict(val)
                item.setdefault("id", key)
                items.append(item)
            elif str(key).lower().startswith("0x"):
                items.append({"id": key, "val": val})
        return items
    return []


def _better_rain(current: tuple[float | None, str], candidate: tuple[float | None, str]) -> tuple[float | None, str]:
    if candidate[0] is None:
        return current
    if current[0] is None:
        return candidate
    cur = to_mm(current[0], current[1])
    nxt = to_mm(candidate[0], candidate[1])
    if nxt is not None and (cur is None or nxt > cur):
        return candidate
    return current


def _cloud_rain_metric(data: dict, key: str) -> tuple[float | None, str]:
    best: tuple[float | None, str] = (None, "")
    if not isinstance(data, dict):
        return best
    for name in ("rainfall_piezo", "rainfall", "rain"):
        group = data.get(name)
        best = _better_rain(best, _cloud_metric(group if isinstance(group, dict) else {}, key))
    return best


def parse_cloud_realtime(payload: dict) -> dict:
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise ValueError("Ecowitt did not return any readings.")
    outdoor = data.get("outdoor") or {}
    indoor = data.get("indoor") or {}
    solar = data.get("solar_and_uvi") or {}
    wind = data.get("wind") or {}
    pressure = data.get("pressure") or {}

    temp, tu = _cloud_metric(outdoor, "temperature")
    feels, fu = _cloud_metric(outdoor, "feels_like")
    if feels is None:
        feels, fu = _cloud_metric(outdoor, "app_temp")
    dew, du = _cloud_metric(outdoor, "dew_point")
    hum, _ = _cloud_metric(outdoor, "humidity")
    itemp, iu = _cloud_metric(indoor, "temperature")
    ihum, _ = _cloud_metric(indoor, "humidity")
    solar_v, su = _cloud_metric(solar, "solar")
    uvi, _ = _cloud_metric(solar, "uvi")
    rate, ru = _cloud_rain_metric(data, "rain_rate")
    daily, rdu = _cloud_rain_metric(data, "daily")
    speed, wu = _cloud_metric(wind, "wind_speed")
    gust, gu = _cloud_metric(wind, "wind_gust")
    direction, _ = _cloud_metric(wind, "wind_direction")
    rel, pu = _cloud_metric(pressure, "relative")
    if rel is None:
        rel, pu = _cloud_metric(pressure, "absolute")

    updated = ""
    node = outdoor.get("temperature") if isinstance(outdoor, dict) else None
    if isinstance(node, dict) and node.get("time"):
        try:
            updated = datetime.fromtimestamp(int(node["time"])).strftime("%H:%M")
        except (TypeError, ValueError, OSError):
            updated = ""

    return {
        "temp": to_celsius(temp, tu),
        "feels": to_celsius(feels, fu),
        "dew": to_celsius(dew, du),
        "humidity": hum,
        "indoorTemp": to_celsius(itemp, iu),
        "indoorHumidity": ihum,
        "solar": solar_v,
        "solarUnit": su or "W/m²",
        "uv": uvi,
        "rainRate": to_mm(rate, ru),
        "rainToday": to_mm(daily, rdu),
        "windSpeed": to_kmh(speed, wu),
        "windGust": to_kmh(gust, gu),
        "windDeg": direction,
        "pressure": to_hpa(rel, pu),
        "updated": updated,
        "source": "ecowitt-cloud",
    }


def _index_list(items, wanted: dict[str, str]) -> dict[str, tuple[float | None, str]]:
    found: dict[str, tuple[float | None, str]] = {}
    if not isinstance(items, list):
        return found
    for item in items:
        if not isinstance(item, dict):
            continue
        ident = str(item.get("id") or "")
        name = wanted.get(ident)
        if not name:
            continue
        unit = _unit_of(item.get("val"), str(item.get("unit") or ""))
        found[name] = (_num(item.get("val")), unit)
    return found


_GATEWAY_IDS = {
    "0x01": "indoorTemp",
    "0x02": "temp",
    "0x03": "dew",
    "0x06": "indoorHumidity",
    "0x07": "humidity",
    "0x08": "pressureAbs",
    "0x09": "pressure",
    "0x0A": "windDeg",
    "0x0B": "windSpeed",
    "0x0C": "windGust",
    "0x0E": "rainRate",
    "0x10": "rainToday",
    "0x15": "solar",
    "0x17": "uv",
}


def parse_gateway(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("The weather gateway did not return readings.")
    common = _index_list(payload.get("common_list"), _GATEWAY_IDS)
    rain = _index_list(_rain_items(payload.get("rain")), _GATEWAY_IDS)
    piezo = _index_list(_rain_items(payload.get("piezoRain")), _GATEWAY_IDS)
    for name in ("rainRate", "rainToday"):
        chosen = _better_rain(rain.get(name, (None, "")), piezo.get(name, (None, "")))
        if chosen[0] is not None:
            rain[name] = chosen
    common.update({k: v for k, v in rain.items() if k not in common or common[k][0] is None})

    def take(name: str):
        return common.get(name, (None, ""))

    wh = {}
    rows = payload.get("wh25")
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        wh = rows[0]

    indoor_t = take("indoorTemp")
    if indoor_t[0] is None and wh.get("intemp") is not None:
        indoor_t = (_num(wh.get("intemp")), str(wh.get("unit") or "C"))
    indoor_h = take("indoorHumidity")
    if indoor_h[0] is None and wh.get("inhumi") is not None:
        indoor_h = (_num(wh.get("inhumi")), "%")
    pressure = take("pressure")
    if pressure[0] is None and wh.get("rel"):
        pressure = (_num(wh.get("rel")), _unit_of(wh.get("rel"), "hPa"))
    if pressure[0] is None:
        pressure = take("pressureAbs")

    temp, tu = take("temp")
    dew, du = take("dew")
    hum, _ = take("humidity")
    solar, _ = take("solar")
    uv, _ = take("uv")
    rate, ru = take("rainRate")
    daily, rdu = take("rainToday")
    speed, wu = take("windSpeed")
    gust, gu = take("windGust")
    direction, _ = take("windDeg")

    return {
        "temp": to_celsius(temp, tu),
        "dew": to_celsius(dew, du),
        "humidity": hum,
        "indoorTemp": to_celsius(indoor_t[0], indoor_t[1]),
        "indoorHumidity": indoor_h[0],
        "solar": solar,
        "uv": uv,
        "rainRate": to_mm(rate, ru),
        "rainToday": to_mm(daily, rdu),
        "windSpeed": to_kmh(speed, wu),
        "windGust": to_kmh(gust, gu),
        "windDeg": direction,
        "pressure": to_hpa(pressure[0], pressure[1]),
        "updated": datetime.now().strftime("%H:%M"),
        "source": "ecowitt-gateway",
    }


def _history_pairs(block) -> tuple[list[tuple], str]:
    if not isinstance(block, dict):
        return [], ""
    unit = str(block.get("unit") or "")
    listing = block.get("list") or {}
    pairs: list[tuple] = []
    if isinstance(listing, dict):
        pairs = list(listing.items())
    elif isinstance(listing, list):
        for item in listing:
            if isinstance(item, dict):
                pairs.append((item.get("time"), item.get("value")))
    return pairs, unit


def _history_block(data: dict, *path: str):
    node = data
    for key in path:
        if not isinstance(node, dict):
            return {}
        node = node.get(key) or {}
    return node if isinstance(node, dict) else {}


def parse_cloud_history(payload: dict) -> list[dict]:
    data = (payload or {}).get("data") or {}
    block = _history_block(data, "outdoor", "temperature")
    pairs, unit = _history_pairs(block)
    unit = unit or "C"
    points = []
    for stamp, raw in pairs:
        value = to_celsius(_num(raw), unit)
        try:
            ts = int(stamp)
        except (TypeError, ValueError):
            continue
        if value is None:
            continue
        points.append({"ts": ts, "temp": round(value, 1)})
    points.sort(key=lambda item: item["ts"])
    return points


def parse_cloud_history_series(payload: dict) -> list[dict]:
    """Temperature, rain and wind from one Ecowitt history reply, lined up by time."""
    data = (payload or {}).get("data") or {}
    series = {
        "temp": (_history_block(data, "outdoor", "temperature"), "temp"),
        "windSpeed": (_history_block(data, "wind", "wind_speed"), "wind"),
        "windGust": (_history_block(data, "wind", "wind_gust"), "wind"),
    }
    blocks = [(field, block, kind) for field, (block, kind) in series.items()]
    for name in ("rainfall_piezo", "rainfall", "rain"):
        group = data.get(name)
        if isinstance(group, dict):
            blocks.append(("rainRate", group.get("rain_rate") or {}, "rain"))
            blocks.append(("rainToday", group.get("daily") or {}, "rain"))
    by_ts: dict[int, dict] = {}
    for field, block, kind in blocks:
        pairs, unit = _history_pairs(block if isinstance(block, dict) else {})
        for stamp, raw in pairs:
            try:
                ts = int(stamp)
            except (TypeError, ValueError):
                continue
            number = _num(raw)
            if number is None:
                continue
            if kind == "temp":
                value = to_celsius(number, unit or "C")
            elif kind == "rain":
                value = to_mm(number, unit or "mm")
            else:
                value = to_kmh(number, unit or "km/h")
            if value is None:
                continue
            row = by_ts.setdefault(ts, {"ts": ts})
            previous = row.get(field)
            if previous is None or value > previous:
                row[field] = round(value, 1)
    points = [by_ts[key] for key in sorted(by_ts)]
    return points


def weather_code(code: int | None) -> tuple[str, str]:
    if code is None:
        return ("", "cloud")
    return WMO.get(int(code), ("Mixed", "cloud"))


def parse_open_meteo(payload: dict, tz_name: str) -> dict:
    zone = local_zone(tz_name)
    current = payload.get("current") or {}
    hourly = payload.get("hourly") or {}
    daily = payload.get("daily") or {}
    cond, icon = weather_code(current.get("weather_code"))

    times = hourly.get("time") or []
    temps = hourly.get("temperature_2m") or []
    rains = hourly.get("precipitation") or []
    codes = hourly.get("weather_code") or []
    now = datetime.now(zone)
    hours = []
    for index, stamp in enumerate(times):
        try:
            moment = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=zone)
        if moment < now.replace(minute=0, second=0, microsecond=0):
            continue
        text, ic = weather_code(codes[index] if index < len(codes) else None)
        label = "Now" if not hours else moment.strftime("%H:%M")
        hours.append(
            {
                "label": label,
                "temp": round(float(temps[index]), 0) if index < len(temps) and temps[index] is not None else None,
                "rain": round(float(rains[index]), 1) if index < len(rains) and rains[index] is not None else 0,
                "code": ic,
                "text": text,
            }
        )
        if len(hours) >= 8:
            break

    days = []
    day_times = daily.get("time") or []
    highs = daily.get("temperature_2m_max") or []
    lows = daily.get("temperature_2m_min") or []
    day_codes = daily.get("weather_code") or []
    rains = daily.get("precipitation_sum") or []
    chances = daily.get("precipitation_probability_max") or []
    winds = daily.get("wind_speed_10m_max") or []
    wind_dirs = daily.get("wind_direction_10m_dominant") or []
    sunrises = daily.get("sunrise") or []
    sunsets = daily.get("sunset") or []
    for index, stamp in enumerate(day_times[:5]):
        try:
            moment = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        text, ic = weather_code(day_codes[index] if index < len(day_codes) else None)
        if index == 0:
            label = "Today"
        else:
            label = moment.strftime("%a")
        wind_deg = wind_dirs[index] if index < len(wind_dirs) else None
        days.append(
            {
                "label": label,
                "high": round(float(highs[index])) if index < len(highs) and highs[index] is not None else None,
                "low": round(float(lows[index])) if index < len(lows) and lows[index] is not None else None,
                "code": ic,
                "text": text,
                "rain": round(float(rains[index]), 1) if index < len(rains) and rains[index] is not None else None,
                "rainChance": round(float(chances[index])) if index < len(chances) and chances[index] is not None else None,
                "wind": round(float(winds[index])) if index < len(winds) and winds[index] is not None else None,
                "windDir": compass_point(wind_deg) if wind_deg is not None else "",
            }
        )

    def clock(value: str) -> str:
        if not value:
            return ""
        try:
            return datetime.fromisoformat(value).strftime("%H:%M")
        except ValueError:
            return value[-5:]

    return {
        "condition": cond,
        "icon": icon,
        "hourly": hours,
        "daily": days,
        "sunrise": clock(sunrises[0] if sunrises else ""),
        "sunset": clock(sunsets[0] if sunsets else ""),
        "forecastHigh": days[0]["high"] if days else None,
        "forecastLow": days[0]["low"] if days else None,
        "source": payload.get("forecastSource") or "ukmo",
    }


def blank_reading() -> dict:
    return {
        "ok": False,
        "source": "",
        "updated": "",
        "temp": None,
        "feels": None,
        "dew": None,
        "condition": "",
        "icon": "cloud",
        "high": None,
        "low": None,
        "humidity": None,
        "indoorTemp": None,
        "indoorHumidity": None,
        "pressure": None,
        "uv": None,
        "uvLabel": "",
        "solar": None,
        "rainRate": None,
        "rainToday": None,
        "windSpeed": None,
        "windGust": None,
        "windDeg": None,
        "windDir": "",
        "sunrise": "",
        "sunset": "",
        "hourly": [],
        "daily": [],
        "history": [],
        "error": "",
    }


def assemble(station: dict | None, forecast: dict | None, history: list[dict], place: str, error: str = "") -> dict:
    out = blank_reading()
    out["place"] = place
    if station:
        for key, value in station.items():
            if key in out and value is not None:
                out[key] = value
        out["ok"] = station.get("temp") is not None or station.get("humidity") is not None
        out["source"] = station.get("source") or ""
    if forecast:
        out["condition"] = forecast.get("condition") or out["condition"]
        out["icon"] = forecast.get("icon") or out["icon"]
        out["hourly"] = forecast.get("hourly") or []
        out["daily"] = forecast.get("daily") or []
        out["sunrise"] = forecast.get("sunrise") or ""
        out["sunset"] = forecast.get("sunset") or ""
        if out["high"] is None:
            out["high"] = forecast.get("forecastHigh")
        if out["low"] is None:
            out["low"] = forecast.get("forecastLow")
    if history:
        out["history"] = [
            {"t": datetime.fromtimestamp(item["ts"]).strftime("%H:%M"), "temp": item["temp"]}
            for item in history
        ]
        today = datetime.now().strftime("%Y-%m-%d")
        todays = []
        for item in history:
            if datetime.fromtimestamp(item["ts"]).strftime("%Y-%m-%d") == today:
                todays.append(item["temp"])
        if todays:
            out["high"] = round(max(todays))
            out["low"] = round(min(todays))
    if out["windDeg"] is not None:
        out["windDir"] = compass_point(out["windDeg"])
    if out["uv"] is not None:
        out["uvLabel"] = uv_label(float(out["uv"]))
    for key in ("temp", "feels", "dew", "windSpeed", "windGust", "rainRate", "rainToday", "pressure", "solar", "humidity", "indoorTemp", "indoorHumidity"):
        if isinstance(out.get(key), float):
            out[key] = round(out[key], 1)
    out["error"] = error
    if not out["ok"] and not error:
        out["error"] = "Weather is not set up yet."
    return out


def _get_json(url: str, timeout: float = 12) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "DalewoodHomeTab/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read().decode("utf-8", "replace"))


def fetch_cloud(application_key: str, api_key: str, mac: str) -> dict:
    query = urllib.parse.urlencode(
        {
            "application_key": application_key,
            "api_key": api_key,
            "mac": norm_mac(mac),
            "call_back": "all",
            "temp_unitid": 1,
            "pressure_unitid": 3,
            "wind_speed_unitid": 7,
            "rainfall_unitid": 12,
        }
    )
    payload = _get_json("https://api.ecowitt.net/api/v3/device/real_time?" + query)
    if payload.get("code") not in (0, "0", None) and "data" not in payload:
        raise ValueError(payload.get("msg") or "Ecowitt could not return the station.")
    return parse_cloud_realtime(payload)


def fetch_cloud_history(application_key: str, api_key: str, mac: str, tz_name: str) -> list[dict]:
    zone = local_zone(tz_name)
    now = datetime.now(zone)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    query = urllib.parse.urlencode(
        {
            "application_key": application_key,
            "api_key": api_key,
            "mac": norm_mac(mac),
            "start_date": start.strftime("%Y-%m-%d %H:%M:%S"),
            "end_date": now.strftime("%Y-%m-%d %H:%M:%S"),
            "cycle_type": "30min",
            "call_back": "outdoor.temperature",
            "temp_unitid": 1,
        }
    )
    payload = _get_json("https://api.ecowitt.net/api/v3/device/history?" + query, timeout=15)
    return parse_cloud_history(payload)


def fetch_cloud_history_range(
    application_key: str,
    api_key: str,
    mac: str,
    tz_name: str,
    hours: int = 24,
) -> list[dict]:
    """Last 24 hours at 5-minute steps, or last 7 days at 30-minute steps."""
    zone = local_zone(tz_name)
    now = datetime.now(zone)
    span = 24 if hours <= 24 else 24 * 7
    start = now.timestamp() - span * 3600
    start_dt = datetime.fromtimestamp(start, zone)
    cycle = "5min" if span <= 24 else "30min"
    query = urllib.parse.urlencode(
        {
            "application_key": application_key,
            "api_key": api_key,
            "mac": norm_mac(mac),
            "start_date": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "end_date": now.strftime("%Y-%m-%d %H:%M:%S"),
            "cycle_type": cycle,
            "call_back": "outdoor,wind,rainfall,rainfall_piezo",
            "temp_unitid": 1,
            "wind_speed_unitid": 7,
            "rainfall_unitid": 12,
        }
    )
    payload = _get_json("https://api.ecowitt.net/api/v3/device/history?" + query, timeout=18)
    return parse_cloud_history_series(payload)


def fetch_gateway(ip: str) -> dict:
    host = (ip or "").strip().removeprefix("http://").removeprefix("https://").split("/")[0]
    if not host:
        raise ValueError("Enter the gateway's IP address.")
    payload = _get_json(f"http://{host}/get_livedata_info?", timeout=8)
    return parse_gateway(payload)


def fetch_forecast(latitude: float, longitude: float, tz_name: str, metoffice_key: str = "") -> dict:
    if (metoffice_key or "").strip():
        try:
            parsed = fetch_metoffice_daily(latitude, longitude, tz_name, metoffice_key.strip())
            if parsed.get("daily"):
                return parsed
        except Exception:
            pass
    query = urllib.parse.urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": "weather_code",
            "hourly": "temperature_2m,precipitation,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_sum,precipitation_probability_max,wind_speed_10m_max,wind_direction_10m_dominant",
            "timezone": tz_name or "Europe/London",
            "forecast_days": 5,
            "models": "ukmo_seamless",
            "wind_speed_unit": "kmh",
        }
    )
    payload = _get_json("https://api.open-meteo.com/v1/forecast?" + query, timeout=12)
    parsed = parse_open_meteo(payload, tz_name or "Europe/London")
    parsed["source"] = "ukmo"
    return parsed


def fetch_metoffice_daily(latitude: float, longitude: float, tz_name: str, api_key: str) -> dict:
    """Optional Met Office DataHub site-specific daily forecast. Unused unless a key is saved."""
    query = urllib.parse.urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "excludeParameterMetadata": "true",
            "includeLocationName": "true",
        }
    )
    req = urllib.request.Request(
        "https://data.hub.api.metoffice.gov.uk/sitespecific/v0/point/daily?" + query,
        headers={"User-Agent": "DalewoodHomeTab/1.0", "Accept": "application/json", "apikey": api_key},
    )
    with urllib.request.urlopen(req, timeout=12) as res:
        payload = json.loads(res.read().decode("utf-8", "replace"))
    return parse_metoffice_daily(payload, tz_name or "Europe/London")


def parse_metoffice_daily(payload: dict, tz_name: str) -> dict:
    zone = local_zone(tz_name)
    features = payload.get("features") if isinstance(payload, dict) else None
    props = {}
    if isinstance(features, list) and features and isinstance(features[0], dict):
        props = features[0].get("properties") or {}
    series = props.get("timeSeries") if isinstance(props, dict) else None
    if not isinstance(series, list):
        return {"condition": "", "icon": "cloud", "hourly": [], "daily": [], "sunrise": "", "sunset": "", "source": "metoffice"}
    days = []
    for item in series[:5]:
        if not isinstance(item, dict):
            continue
        stamp = str(item.get("time") or "")[:10]
        try:
            moment = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        high = item.get("dayMaxScreenTemperature")
        low = item.get("nightMinScreenTemperature")
        rain = item.get("dayProbabilityOfPrecipitation")
        amount = item.get("dayPrecipitationAmount") or item.get("nightPrecipitationAmount")
        wind = item.get("midday10MWindSpeed") or item.get("midnight10MWindSpeed")
        wind_deg = item.get("midday10MWindDirection")
        code = item.get("daySignificantWeatherCode")
        text, icon = _metoffice_weather(code)
        days.append(
            {
                "label": "Today" if not days else moment.strftime("%a"),
                "high": round(float(high)) if high is not None else None,
                "low": round(float(low)) if low is not None else None,
                "code": icon,
                "text": text,
                "rain": round(float(amount), 1) if amount is not None else None,
                "rainChance": round(float(rain)) if rain is not None else None,
                "wind": round(float(wind) * 3.6) if wind is not None else None,
                "windDir": compass_point(wind_deg) if wind_deg is not None else "",
            }
        )
    first = days[0] if days else {}
    return {
        "condition": first.get("text") or "",
        "icon": first.get("code") or "cloud",
        "hourly": [],
        "daily": days,
        "sunrise": "",
        "sunset": "",
        "forecastHigh": first.get("high"),
        "forecastLow": first.get("low"),
        "source": "metoffice",
    }


def _metoffice_weather(code) -> tuple[str, str]:
    try:
        value = int(code)
    except (TypeError, ValueError):
        return ("", "cloud")
    mapping = {
        0: ("Clear", "sun"),
        1: ("Sunny", "sun"),
        2: ("Partly cloudy", "cloud-sun"),
        3: ("Partly cloudy", "cloud-sun"),
        5: ("Mist", "fog"),
        6: ("Fog", "fog"),
        7: ("Cloudy", "cloud"),
        8: ("Overcast", "cloud"),
        9: ("Light rain shower", "rain"),
        10: ("Light rain shower", "rain"),
        11: ("Drizzle", "drizzle"),
        12: ("Light rain", "rain"),
        13: ("Heavy rain shower", "rain"),
        14: ("Heavy rain shower", "rain"),
        15: ("Heavy rain", "rain"),
        16: ("Sleet shower", "snow"),
        17: ("Sleet shower", "snow"),
        18: ("Sleet", "snow"),
        19: ("Hail shower", "rain"),
        20: ("Hail shower", "rain"),
        21: ("Hail", "rain"),
        22: ("Light snow shower", "snow"),
        23: ("Light snow shower", "snow"),
        24: ("Light snow", "snow"),
        25: ("Heavy snow shower", "snow"),
        26: ("Heavy snow shower", "snow"),
        27: ("Heavy snow", "snow"),
        28: ("Thunder shower", "storm"),
        29: ("Thunder shower", "storm"),
        30: ("Thunder", "storm"),
    }
    return mapping.get(value, ("Mixed", "cloud"))


class WeatherCache:
    """Remember the last good reading so a brief internet drop does not blank the screen."""

    def __init__(self):
        self._lock_time = 0.0
        self._payload: dict | None = None
        self._at = 0.0

    def get(self, max_age: float) -> dict | None:
        if self._payload and (time.time() - self._at) < max_age:
            return self._payload
        return None

    def put(self, payload: dict) -> dict:
        self._payload = payload
        self._at = time.time()
        return payload
