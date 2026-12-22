"""Zero-dependency image I/O abstraction (Blender bpy.data.images + PIL + pure-Python PNG fallback)."""

import os
import struct
import zlib
from typing import Optional
import numpy as np

try:
    import bpy
    _HAS_BPY = True
except ImportError:
    bpy = None
    _HAS_BPY = False

try:
    from PIL import Image as _PILImage
    _HAS_PIL = True
except ImportError:
    _PILImage = None
    _HAS_PIL = False


def save_png_rgba(filepath: str, rgba_u8: np.ndarray) -> None:
    """Save an (H, W, 4) or (H, W, 3) uint8 top-down numpy array as a PNG file.

    Works everywhere with zero external libraries (uses zlib + struct).
    """
    arr = np.ascontiguousarray(rgba_u8, dtype=np.uint8)
    if arr.ndim != 3 or arr.shape[2] not in (3, 4):
        raise ValueError(f"Expected (H, W, 3|4) uint8 array, got {arr.shape}")
    h, w, c = arr.shape
    color_type = 6 if c == 4 else 2

    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)

    # Prepend filter byte 0 to each scanline
    raw_rows = np.empty((h, w * c + 1), dtype=np.uint8)
    raw_rows[:, 0] = 0
    raw_rows[:, 1:] = arr.reshape(h, w * c)
    compressed = zlib.compress(raw_rows.tobytes(), level=6)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", compressed)
        + _chunk(b"IEND", b"")
    )
    with open(filepath, "wb") as f:
        f.write(png_bytes)


def load_image_rgb(filepath: str) -> Optional[np.ndarray]:
    """Load JPEG/PNG image from disk as top-down (H, W, 3) uint8 numpy array.

    Uses PIL if available, otherwise Blender's bpy.data.images.
    """
    if not os.path.isfile(filepath):
        return None

    if _HAS_PIL:
        try:
            with _PILImage.open(filepath) as im:
                im = im.convert("RGB")
                return np.asarray(im, dtype=np.uint8)
        except Exception:
            pass

    if _HAS_BPY:
        img = None
        try:
            img = bpy.data.images.load(filepath, check_existing=False)
            w, h = img.size[0], img.size[1]
            if w <= 0 or h <= 0:
                return None
            buf = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(buf)
            rgba = buf.reshape((h, w, 4))
            # Blender stores images bottom-up; flip to standard top-down
            rgb = np.clip(rgba[::-1, :, :3] * 255.0 + 0.5, 0, 255).astype(np.uint8)
            return rgb
        except Exception:
            return None
        finally:
            if img is not None:
                try:
                    bpy.data.images.remove(img)
                except Exception:
                    pass

    return None


def numpy_to_blender_image(
    name: str,
    rgba_u8: np.ndarray,
    colorspace: str = "sRGB",
    pack: bool = True,
):
    """Create or replace a packed bpy.data.images datablock from top-down uint8 array."""
    if not _HAS_BPY:
        return None

    arr = np.asarray(rgba_u8, dtype=np.uint8)
    h, w = arr.shape[:2]
    if arr.shape[2] == 3:
        alpha = np.full((h, w, 1), 255, dtype=np.uint8)
        arr = np.concatenate([arr, alpha], axis=2)

    if name in bpy.data.images:
        bpy.data.images.remove(bpy.data.images[name])

    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True, float_buffer=False)
    # Flip top-down -> bottom-up for Blender
    flipped = np.ascontiguousarray(arr[::-1, :, :], dtype=np.float32) / 255.0
    img.pixels.foreach_set(flipped.ravel())
    try:
        img.colorspace_settings.name = colorspace
    except Exception:
        pass
    if pack:
        try:
            img.pack()
        except Exception:
            pass
    return img


def resize_nearest_or_bilinear(img: np.ndarray, out_h: int, out_w: int) -> np.ndarray:
    """Pure-numpy bilinear resize for (H, W, C) uint8 arrays."""
    in_h, in_w = img.shape[:2]
    if in_h == out_h and in_w == out_w:
        return img.copy()

    if _HAS_PIL:
        pil_im = _PILImage.fromarray(img)
        return np.asarray(pil_im.resize((out_w, out_h), _PILImage.BILINEAR), dtype=np.uint8)

    y = np.linspace(0, in_h - 1, out_h, dtype=np.float32)
    x = np.linspace(0, in_w - 1, out_w, dtype=np.float32)
    y0 = np.floor(y).astype(np.int32)
    x0 = np.floor(x).astype(np.int32)
    y1 = np.minimum(y0 + 1, in_h - 1)
    x1 = np.minimum(x0 + 1, in_w - 1)
    wy = (y - y0)[:, None, None]
    wx = (x - x0)[None, :, None]

    top = img[y0][:, x0] * (1.0 - wx) + img[y0][:, x1] * wx
    bot = img[y1][:, x0] * (1.0 - wx) + img[y1][:, x1] * wx
    out = top * (1.0 - wy) + bot * wy
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)
