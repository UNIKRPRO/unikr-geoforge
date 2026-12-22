"""Satellite computer-vision analysis: roof color extraction & tree canopy detection.

Pure numpy implementation (zero external CV dependencies) so it works identically
inside Blender 3.6–5.0 and in standalone Python tests.
"""

import math
from typing import List, Optional, Tuple
import numpy as np

from .osm_model import BuildingData, OSMSceneData, Point2D, TreeData
from .projection import LocalProjection


def _xy_to_pixel(x: float, y: float, proj: LocalProjection, w: int, h: int) -> Tuple[float, float]:
    u, v = proj.xy_to_uv(x, y)
    px = u * (w - 1)
    py = (1.0 - v) * (h - 1)
    return (px, py)


def _rasterize_polygon_mask(
    poly_px: List[Tuple[float, float]],
    x0: int,
    y0: int,
    bw: int,
    bh: int,
) -> np.ndarray:
    """Fast scanline polygon rasterizer into a (bh, bw) bool mask."""
    mask = np.zeros((bh, bw), dtype=bool)
    n = len(poly_px)
    if n < 3 or bw <= 0 or bh <= 0:
        return mask

    pts = [(px - x0, py - y0) for px, py in poly_px]
    for row in range(bh):
        y = row + 0.5
        xs = []
        j = n - 1
        for i in range(n):
            xi, yi = pts[i]
            xj, yj = pts[j]
            if (yi > y) != (yj > y):
                x_int = xi + (y - yi) * (xj - xi) / (yj - yi)
                xs.append(x_int)
            j = i
        if len(xs) >= 2:
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                c0 = max(0, int(math.ceil(xs[k] - 0.5)))
                c1 = min(bw, int(math.floor(xs[k + 1] + 0.5)))
                if c1 > c0:
                    mask[row, c0:c1] = True
    return mask


def extract_building_roof_colors(
    scene: OSMSceneData,
    ortho_rgb: Optional[np.ndarray],
    proj: LocalProjection,
) -> int:
    """Sample real roof colors from satellite ortho for buildings without OSM roof:colour.

    Returns number of buildings enriched.
    """
    if ortho_rgb is None or ortho_rgb.size == 0:
        return 0

    h, w = ortho_rgb.shape[:2]
    enriched = 0

    for bldg in list(scene.buildings) + list(scene.building_parts):
        if bldg.roof_color is not None:
            continue
        if len(bldg.outer) < 3:
            continue

        poly_px = [_xy_to_pixel(x, y, proj, w, h) for x, y in bldg.outer]
        xs = [p[0] for p in poly_px]
        ys = [p[1] for p in poly_px]
        x0 = max(0, int(math.floor(min(xs))))
        x1 = min(w, int(math.ceil(max(xs))))
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(h, int(math.ceil(max(ys))))
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue

        # Shrink sampling slightly inward if large enough to avoid facade/shadow bleed
        mask = _rasterize_polygon_mask(poly_px, x0, y0, x1 - x0, y1 - y0)
        if not np.any(mask):
            continue

        patch = ortho_rgb[y0:y1, x0:x1]
        pixels = patch[mask].astype(np.float32) / 255.0
        if pixels.shape[0] < 4:
            continue

        # Filter out deep shadow pixels (very dark) and specular blowouts (near pure white)
        lum = 0.299 * pixels[:, 0] + 0.587 * pixels[:, 1] + 0.114 * pixels[:, 2]
        valid = (lum > 0.12) & (lum < 0.94)
        if np.count_nonzero(valid) >= 4:
            pixels = pixels[valid]

        # Robust median color
        med = np.median(pixels, axis=0)
        bldg.roof_color = (float(med[0]), float(med[1]), float(med[2]))
        enriched += 1

    return enriched


