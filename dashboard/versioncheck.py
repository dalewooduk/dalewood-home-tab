"""Which version this Pi is running, and whether GitHub has a newer one."""

from __future__ import annotations

import os
import re
import urllib.request
from pathlib import Path

_VERSION_RE = re.compile(r"^\d+(?:\.\d+){0,3}$")
REMOTE_VERSION_URL = "https://raw.githubusercontent.com/dalewooduk/dalewood-home-tab/main/VERSION"


def parse_version(text: str) -> tuple[int, ...] | None:
    raw = (text or "").strip().split()
    token = raw[0] if raw else ""
    if not _VERSION_RE.fullmatch(token):
        return None
    return tuple(int(part) for part in token.split("."))


def read_local_version(root: Path) -> str:
    try:
        return (root / "VERSION").read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except (OSError, IndexError):
        return ""


def version_state(current: str, latest: str | None) -> str:
    """'up-to-date', 'update-available', or 'unknown' when a number cannot be read."""
    cur = parse_version(current)
    lat = parse_version(latest or "")
    if cur is None or lat is None:
        return "unknown"
    width = max(len(cur), len(lat))
    cur = cur + (0,) * (width - len(cur))
    lat = lat + (0,) * (width - len(lat))
    if lat > cur:
        return "update-available"
    return "up-to-date"


def fetch_remote_version(timeout: float = 6) -> str:
    """The VERSION file on GitHub main. Raises if it cannot be read in time."""
    fixture = os.environ.get("DALEWOOD_VERSION_FIXTURE", "").strip()
    if fixture:
        return fixture
    req = urllib.request.Request(REMOTE_VERSION_URL, headers={"User-Agent": "DalewoodHomeTab"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read(200).decode("utf-8", "replace")
