"""Shrink pictures before the browser holds them.

A 1 GB Pi cannot keep full-size slideshow photos in Chromium. Pillow is
optional: if it is missing the original bytes are used.
"""

from __future__ import annotations

import gc
import io


def release_memory() -> None:
    """Ask Python and glibc to give freed pages back. Harmless if either is missing."""
    gc.collect()
    try:
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        return


def shrink_jpeg(data: bytes, max_w: int = 1280, max_h: int = 800, quality: int = 80) -> bytes:
    if not data:
        return data
    try:
        from PIL import Image
    except ImportError:
        return data
    image = None
    converted = None
    try:
        Image.MAX_IMAGE_PIXELS = 12_000_000
        image = Image.open(io.BytesIO(data))
        # Decode near the target size so a 4 MP camera JPEG does not inflate to a
        # full RGB bitmap on a 1 GB Pi.
        try:
            image.draft("RGB", (max_w, max_h))
        except Exception:
            pass
        converted = image.convert("RGB")
        converted.thumbnail((max_w, max_h))
        out = io.BytesIO()
        converted.save(out, "JPEG", quality=quality, optimize=False)
        return out.getvalue()
    except Exception:
        return data
    finally:
        for item in (converted, image):
            if item is not None:
                try:
                    item.close()
                except Exception:
                    pass
        release_memory()
