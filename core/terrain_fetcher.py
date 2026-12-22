"""Optional DEM terrain height fetcher (AWS Terrarium tiles) with flat fallback."""

import math
import os
import ssl
import urllib.request
from typing import Optional
import numpy as np

from .config import GeoBBox
from .image_io import load_image_rgb
from .projection import LocalProjection, latlon_to_tile_float

TERRARIUM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


class TerrainSampler:
    """Samples ground elevation Z(x, y) in meters relative to the minimum elevation in bbox."""

    def __init__(self, proj: LocalProjection, grid: Optional[np.ndarray] = None):
        self.proj = proj
        # grid is (H, W) float32 top-down (row 0 = North, row H-1 = South)
        self.grid = grid
        if grid is not None and grid.size > 0:
            self.base_elevation = float(np.nanmin(grid))
            self.grid = (grid - self.base_elevation).astype(np.float32)
        else:
            self.base_elevation = 0.0

    def sample(self, x: float, y: float) -> float:
        if self.grid is None:
            return 0.0
        u, v = self.proj.xy_to_uv(x, y)
        u = max(0.0, min(1.0, u))
        v = max(0.0, min(1.0, v))
        h, w = self.grid.shape
        fx = u * (w - 1)
        fy = (1.0 - v) * (h - 1)
        x0 = int(math.floor(fx))
        y0 = int(math.floor(fy))
        x1 = min(x0 + 1, w - 1)
        y1 = min(y0 + 1, h - 1)
        wx = fx - x0
        wy = fy - y0
        z00 = float(self.grid[y0, x0])
        z10 = float(self.grid[y0, x1])
        z01 = float(self.grid[y1, x0])
        z11 = float(self.grid[y1, x1])
        return (
            z00 * (1.0 - wx) * (1.0 - wy)
            + z10 * wx * (1.0 - wy)
            + z01 * (1.0 - wx) * wy
            + z11 * wx * wy
        )


def fetch_terrain_sampler(
    bbox: GeoBBox,
    proj: LocalProjection,
    cache_dir: str,
    enabled: bool = False,
) -> TerrainSampler:
    """Download AWS Terrarium DEM tiles if enabled; otherwise return flat TerrainSampler."""
    if not enabled:
        return TerrainSampler(proj, None)

    z = 14
    fx0, fy0 = latlon_to_tile_float(bbox.north, bbox.west, z)
    fx1, fy1 = latlon_to_tile_float(bbox.south, bbox.east, z)
    tx0, tx1 = int(math.floor(fx0)), int(math.floor(fx1))
    ty0, ty1 = int(math.floor(fy0)), int(math.floor(fy1))

    nx = tx1 - tx0 + 1
    ny = ty1 - ty0 + 1
    tile_size = 256
    mosaic = np.zeros((ny * tile_size, nx * tile_size), dtype=np.float32)
    dem_cache = os.path.join(cache_dir, "dem", str(z))
    os.makedirs(dem_cache, exist_ok=True)
    ctx = ssl.create_default_context()
    ok = False

    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            cpath = os.path.join(dem_cache, f"{tx}_{ty}.png")
            if not os.path.isfile(cpath):
                url = TERRARIUM_URL.format(z=z, x=tx, y=ty)
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "UNIKR-GeoForge/1.0"})
                    with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
                        with open(cpath, "wb") as f:
                            f.write(resp.read())
                except Exception:
                    continue
            rgb = load_image_rgb(cpath)
            if rgb is None:
                continue
            r = rgb[:, :, 0].astype(np.float32)
            g = rgb[:, :, 1].astype(np.float32)
            b = rgb[:, :, 2].astype(np.float32)
            elev = (r * 256.0 + g + b / 256.0) - 32768.0
            iy = (ty - ty0) * tile_size
            ix = (tx - tx0) * tile_size
            mosaic[iy : iy + tile_size, ix : ix + tile_size] = elev
            ok = True

    if not ok:
        return TerrainSampler(proj, None)

    px0 = max(0, int(round((fx0 - tx0) * tile_size)))
    py0 = max(0, int(round((fy0 - ty0) * tile_size)))
    px1 = min(mosaic.shape[1], int(round((fx1 - tx0) * tile_size)))
    py1 = min(mosaic.shape[0], int(round((fy1 - ty0) * tile_size)))
    if px1 - px0 < 2 or py1 - py0 < 2:
        return TerrainSampler(proj, None)

    return TerrainSampler(proj, mosaic[py0:py1, px0:px1].copy())
