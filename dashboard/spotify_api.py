"""Spotify on the screen: sign in once, then play, pause, skip and volume.

The Pi also appears in the Spotify app as a speaker (raspotify / librespot).
That part does not need the client ID. The client ID is only for the buttons
on this screen.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

SCOPES = "user-read-playback-state user-modify-playback-state user-read-currently-playing"
AUTH = "https://accounts.spotify.com/authorize"
TOKEN = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"


def code_verifier() -> str:
    return secrets.token_urlsafe(64)[:70]


def code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def authorize_url(*, client_id: str, redirect_uri: str, verifier: str, state: str) -> str:
    query = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": SCOPES,
            "code_challenge_method": "S256",
            "code_challenge": code_challenge(verifier),
            "state": state,
            "show_dialog": "false",
        }
    )
    return AUTH + "?" + query


def _token_request(body: dict, client_id: str, client_secret: str) -> dict:
    data = urllib.parse.urlencode(body).encode()
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if client_secret:
        basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
        headers["Authorization"] = f"Basic {basic}"
    req = urllib.request.Request(TOKEN, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return json.loads(res.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        try:
            message = json.loads(detail).get("error_description") or json.loads(detail).get("error")
        except json.JSONDecodeError:
            message = detail[:180]
        raise RuntimeError(message or "Spotify did not accept the sign-in.") from exc


def exchange_code(*, code: str, redirect_uri: str, verifier: str, client_id: str, client_secret: str) -> dict:
    body = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "code_verifier": verifier,
    }
    token = _token_request(body, client_id, client_secret)
    token["expires_at"] = int(time.time()) + int(token.get("expires_in") or 3600) - 30
    return token


def refresh_access(*, refresh_token: str, client_id: str, client_secret: str) -> dict:
    body = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
    }
    token = _token_request(body, client_id, client_secret)
    token["expires_at"] = int(time.time()) + int(token.get("expires_in") or 3600) - 30
    token.setdefault("refresh_token", refresh_token)
    return token


def _api(method: str, path: str, access: str, body: dict | None = None, query: dict | None = None):
    url = API + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    data = None if body is None else json.dumps(body).encode()
    headers = {"Authorization": f"Bearer {access}", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            raw = res.read()
            if not raw:
                return {}
            return json.loads(raw.decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        if exc.code == 204:
            return {}
        if exc.code == 404:
            raise RuntimeError("Spotify has nothing playing on a speaker yet. Open the Spotify app and choose Dalewood Farm.")
        if exc.code == 401:
            raise PermissionError("Spotify needs you to sign in again.")
        if exc.code == 403:
            raise RuntimeError("Spotify refused that. The account needs Spotify Premium for the on-screen buttons.")
        raise RuntimeError("Spotify could not do that just now.") from exc


def now_playing(access: str) -> dict:
    try:
        player = _api("GET", "/me/player", access)
    except RuntimeError:
        player = {}
    devices_payload = {}
    try:
        devices_payload = _api("GET", "/me/player/devices", access)
    except RuntimeError:
        devices_payload = {}
    item = (player or {}).get("item") or {}
    artists = ", ".join(a.get("name", "") for a in item.get("artists") or [] if a.get("name"))
    images = ((item.get("album") or {}).get("images")) or []
    art = images[0]["url"] if images else ""
    duration = int(item.get("duration_ms") or 0)
    progress = int((player or {}).get("progress_ms") or 0)
    device = (player or {}).get("device") or {}
    devices = []
    for entry in devices_payload.get("devices") or []:
        devices.append(
            {
                "id": entry.get("id") or "",
                "name": entry.get("name") or "Speaker",
                "isActive": bool(entry.get("is_active")),
            }
        )
    return {
        "connected": True,
        "playing": bool((player or {}).get("is_playing")),
        "title": item.get("name") or "",
        "artist": artists,
        "album": (item.get("album") or {}).get("name") or "",
        "art": art,
        "progress": (progress / duration) if duration else 0,
        "progressMs": progress,
        "durationMs": duration,
        "volume": device.get("volume_percent") if device.get("volume_percent") is not None else 50,
        "device": device.get("name") or "",
        "devices": devices,
        "error": "" if item else "Nothing is playing. Choose Dalewood Farm in the Spotify app, or press play.",
        "demo": False,
    }


def command(access: str, action: str, value=None, device_id: str = "") -> None:
    action = (action or "").strip().lower()
    if action == "play":
        body = {"device_ids": [device_id]} if device_id else None
        # Resume needs PUT /me/player/play. Transfer is a different call.
        if device_id:
            _api("PUT", "/me/player", access, {"device_ids": [device_id], "play": True})
        else:
            _api("PUT", "/me/player/play", access, {})
        return
    if action == "pause":
        _api("PUT", "/me/player/pause", access)
        return
    if action == "next":
        _api("POST", "/me/player/next", access)
        return
    if action == "previous":
        _api("POST", "/me/player/previous", access)
        return
    if action == "volume":
        level = max(0, min(100, int(value)))
        _api("PUT", "/me/player/volume", access, query={"volume_percent": level})
        return
    if action == "seek":
        ms = max(0, int(value))
        _api("PUT", "/me/player/seek", access, query={"position_ms": ms})
        return
    if action == "transfer":
        if not device_id:
            raise RuntimeError("That speaker could not be found.")
        _api("PUT", "/me/player", access, {"device_ids": [device_id], "play": True})
        return
    raise RuntimeError("That button is not recognised.")
