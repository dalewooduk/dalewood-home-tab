"""Dalewood Home Tab — the farm dashboard that runs on the Raspberry Pi."""

from pathlib import Path

def _read_version() -> str:
    path = Path(__file__).resolve().parent.parent / "VERSION"
    try:
        return path.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except (OSError, IndexError):
        return "0"

__version__ = _read_version()
