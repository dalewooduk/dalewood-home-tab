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
            "screenOffMinutes": 10,
            "cursorHideSeconds": 4,
            "screenOffEnabled": False,
            "screenOffFrom": "22:00",
            "screenOffUntil": "06:30",
            # Cameras and Eufy stay lit. Every other section can sleep.
            "keepAwake": {"cameras": True, "eufy": True},
        },
    }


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
                    self._data = _merge(default_config(), raw)
            return deepcopy(self._data)

    def snapshot(self) -> dict:
        with self._lock:
            return deepcopy(self._data)

    def save(self, incoming: dict) -> dict:
        if not isinstance(incoming, dict):
            raise ValueError("Settings must be a JSON object.")
        with self._lock:
            merged = _merge(self._data, incoming)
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
