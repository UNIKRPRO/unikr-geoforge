"""Optional Overture Maps building height enrichment (GeoJSON or overturemaps CLI).

Zero external Python dependencies inside Blender: reads standard GeoJSON FeatureCollections
produced by `overturemaps download --type=building -f geojson` or any local Overture GeoJSON.
"""

import hashlib
import json
import math
import os
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple

from .config import GeoBBox
from .osm_model import BuildingData, OSMSceneData
from .projection import LocalProjection


def fetch_overture_geojson(
    bbox: GeoBBox,
    cache_dir: str,
    local_geojson_path: str = "",
    use_cli: bool = False,
) -> Optional[str]:
    """Return path to an Overture Maps buildings GeoJSON file if available."""
    if local_geojson_path and os.path.isfile(local_geojson_path):
        return local_geojson_path

    if not use_cli:
        return None

    cli = shutil.which("overturemaps")
    if not cli:
        return None

    os.makedirs(cache_dir, exist_ok=True)
    key = f"{bbox.south:.5f}_{bbox.west:.5f}_{bbox.north:.5f}_{bbox.east:.5f}"
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    out_path = os.path.join(cache_dir, f"overture_buildings_{h}.geojson")
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 64:
        return out_path

    bbox_arg = f"{bbox.west:.6f},{bbox.south:.6f},{bbox.east:.6f},{bbox.north:.6f}"
    try:
        res = subprocess.run(
            [cli, "download", f"--bbox={bbox_arg}", "-f", "geojson", "--type=building", "-o", out_path],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if res.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 64:
            return out_path
    except Exception:
        pass
    return None


def _extract_feature_centroid_xy(geom: Dict, proj: LocalProjection) -> Optional[Tuple[float, float]]:
    gtype = geom.get("type", "")
    coords = geom.get("coordinates")
    if not coords:
        return None
    ring = None
    if gtype == "Polygon" and coords and coords[0]:
        ring = coords[0]
    elif gtype == "MultiPolygon" and coords and coords[0] and coords[0][0]:
        ring = coords[0][0]
    if not ring or len(ring) < 3:
        return None
    sx = 0.0
    sy = 0.0
    n = 0
    for pt in ring:
        if len(pt) >= 2:
            x, y = proj.latlon_to_xy(float(pt[1]), float(pt[0]))
            sx += x
            sy += y
            n += 1
    return (sx / n, sy / n) if n > 0 else None


def enrich_heights_from_overture(
    scene: OSMSceneData,
    geojson_path: Optional[str],
    proj: LocalProjection,
    match_radius_m: float = 18.0,
) -> int:
    """Match Overture Maps building heights/floors to OSM buildings lacking reliable heights.

    Returns number of buildings enriched.
    """
    if not geojson_path or not os.path.isfile(geojson_path):
        return 0

    try:
        with open(geojson_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return 0

    features = data.get("features") or []
    if not features:
        return 0

    # Spatial hash grid of Overture building centroids -> (x, y, height, num_floors)
    cell = max(10.0, match_radius_m)
    grid: Dict[Tuple[int, int], List[Tuple[float, float, float, int]]] = {}

    for feat in features:
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        h_raw = props.get("height")
        fl_raw = props.get("num_floors")
        h_val = float(h_raw) if isinstance(h_raw, (int, float)) and h_raw > 1.0 else 0.0
        fl_val = int(fl_raw) if isinstance(fl_raw, (int, float)) and fl_raw >= 1 else 0
        if h_val <= 0.0 and fl_val <= 0:
            continue
        c = _extract_feature_centroid_xy(geom, proj)
        if c is None:
            continue
        gx = int(math.floor(c[0] / cell))
        gy = int(math.floor(c[1] / cell))
        grid.setdefault((gx, gy), []).append((c[0], c[1], h_val, fl_val))

    if not grid:
        return 0

    enriched = 0
    r2 = match_radius_m * match_radius_m

    for b in list(scene.buildings) + list(scene.building_parts):
        if len(b.outer) < 3:
            continue
        # Only enrich if OSM has no explicit height or has suspiciously large height vs levels
        needs_h = (b.height <= 0.5) or (
            b.levels > 0 and not b.is_landmark and (b.height / b.levels) > 6.0
        )
        if not needs_h:
            continue

        cx = sum(p[0] for p in b.outer) / len(b.outer)
        cy = sum(p[1] for p in b.outer) / len(b.outer)
        gx = int(math.floor(cx / cell))
        gy = int(math.floor(cy / cell))

        best_d2 = r2
        best_entry = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for entry in grid.get((gx + dx, gy + dy), ()):
                    d2 = (entry[0] - cx) ** 2 + (entry[1] - cy) ** 2
                    if d2 < best_d2:
                        best_d2 = d2
                        best_entry = entry

        if best_entry is not None:
            _ox, _oy, ov_h, ov_fl = best_entry
            if ov_h > 1.0:
                b.height = ov_h
            if ov_fl >= 1 and b.levels <= 0:
                b.levels = ov_fl
            enriched += 1

    return enriched
