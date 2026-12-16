"""Shrink pictures before the browser holds them.

A 1 GB Pi cannot keep full-size slideshow photos in Chromium. Pillow is
optional: if it is missing the original bytes are used.
"""

from __future__ import annotations

import io


def shrink_jpeg(data: bytes, max_w: int = 1280, max_h: int = 800, quality: int = 80) -> bytes:
    if not data:
        return data
    try:
        from PIL import Image
    except ImportError:
        return data
    try:
        image = Image.open(io.BytesIO(data))
        image = image.convert("RGB")
        image.thumbnail((max_w, max_h))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=quality, optimize=True)
        return out.getvalue()
    except Exception:
        return data