def detect_trees_from_satellite(
    scene: OSMSceneData,
    ortho_rgb: Optional[np.ndarray],
    proj: LocalProjection,
    min_spacing_m: float = 5.5,
    max_trees: int = 2500,
) -> List[TreeData]:
    """Detect tree canopies from satellite imagery and merge with OSM trees.

    Uses Excess Green index (ExG) + canopy texture/shadow separation, excluding
    buildings, roadways, parking lots, and water bodies.
    """
    existing = list(scene.trees)
    if ortho_rgb is None or ortho_rgb.size == 0:
        return existing

    h, w = ortho_rgb.shape[:2]
    m_per_px_x = proj.width_m / max(w, 1)
    m_per_px_y = proj.height_m / max(h, 1)
    m_per_px = 0.5 * (m_per_px_x + m_per_px_y)

    rgb = ortho_rgb.astype(np.float32) / 255.0
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]

    # Excess Green Index (ExG = 2G - R - B) + green dominance + moderate brightness
    exg = 2.0 * g - r - b
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.max(rgb, axis=2) - np.min(rgb, axis=2)

    # Local variance distinguishes textured tree canopies from smooth flat lawns
    pad = np.pad(lum, 2, mode="edge")
    mean_local = (
        pad[:-4, :-4] + pad[:-4, 2:-2] + pad[:-4, 4:]
        + pad[2:-2, :-4] + pad[2:-2, 2:-2] + pad[2:-2, 4:]
        + pad[4:, :-4] + pad[4:, 2:-2] + pad[4:, 4:]
    ) / 9.0
    local_dev = np.abs(lum - mean_local)

    # Canopy pixels: clearly green, not blown-out bright lawn, has some canopy texture or rich foliage tone
    veg_mask = (
        (exg > 0.045)
        & (g > r * 1.04)
        & (g > b * 1.08)
        & (lum > 0.08)
        & (lum < 0.62)
        & (sat > 0.06)
        & ((local_dev > 0.022) | (lum < 0.36))
    )

    # Mask out buildings, water, parking, plazas, and roads
    exclusion = np.zeros((h, w), dtype=bool)
    for bldg in list(scene.buildings) + list(scene.building_parts):
        _mark_polygon_on_mask(exclusion, bldg.outer, proj, w, h)
    for area in scene.water_areas:
        _mark_polygon_on_mask(exclusion, area.outer, proj, w, h)
    for area in scene.areas:
        if area.category in ("parking", "plaza", "railway_platform"):
            _mark_polygon_on_mask(exclusion, area.outer, proj, w, h)
    for rd in scene.roads:
        _mark_polyline_on_mask(exclusion, rd.points, rd.width * 0.55, proj, w, h, m_per_px)

    canopy_mask = veg_mask & (~exclusion)

    # Natural Poisson-disc sampling over canopy pixels (eliminates artificial grid rows!)
    canopy_ys, canopy_xs = np.nonzero(canopy_mask)
    if canopy_ys.size == 0:
        return existing

    # Deterministic seeded shuffle of candidate canopy pixels
    rng = np.random.default_rng(202601)
    n_cand = canopy_ys.size
    # Cap candidate pool to keep sampling instant (< 0.15s) even on large parks
    max_samples = min(n_cand, max_trees * 18)
    chosen_idx = rng.choice(n_cand, size=max_samples, replace=False) if n_cand > max_samples else rng.permutation(n_cand)

    # Spatial hash grid for true Euclidean min_spacing_m Poisson-disc distance check
    cell_size = max(2.0, min_spacing_m)
    min_dist_sq = min_spacing_m * min_spacing_m
    grid_pts = {}

    def _can_place(wx: float, wy: float) -> bool:
        gx = int(math.floor(wx / cell_size))
        gy = int(math.floor(wy / cell_size))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for ox, oy in grid_pts.get((gx + dx, gy + dy), ()):
                    if (wx - ox) * (wx - ox) + (wy - oy) * (wy - oy) < min_dist_sq:
                        return False
        return True

    def _register(wx: float, wy: float) -> None:
        gx = int(math.floor(wx / cell_size))
        gy = int(math.floor(wy / cell_size))
        grid_pts.setdefault((gx, gy), []).append((wx, wy))

    for t in existing:
        _register(t.x, t.y)

    half_win = max(2, int(round((min_spacing_m * 0.45) / max(m_per_px, 0.05))))
    detected: List[TreeData] = []

    for idx in chosen_idx:
        py = int(canopy_ys[idx])
        px = int(canopy_xs[idx])
        y0 = max(0, py - half_win)
        y1 = min(h, py + half_win + 1)
        x0 = max(0, px - half_win)
        x1 = min(w, px + half_win + 1)
        fill = float(np.mean(canopy_mask[y0:y1, x0:x1]))
        if fill < 0.46:
            continue

        # Sub-pixel jitter for completely organic placement
        jx = float(rng.uniform(-0.4, 0.4))
        jy = float(rng.uniform(-0.4, 0.4))
        u = (px + jx) / max(w - 1, 1)
        v = 1.0 - (py + jy) / max(h - 1, 1)
        wx = proj.min_x + u * proj.width_m
        wy = proj.min_y + v * proj.height_m

        if not _can_place(wx, wy):
            continue
        _register(wx, wy)

        # Organic variation in crown radius and height
        size_jitter = float(rng.uniform(0.82, 1.24))
        crown_r = max(2.1, min(6.2, (0.42 + 0.50 * fill) * min_spacing_m * 0.56 * size_jitter))
        tree_h = crown_r * float(rng.uniform(2.2, 3.0))
        c_rgb = rgb[py, px]
        species = "conifer" if (c_rgb[1] < 0.24 and c_rgb[2] > c_rgb[0] * 0.85) else "deciduous"

        detected.append(
            TreeData(
                x=wx,
                y=wy,
                crown_radius=crown_r,
                height=tree_h,
                species=species,
                source="satellite",
            )
        )
        if len(existing) + len(detected) >= max_trees:
            break

    return existing + detected


