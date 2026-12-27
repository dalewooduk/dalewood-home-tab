"""Settings live in one file on the Pi, readable only by the person who logs in."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from copy import deepcopy
from pathlib import Path

DEFAULT_CAMERAS = [
    {
        "name": "Yard",
        "host": "192.168.1.80",
        "model": "DS-2DE4A225IW-DE",
        "username": "admin",
        "password": "",
        "httpPort": 80,
        "rtspPort": 554,
        "channel": 1,
    },
    {
        "name": "Lower Barn",
        "host": "192.168.1.81",
        "model": "DS-2DE2A404IW-DE3",
        "username": "admin",
        "password": "",
        "httpPort": 80,
        "rtspPort": 554,
        "channel": 1,
    },
    {
        "name": "Cattle Shed",
        "host": "192.168.1.82",
        "model": "DS-2DE4A425IW-DE",
        "username": "admin",
        "password": "",
        "httpPort": 80,
        "rtspPort": 554,
        "channel": 1,
    },
]


def default_config() -> dict:
    return {
        "setupComplete": False,
        "placeName": "Dalewood Farm",
        "placeDetail": "Cropton",
        "latitude": 54.294,
        "longitude": -0.840,
        "timezone": "Europe/London",
        "ecowitt": {
            "applicationKey": "",
            "apiKey": "",
            "mac": "",
            "gatewayIp": "",
        },
        "spotify": {
            "clientId": "",
            "clientSecret": "",
            "refreshToken": "",
            "accessToken": "",
            "expiresAt": 0,
            "deviceName": "Dalewood Farm",
        },
        "cameras": deepcopy(DEFAULT_CAMERAS),
        "drive": {"folder": "", "apiKey": "", "localDir": ""},
        "birdnet": {"url": "http://birdnetpi1.local:3001/"},
        "metoffice": {"apiKey": ""},
        "eufy": {"url": "https://mysecurity.eufylife.com", "names": "Driveway\nField Gate\nBarn Side"},
        # Spotify and Eufy stay in the program, and off the screen, until turned on in Settings.
        "features": {"spotify": False, "eufy": False},
        "display": {
            "brightness": 80,
            "screensaverMinutes": 2,
            "slideSeconds": 180,
            "screenOffMinutes": 30,
            "screenOffDayMinutes": 30,
            "screenOffNightMinutes": 5,
            "dayTimeoutFrom": "10:00",
            "dayTimeoutUntil": "21:00",
            "cursorHideSeconds": 4,
            "screenOffEnabled": False,
            "screenOffFrom": "22:00",
            "screenOffUntil": "06:30",
            # Cameras and Eufy stay lit. Every other section can sleep.
            "keepAwake": {"cameras": True, "eufy": True},
        },
    }


# Historical hardcoded slideshow speeds. After an update these become 3 minutes.
OLD_FAST_SLIDE_SECONDS = {20, 50}


def _as_int(value, fallback: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def migrate_config(data: dict, raw: dict | None = None) -> tuple[dict, bool]:
    """Fill new display fields and lift old fast slideshow defaults.

    Saved keys, camera passwords, and any timeout the user already changed
    stay as they are. Missing values, and the old 20 s / 50 s photo speeds
    from before this setting existed, become the new defaults.
    """
    changed = False
    display = data.setdefault("display", {})
    if not isinstance(display, dict):
        data["display"] = default_config()["display"]
        return data, True
    raw_display = {}
    if isinstance(raw, dict) and isinstance(raw.get("display"), dict):
        raw_display = raw["display"]

    if raw is not None and "slideSeconds" not in raw_display:
        display["slideSeconds"] = 180
        changed = True
    else:
        seconds = _as_int(display.get("slideSeconds"), 180)
        if raw is not None and seconds in OLD_FAST_SLIDE_SECONDS:
            display["slideSeconds"] = 180
            changed = True
        else:
            clamped = max(15, min(seconds, 900))
            if clamped != display.get("slideSeconds"):
                display["slideSeconds"] = clamped
                changed = True

    missing_day = raw is not None and "screenOffDayMinutes" not in raw_display
    missing_night = raw is not None and "screenOffNightMinutes" not in raw_display
    if missing_day or missing_night or display.get("screenOffDayMinutes") in (None, "") or display.get("screenOffNightMinutes") in (None, ""):
        if missing_day or missing_night:
            if "screenOffMinutes" not in raw_display:
                display["screenOffDayMinutes"] = 30
                display["screenOffNightMinutes"] = 5
            else:
                old_n = _as_int(raw_display.get("screenOffMinutes"), 10)
                if old_n == 0:
                    display["screenOffDayMinutes"] = 0
                    display["screenOffNightMinutes"] = 0
                elif old_n != 10:
                    display["screenOffDayMinutes"] = max(0, old_n)
                    display["screenOffNightMinutes"] = max(0, old_n)
                else:
                    display["screenOffDayMinutes"] = 30
                    display["screenOffNightMinutes"] = 5
            changed = True
        else:
            display["screenOffDayMinutes"] = max(0, _as_int(display.get("screenOffDayMinutes"), 30))
            display["screenOffNightMinutes"] = max(0, _as_int(display.get("screenOffNightMinutes"), 5))
    else:
        day_n = max(0, _as_int(display.get("screenOffDayMinutes"), 30))
        night_n = max(0, _as_int(display.get("screenOffNightMinutes"), 5))
        if day_n != display.get("screenOffDayMinutes") or night_n != display.get("screenOffNightMinutes"):
            changed = True
        display["screenOffDayMinutes"] = day_n
        display["screenOffNightMinutes"] = night_n

    if display.get("dayTimeoutFrom") in (None, "") or (raw is not None and "dayTimeoutFrom" not in raw_display):
        if display.get("dayTimeoutFrom") != "10:00":
            changed = True
        display["dayTimeoutFrom"] = display.get("dayTimeoutFrom") or "10:00"
    if display.get("dayTimeoutUntil") in (None, "") or (raw is not None and "dayTimeoutUntil" not in raw_display):
        if display.get("dayTimeoutUntil") != "21:00":
            changed = True
        display["dayTimeoutUntil"] = display.get("dayTimeoutUntil") or "21:00"
    display["screenOffMinutes"] = _as_int(display.get("screenOffDayMinutes"), 30)
    return data, changed


def _merge(base: dict, incoming: dict) -> dict:
    out = deepcopy(base)
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._data = default_config()
        self.load()

    def load(self) -> dict:
        with self._lock:
            if self.path.is_file():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise RuntimeError(f"Could not read settings from {self.path}: {exc}") from exc
                if isinstance(raw, dict):
                    merged = _merge(default_config(), raw)
                    migrated, changed = migrate_config(merged, raw)
                    self._data = migrated
                    if changed:
                        self._write(self._data)
            return deepcopy(self._data)

    def snapshot(self) -> dict:
        with self._lock:
            return deepcopy(self._data)

    def save(self, incoming: dict) -> dict:
        if not isinstance(incoming, dict):
            raise ValueError("Settings must be a JSON object.")
        with self._lock:
            merged = _merge(self._data, incoming)
            incoming_display = incoming.get("display") if isinstance(incoming.get("display"), dict) else {}
            if incoming_display and "screenOffMinutes" in incoming_display and "screenOffDayMinutes" not in incoming_display and "screenOffNightMinutes" not in incoming_display:
                only = max(0, _as_int(incoming_display.get("screenOffMinutes"), 10))
                merged.setdefault("display", {})
                merged["display"]["screenOffDayMinutes"] = only
                merged["display"]["screenOffNightMinutes"] = only
            merged, _changed = migrate_config(merged)
            # A blank secret means "leave what is already saved", so an update
            # or a half-filled form cannot wipe a key that was typed once.
            for group, key in (
                ("ecowitt", "apiKey"),
                ("ecowitt", "applicationKey"),
                ("spotify", "clientId"),
                ("spotify", "clientSecret"),
                ("spotify", "refreshToken"),
                ("spotify", "accessToken"),
                ("drive", "apiKey"),
                ("metoffice", "apiKey"),
            ):
                old = str((self._data.get(group) or {}).get(key) or "")
                new = str((merged.get(group) or {}).get(key) or "")
                if old and not new:
                    merged.setdefault(group, {})[key] = old
            # An empty camera password means "leave the saved one", so a
            # settings save does not wipe a password the form did not resend.
            old_cams = {c.get("host"): c for c in self._data.get("cameras") or []}
            cleaned = []
            for cam in merged.get("cameras") or []:
                if not isinstance(cam, dict):
                    continue
                host = str(cam.get("host") or "").strip()
                prev = old_cams.get(host) or {}
                if not str(cam.get("password") or "") and prev.get("password"):
                    cam["password"] = prev["password"]
                cleaned.append(cam)
            if cleaned:
                merged["cameras"] = cleaned
            self._write(merged)
            self._data = merged
            return deepcopy(self._data)

    def update_spotify_tokens(self, *, refresh: str | None = None, access: str | None = None, expires_at: int | None = None) -> None:
        with self._lock:
            spot = dict(self._data.get("spotify") or {})
            if refresh is not None:
                spot["refreshToken"] = refresh
            if access is not None:
                spot["accessToken"] = access
            if expires_at is not None:
                spot["expiresAt"] = int(expires_at)
            self._data["spotify"] = spot
            self._write(self._data)

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=".config-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
                handle.write("\n")
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
            os.chmod(self.path, 0o600)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass


def config_path_from_env() -> Path:
    raw = os.environ.get("DALEWOOD_CONFIG", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".config" / "dalewood-home-tab" / "config.json"
