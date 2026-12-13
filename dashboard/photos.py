"""Screensaver pictures from a shared Google Drive folder, or a folder on the Pi.

The least setup is a folder shared as "anyone with the link". No Google account
has to be signed in on the Pi. An API key is optional, for when Google changes
the public folder page.
"""

from __future__ import annotations

import re
import urllib.parse
import urllib.request
from pathlib import Path

_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def folder_id(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""
    match = re.search(r"/folders/([a-zA-Z0-9_-]+)", raw)
    if match:
        return match.group(1)
    match = re.search(r"[?&]id=([a-zA-Z0-9_-]+)", raw)
    if match:
        return match.group(1)
    if re.fullmatch(r"[a-zA-Z0-9_-]{10,}", raw):
        return raw
    return ""


def parse_embed_html(html: str) -> list[str]:
    found: list[str] = []
    for pattern in (
        r"/file/d/([a-zA-Z0-9_-]{10,})",
        r'id="entry-([a-zA-Z0-9_-]{10,})"',
        r'data-id="([a-zA-Z0-9_-]{10,})"',
    ):
        for item in re.findall(pattern, html or ""):
            if item not in found:
                found.append(item)
    return found


def list_public_folder(folder: str, timeout: float = 15) -> list[str]:
    ident = folder_id(folder)
    if not ident:
        raise ValueError("That does not look like a Google Drive folder link.")
    url = f"https://drive.google.com/embeddedfolderview?id={urllib.parse.quote(ident)}"
    req = urllib.request.Request(url, headers={"User-Agent": "DalewoodHomeTab/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        html = res.read(2_000_000).decode("utf-8", "replace")
    ids = parse_embed_html(html)
    if not ids:
        raise ValueError(
            "The Drive folder did not list any pictures. Share it as 'anyone with the link can view', or add a Google API key in Settings."
        )
    return ids


def list_with_api_key(folder: str, api_key: str, timeout: float = 15) -> list[str]:
    ident = folder_id(folder)
    if not ident:
        raise ValueError("That does not look like a Google Drive folder link.")
    query = urllib.parse.urlencode(
        {
            "q": f"'{ident}' in parents and trashed = false",
            "key": api_key,
            "fields": "files(id,name,mimeType)",
            "pageSize": 100,
        }
    )
    url = "https://www.googleapis.com/drive/v3/files?" + query
    req = urllib.request.Request(url, headers={"User-Agent": "DalewoodHomeTab/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        import json

        payload = json.loads(res.read().decode("utf-8", "replace"))
    ids = []
    for item in payload.get("files") or []:
        mime = str(item.get("mimeType") or "")
        name = str(item.get("name") or "")
        if mime.startswith("image/") or Path(name).suffix.lower() in _IMAGE_EXT:
            ids.append(item["id"])
    if not ids:
        raise ValueError("The Drive folder has no pictures the API key can see.")
    return ids


def local_images(directory: str) -> list[Path]:
    path = Path(directory).expanduser()
    if not path.is_dir():
        return []
    files = [item for item in path.iterdir() if item.is_file() and item.suffix.lower() in _IMAGE_EXT]
    return sorted(files, key=lambda item: item.name.lower())