def _mark_polygon_on_mask(
    mask: np.ndarray,
    outer: List[Point2D],
    proj: LocalProjection,
    w: int,
    h: int,
) -> None:
    if len(outer) < 3:
        return
    poly_px = [_xy_to_pixel(x, y, proj, w, h) for x, y in outer]
    xs = [p[0] for p in poly_px]
    ys = [p[1] for p in poly_px]
    x0 = max(0, int(math.floor(min(xs))))
    x1 = min(w, int(math.ceil(max(xs))))
    y0 = max(0, int(math.floor(min(ys))))
    y1 = min(h, int(math.ceil(max(ys))))
    if x1 <= x0 or y1 <= y0:
        return
    sub = _rasterize_polygon_mask(poly_px, x0, y0, x1 - x0, y1 - y0)
    mask[y0:y1, x0:x1] |= sub


def _mark_polyline_on_mask(
    mask: np.ndarray,
    pts: List[Point2D],
    half_width_m: float,
    proj: LocalProjection,
    w: int,
    h: int,
    m_per_px: float,
) -> None:
    rad_px = max(1, int(math.ceil(half_width_m / max(m_per_px, 0.05))))
    for i in range(len(pts) - 1):
        p0 = _xy_to_pixel(pts[i][0], pts[i][1], proj, w, h)
        p1 = _xy_to_pixel(pts[i + 1][0], pts[i + 1][1], proj, w, h)
        dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        steps = max(1, int(math.ceil(dist / max(1.0, rad_px * 0.7))))
        for s in range(steps + 1):
            t = s / steps
            cx = int(round(p0[0] + (p1[0] - p0[0]) * t))
            cy = int(round(p0[1] + (p1[1] - p0[1]) * t))
            x0 = max(0, cx - rad_px)
            x1 = min(w, cx + rad_px + 1)
            y0 = max(0, cy - rad_px)
            y1 = min(h, cy + rad_px + 1)
            if x1 > x0 and y1 > y0:
                mask[y0:y1, x0:x1] = True
