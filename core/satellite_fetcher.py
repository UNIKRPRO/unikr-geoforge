"""Satellite ortho imagery downloader, local image loader, and bbox stitcher."""

import concurrent.futures
import math
import os
import ssl
import urllib.request
from typing import Optional
import numpy as np

from .config import GeoBBox, SATELLITE_SOURCES
from .image_io import load_image_rgb, resize_nearest_or_bilinear
from .projection import latlon_to_tile_float, tile_to_quadkey

USER_AGENT = "UNIKR-GeoForge-BlenderAddon/1.0 (unikr_1c@mail.ru)"
TILE_SIZE = 256


def _choose_zoom(bbox: GeoBBox, requested_zoom: int, max_tiles: int = 80) -> int:
    """Clamp zoom so total tile count stays fast and reasonable."""
    z = max(12, min(19, requested_zoom))
    while z > 12:
        x0, y0 = latlon_to_tile_float(bbox.north, bbox.west, z)
        x1, y1 = latlon_to_tile_float(bbox.south, bbox.east, z)
        nx = int(math.floor(x1)) - int(math.floor(x0)) + 1
        ny = int(math.floor(y1)) - int(math.floor(y0)) + 1
        if nx * ny <= max_tiles:
            break
        z -= 1
    return z


def _download_single_tile(url: str, cache_path: str, timeout: int = 20) -> Optional[np.ndarray]:
    if os.path.isfile(cache_path) and os.path.getsize(cache_path) > 100:
        img = load_image_rgb(cache_path)
        if img is not None:
            return img

    try:
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = resp.read()
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        with open(cache_path, "wb") as f:
            f.write(data)
        return load_image_rgb(cache_path)
    except Exception:
        return None


def fetch_satellite_ortho(
    bbox: GeoBBox,
    cache_dir: str,
    source: str = "ESRI",
    custom_url: str = "",
    local_path: str = "",
    zoom: int = 18,
    max_output_dim: int = 2048,
) -> Optional[np.ndarray]:
    """Return top-down (H, W, 3) uint8 RGB ortho image cropped accurately to bbox.

    Row 0 = North, Row H-1 = South, Col 0 = West, Col W-1 = East.
    """
    # Mode 1: Local georeferenced ortho image matching bbox
    if source == "LOCAL_FILE" and local_path and os.path.isfile(local_path):
        img = load_image_rgb(local_path)
        if img is None:
            return None
        h, w = img.shape[:2]
        if max(h, w) > max_output_dim:
            scale = max_output_dim / float(max(h, w))
            img = resize_nearest_or_bilinear(img, max(16, int(h * scale)), max(16, int(w * scale)))
        return img

    # Mode 2: XYZ / Quadkey tile server
    if source == "CUSTOM_URL" and custom_url.strip():
        template = custom_url.strip()
        src_tag = "custom"
    else:
        template = SATELLITE_SOURCES.get(source, SATELLITE_SOURCES["ESRI"])
        src_tag = source.lower()

    z = _choose_zoom(bbox, zoom)
    fx0, fy0 = latlon_to_tile_float(bbox.north, bbox.west, z)
    fx1, fy1 = latlon_to_tile_float(bbox.south, bbox.east, z)

    tx0, tx1 = int(math.floor(fx0)), int(math.floor(fx1))
    ty0, ty1 = int(math.floor(fy0)), int(math.floor(fy1))

    nx = tx1 - tx0 + 1
    ny = ty1 - ty0 + 1
    if nx <= 0 or ny <= 0:
        return None

    mosaic = np.full((ny * TILE_SIZE, nx * TILE_SIZE, 3), 120, dtype=np.uint8)
    tile_cache = os.path.join(cache_dir, "tiles", src_tag, str(z))
    tasks = []

    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            qk = tile_to_quadkey(tx, ty, z)
            url = (
                template.replace("{z}", str(z))
                .replace("{x}", str(tx))
                .replace("{y}", str(ty))
                .replace("{quadkey}", qk)
            )
            cpath = os.path.join(tile_cache, f"{tx}_{ty}.jpg")
            tasks.append((tx - tx0, ty - ty0, url, cpath))

    success_count = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        future_map = {
            pool.submit(_download_single_tile, url, cpath): (ix, iy)
            for ix, iy, url, cpath in tasks
        }
        for fut in concurrent.futures.as_completed(future_map):
            ix, iy = future_map[fut]
            tile_img = fut.result()
            if tile_img is not None:
                if tile_img.shape[:2] != (TILE_SIZE, TILE_SIZE):
                    tile_img = resize_nearest_or_bilinear(tile_img, TILE_SIZE, TILE_SIZE)
                y_off = iy * TILE_SIZE
                x_off = ix * TILE_SIZE
                mosaic[y_off : y_off + TILE_SIZE, x_off : x_off + TILE_SIZE] = tile_img
                success_count += 1

    if success_count == 0:
        return None

    # Exact sub-tile crop to bbox
    px0 = max(0, int(round((fx0 - tx0) * TILE_SIZE)))
    py0 = max(0, int(round((fy0 - ty0) * TILE_SIZE)))
    px1 = min(mosaic.shape[1], int(round((fx1 - tx0) * TILE_SIZE)))
    py1 = min(mosaic.shape[0], int(round((fy1 - ty0) * TILE_SIZE)))

    if px1 - px0 < 4 or py1 - py0 < 4:
        return None

    cropped = mosaic[py0:py1, px0:px1].copy()
    ch, cw = cropped.shape[:2]
    if max(ch, cw) > max_output_dim:
        scale = max_output_dim / float(max(ch, cw))
        cropped = resize_nearest_or_bilinear(cropped, max(16, int(ch * scale)), max(16, int(cw * scale)))

    return cropped
