"""LOD2+ building, roof, and first-person trimsheet facade mesh generator."""

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..core.config import GenerationConfig
from ..core.osm_model import BuildingData, OSMSceneData, Point2D
from ..core.projection import LocalProjection
from ..core.terrain_fetcher import TerrainSampler
from .poly2d import (
    ensure_ccw,
    merge_holes_into_ring,
    offset_polygon,
    oriented_bbox,
    point_in_polygon,
    polygon_centroid,
    signed_area,
    triangulate_polygon_earclip,
)


@dataclass
class BuildingMeshBatch:
    """Geometry batch grouped by material key for low draw-call Godot export."""
    verts: List[Tuple[float, float, float]] = field(default_factory=list)
    faces: List[Tuple[int, ...]] = field(default_factory=list)
    uvs: List[Tuple[float, float]] = field(default_factory=list)
    mat_indices: List[int] = field(default_factory=list)
    mat_keys: List[str] = field(default_factory=list)
    _mat_lookup: Dict[str, int] = field(default_factory=dict)

    def get_mat_idx(self, mat_key: str) -> int:
        idx = self._mat_lookup.get(mat_key)
        if idx is None:
            idx = len(self.mat_keys)
            self.mat_keys.append(mat_key)
            self._mat_lookup[mat_key] = idx
        return idx

    def add_face(
        self,
        pts3d: List[Tuple[float, float, float]],
        face_uvs: List[Tuple[float, float]],
        mat_key: str,
    ) -> None:
        if len(pts3d) < 3:
            return
        base = len(self.verts)
        self.verts.extend(pts3d)
        self.faces.append(tuple(range(base, base + len(pts3d))))
        self.uvs.extend(face_uvs)
        self.mat_indices.append(self.get_mat_idx(mat_key))


def classify_building_style(b: BuildingData, area_m2: float) -> str:
    """Classify building into an architectural style for first-person facade selection."""
    tags = b.tags
    btype = (tags.get("building") or tags.get("building:part") or "").lower()
    amenity = tags.get("amenity", "").lower()

    if b.is_landmark or btype in ("cathedral", "church", "chapel", "palace", "museum"):
        return "landmark"
    if btype in ("industrial", "warehouse", "garage", "garages", "hangar", "service", "shed"):
        return "industrial"
    if btype in ("retail", "commercial", "supermarket", "mall", "office", "hotel", "train_station"):
        if area_m2 > 900.0 or btype in ("mall", "office", "hotel"):
            return "modern"
        return "commercial"
    if amenity in ("university", "college", "school", "hospital", "public_building", "bank"):
        return "historical"
    if btype in ("apartments", "residential", "dormitory"):
        if b.levels >= 5 or b.height >= 15.0:
            return "soviet"
        return "historical"
    # Fallback heuristic: pitched colored roofs -> historical, large flat -> modern
    if b.roof_shape in ("gabled", "hipped", "mansard", "half-hipped"):
        return "historical"
    if area_m2 > 1100.0:
        return "modern"
    return "historical"


def resolve_building_heights(b: BuildingData, cfg: GenerationConfig, area_m2: float) -> Tuple[float, float, float]:
    """Return (z_min, z_wall_top, z_roof_top) in meters above ground.

    Includes sanity validation against corrupted OSM height tags (e.g. a 3-story
    school erroneously tagged height=51 -> falls back to building:levels).
    """
    z_min = max(0.0, b.min_height)
    levels = b.levels
    btype = (b.tags.get("building") or b.tags.get("building:part") or "").lower()
    is_tall_exception = b.is_landmark or btype in (
        "cathedral", "church", "chapel", "tower", "bell_tower", "stadium", "hangar", "silo", "chimney"
    )

    # Sanity-check explicit OSM height against building:levels
    explicit_h = b.height
    if explicit_h > 0.5 and levels > 0 and not is_tall_exception:
        m_per_level = explicit_h / float(levels)
        if m_per_level > 6.0 or m_per_level < 1.8:
            # Corrupted OSM height typo (e.g. school levels=3, height=51) -> trust levels
            explicit_h = 0.0
    elif explicit_h > 0.5 and levels == 0 and not is_tall_exception:
        # Guard against blatant typos on small low-rise typologies
        if btype in ("house", "detached", "garage", "garages", "shed", "kiosk", "hut") and explicit_h > 14.0:
            explicit_h = 0.0
        elif btype in ("school", "kindergarten") and explicit_h > 24.0:
            explicit_h = 0.0

    if explicit_h > 0.5:
        total_h = explicit_h
    elif levels > 0:
        if levels == 1:
            total_h = cfg.ground_floor_height
        else:
            total_h = cfg.ground_floor_height + (levels - 1) * cfg.default_floor_height
    else:
        # Smart default by building type & footprint area
        if btype in ("kiosk", "shed", "garage", "garages", "hut", "roof"):
            total_h = 3.2
        elif btype in ("cathedral", "church"):
            total_h = 26.0
        elif btype in ("chapel",):
            total_h = 12.0
        elif btype in ("school", "kindergarten"):
            total_h = 10.5
        elif btype in ("mall", "commercial", "retail", "supermarket"):
            total_h = 11.0 if area_m2 > 1000.0 else 7.5
        elif btype in ("house", "detached"):
            total_h = 6.8
        else:
            default_lvl = max(2, cfg.default_building_levels)
            total_h = cfg.ground_floor_height + (default_lvl - 1) * cfg.default_floor_height

    total_h = max(z_min + 2.5, total_h)

    # Infer roof height for pitched/domed/vaulted roofs
    roof_h = b.roof_height
    shape = b.roof_shape
    if shape != "flat" and roof_h <= 0.1:
        if shape in ("dome", "onion"):
            radius = math.sqrt(max(area_m2, 4.0) / math.pi)
            # Proper architectural dome/onion proportion (tall cupolas on church drums!)
            roof_h = max(radius * 1.45, min(radius * 2.1, (total_h - z_min) * 0.42))
        elif shape == "round":
            radius = math.sqrt(max(area_m2, 4.0) / math.pi)
            roof_h = min(radius * 0.65, max(1.2, (total_h - z_min) * 0.35))
        elif shape in ("gabled", "hipped", "mansard", "pyramidal", "skillion", "half-hipped"):
            roof_h = min(5.5, max(2.0, math.sqrt(max(area_m2, 16.0)) * 0.16))
        else:
            roof_h = 0.0

    # Clamp roof height so walls remain positive
    max_roof = max(0.0, (total_h - z_min) * 0.62)
    roof_h = min(roof_h, max_roof)
    z_wall_top = total_h - roof_h
    return (z_min, z_wall_top, total_h)


def _quantize_roof_mat_key(b: BuildingData, cfg: GenerationConfig) -> str:
    """Map building roof to a clean shared material bucket (keeps Godot draw calls low)."""
    if b.roof_shape == "flat" and cfg.bake_flat_roof_ortho and cfg.use_satellite:
        return "Roof_Ortho"

    rgb = b.roof_color
    if rgb is None:
        if b.style == "landmark":
            return "Roof_Gold" if b.roof_shape in ("dome", "onion") else "Roof_Copper"
        if b.roof_shape == "flat":
            return "Roof_Flat_Gray"
        return "Roof_Tile_Terracotta"

    r, g, bl = rgb
    # Classify into realistic architectural roof palette buckets based on satellite RGB
    if r > 0.65 and g > 0.50 and bl < 0.35:
        return "Roof_Gold"
    if r > g * 1.18 and r > bl * 1.25 and r > 0.32:
        return "Roof_Tile_Terracotta"
    if g > r * 1.08 and g > bl * 1.02 and g > 0.25:
        return "Roof_Copper_Green"
    if bl > r * 1.15 and bl > 0.30:
        return "Roof_Metal_Blue"
    lum = 0.299 * r + 0.587 * g + 0.114 * bl
    if lum > 0.62:
        return "Roof_Flat_Light"
    if lum < 0.30:
        return "Roof_Slate_Dark"
    return "Roof_Flat_Gray"


def _add_walls(
    batch: BuildingMeshBatch,
    ring_ccw: List[Point2D],
    z_base: float,
    z_top: float,
    mat_key: str,
    cfg: GenerationConfig,
    is_hole: bool = False,
) -> None:
    """Extrude building walls with first-person trimsheet UV mapping.

    UV layout of facade trimsheets:
      - V in [0.00, 0.28]: Ground floor (storefront / stone base / entrances)
      - V in [0.28, 1.00]: Repeating upper floors (2 floors per 0.72 V span)
      - U: 1.0 per 3.0 meters horizontally (one window bay)
    """
    pts = list(reversed(ring_ccw)) if is_hole else ring_ccw
    n = len(pts)
    wall_h = z_top - z_base
    if n < 3 or wall_h <= 0.05:
        return

    bay_w = 3.0
    gf_h = min(cfg.ground_floor_height, wall_h)
    has_upper = wall_h > gf_h + 0.4

    u_acc = 0.0
    for i in range(n):
        p0 = pts[i]
        p1 = pts[(i + 1) % n]
        seg = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if seg < 0.02:
            continue
        u0 = u_acc / bay_w
        u1 = (u_acc + seg) / bay_w

        # Ground floor strip
        z_mid = z_base + gf_h if has_upper else z_top
        v_gf_top = 0.28 * ((z_mid - z_base) / max(cfg.ground_floor_height, 1.0))
        batch.add_face(
            [
                (p0[0], p0[1], z_base),
                (p1[0], p1[1], z_base),
                (p1[0], p1[1], z_mid),
                (p0[0], p0[1], z_mid),
            ],
            [(u0, 0.0), (u1, 0.0), (u1, v_gf_top), (u0, v_gf_top)],
            mat_key,
        )

        # Upper floors strip (repeating cleanly in V from 0.28 upward)
        if has_upper:
            upper_h = z_top - z_mid
            floors_up = upper_h / max(cfg.default_floor_height, 1.0)
            # Tile upper floors in [0.28, 0.98] per 2 floors
            v_top = 0.28 + min(0.70, floors_up * 0.35) if floors_up <= 2.0 else 0.28 + 0.70
            # Split into bands of 2 floors so UV never wraps into ground floor!
            rem_h = upper_h
            cur_z = z_mid
            band_h = cfg.default_floor_height * 2.0
            while rem_h > 0.05:
                step = min(rem_h, band_h)
                nz = cur_z + step
                vt = 0.28 + 0.70 * (step / band_h)
                batch.add_face(
                    [
                        (p0[0], p0[1], cur_z),
                        (p1[0], p1[1], cur_z),
                        (p1[0], p1[1], nz),
                        (p0[0], p0[1], nz),
                    ],
                    [(u0, 0.28), (u1, 0.28), (u1, vt), (u0, vt)],
                    mat_key,
                )
                cur_z = nz
                rem_h -= step

        u_acc += seg


def _roof_uv(x: float, y: float, proj: LocalProjection, use_ortho: bool, scale_m: float = 4.0) -> Tuple[float, float]:
    if use_ortho:
        return proj.xy_to_uv(x, y)
    return (x / scale_m, y / scale_m)


def _add_flat_roof_with_parapet(
    batch: BuildingMeshBatch,
    ring_ccw: List[Point2D],
    holes: List[List[Point2D]],
    z_top: float,
    wall_mat: str,
    roof_mat: str,
    proj: LocalProjection,
    use_ortho: bool,
    area_m2: float,
) -> None:
    """Flat roof with a subtle architectural parapet rim (+0.42m) and rooftop unit on large roofs."""
    parapet_h = 0.42 if area_m2 > 45.0 else 0.0
    z_roof_deck = z_top
    z_parapet = z_top + parapet_h

    # Main roof deck
    merged = merge_holes_into_ring(ring_ccw, holes) if holes else ring_ccw
    for a, b, c in triangulate_polygon_earclip(merged):
        pa, pb, pc = merged[a], merged[b], merged[c]
        batch.add_face(
            [(pa[0], pa[1], z_roof_deck), (pb[0], pb[1], z_roof_deck), (pc[0], pc[1], z_roof_deck)],
            [
                _roof_uv(pa[0], pa[1], proj, use_ortho),
                _roof_uv(pb[0], pb[1], proj, use_ortho),
                _roof_uv(pc[0], pc[1], proj, use_ortho),
            ],
            roof_mat,
        )

    # Low parapet rim around outer perimeter
    if parapet_h > 0.0:
        inner = offset_polygon(ring_ccw, -0.35)
        n = len(ring_ccw)
        if len(inner) == n:
            for i in range(n):
                p0, p1 = ring_ccw[i], ring_ccw[(i + 1) % n]
                q0, q1 = inner[i], inner[(i + 1) % n]
                seg = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                if seg < 0.05:
                    continue
                # Outer lip
                batch.add_face(
                    [(p0[0], p0[1], z_roof_deck), (p1[0], p1[1], z_roof_deck), (p1[0], p1[1], z_parapet), (p0[0], p0[1], z_parapet)],
                    [(0, 0), (seg / 3.0, 0), (seg / 3.0, 0.12), (0, 0.12)],
                    wall_mat,
                )
                # Top cap of parapet
                batch.add_face(
                    [(p0[0], p0[1], z_parapet), (p1[0], p1[1], z_parapet), (q1[0], q1[1], z_parapet), (q0[0], q0[1], z_parapet)],
                    [(0, 0), (seg / 2.0, 0), (seg / 2.0, 0.2), (0, 0.2)],
                    "Roof_Flat_Gray",
                )
                # Inner lip
                batch.add_face(
                    [(q1[0], q1[1], z_roof_deck), (q0[0], q0[1], z_roof_deck), (q0[0], q0[1], z_parapet), (q1[0], q1[1], z_parapet)],
                    [(0, 0), (seg / 3.0, 0), (seg / 3.0, 0.12), (0, 0.12)],
                    "Roof_Flat_Gray",
                )


def _add_pitched_or_domed_roof(
    batch: BuildingMeshBatch,
    ring_ccw: List[Point2D],
    holes: List[List[Point2D]],
    z_eave: float,
    z_peak: float,
    roof_shape: str,
    wall_mat: str,
    roof_mat: str,
    proj: LocalProjection,
) -> None:
    """Build gabled, hipped, mansard, pyramidal, skillion, dome, or onion roofs."""
    n = len(ring_ccw)
    roof_h = z_peak - z_eave
    if n < 3 or roof_h <= 0.1:
        _add_flat_roof_with_parapet(batch, ring_ccw, holes, z_eave, wall_mat, roof_mat, proj, False, abs(signed_area(ring_ccw)))
        return

    cx, cy = polygon_centroid(ring_ccw)

    # 1. Dome / Onion with proper architectural drum + cupola (key for cathedrals & chapels!)
    if roof_shape in ("dome", "onion"):
        radii = [math.hypot(p[0] - cx, p[1] - cy) for p in ring_ccw]
        avg_r = max(1.0, sum(radii) / len(radii))
        segs = max(12, min(20, n if n >= 12 else 16))

        # Base cap so drum sits cleanly on non-circular footprint
        for a, b, c in triangulate_polygon_earclip(ring_ccw):
            pa, pb, pc = ring_ccw[a], ring_ccw[b], ring_ccw[c]
            batch.add_face(
                [(pa[0], pa[1], z_eave), (pb[0], pb[1], z_eave), (pc[0], pc[1], z_eave)],
                [(pa[0] / 4.0, pa[1] / 4.0), (pb[0] / 4.0, pb[1] / 4.0), (pc[0] / 4.0, pc[1] / 4.0)],
                roof_mat,
            )

        # Cylindrical/octagonal drum (bottom 35% of roof_h) using wall material
        drum_h = roof_h * 0.34
        z_drum_top = z_eave + drum_h
        drum_r = avg_r * 0.92
        cupola_h = roof_h - drum_h

        drum_bot = [
            (cx + math.cos(2.0 * math.pi * s / segs) * drum_r, cy + math.sin(2.0 * math.pi * s / segs) * drum_r, z_eave)
            for s in range(segs)
        ]
        drum_top = [
            (cx + math.cos(2.0 * math.pi * s / segs) * drum_r, cy + math.sin(2.0 * math.pi * s / segs) * drum_r, z_drum_top)
            for s in range(segs)
        ]
        for s in range(segs):
            sn = (s + 1) % segs
            u0, u1 = s / segs * 4.0, (s + 1) / segs * 4.0
            batch.add_face([drum_bot[s], drum_bot[sn], drum_top[sn], drum_top[s]], [(u0, 0.28), (u1, 0.28), (u1, 0.72), (u0, 0.72)], wall_mat)

        # Lathed cupola profile above drum
        rings_profile = (
            [(0.0, 0.94), (0.18, 1.08), (0.42, 0.96), (0.68, 0.56), (0.86, 0.22), (1.0, 0.0)]
            if roof_shape == "onion"
            else [(0.0, 0.96), (0.24, 1.02), (0.50, 0.86), (0.76, 0.54), (0.92, 0.22), (1.0, 0.0)]
        )

        ring_pts_3d: List[List[Tuple[float, float, float]]] = []
        for hf, rf in rings_profile[:-1]:
            z = z_drum_top + hf * cupola_h
            rad = avg_r * rf
            pts = []
            for s in range(segs):
                ang = 2.0 * math.pi * s / segs
                pts.append((cx + math.cos(ang) * rad, cy + math.sin(ang) * rad, z))
            ring_pts_3d.append(pts)

        for r_idx in range(len(ring_pts_3d) - 1):
            r0 = ring_pts_3d[r_idx]
            r1 = ring_pts_3d[r_idx + 1]
            v0 = r_idx / len(rings_profile)
            v1 = (r_idx + 1) / len(rings_profile)
            for s in range(segs):
                sn = (s + 1) % segs
                u0, u1 = s / segs, (s + 1) / segs
                batch.add_face([r0[s], r0[sn], r1[sn], r1[s]], [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], roof_mat)

        # Apex fan
        apex = (cx, cy, z_peak)
        top_ring = ring_pts_3d[-1]
        for s in range(segs):
            sn = (s + 1) % segs
            batch.add_face([top_ring[s], top_ring[sn], apex], [(0, 0.9), (1, 0.9), (0.5, 1.0)], roof_mat)
        return

    # 1b. Round / Barrel Vault roof (roof:shape=round, e.g. arched cathedral entrances)
    if roof_shape == "round" and not holes:
        (ocx, ocy), (ux, uy), (vx, vy), hu, hv = oriented_bbox(ring_ccw)
        arch_steps = 8
        # Build semicircular arch ribs along axis_u spanning [-hv, +hv] along axis_v
        rib_start = []
        rib_end = []
        for k in range(arch_steps + 1):
            ang = math.pi * (k / arch_steps)  # 0 -> pi
            v_off = -math.cos(ang) * hv
            z_off = math.sin(ang) * roof_h
            rib_start.append((ocx - ux * hu + vx * v_off, ocy - uy * hu + vy * v_off, z_eave + z_off))
            rib_end.append((ocx + ux * hu + vx * v_off, ocy + uy * hu + vy * v_off, z_eave + z_off))

        for k in range(arch_steps):
            batch.add_face(
                [rib_start[k], rib_end[k], rib_end[k + 1], rib_start[k + 1]],
                [(0.0, k / arch_steps), (hu * 2.0 / 3.5, k / arch_steps), (hu * 2.0 / 3.5, (k + 1) / arch_steps), (0.0, (k + 1) / arch_steps)],
                roof_mat,
            )
        # Front & back semicircular end caps
        c_start = (ocx - ux * hu, ocy - uy * hu, z_eave)
        c_end = (ocx + ux * hu, ocy + uy * hu, z_eave)
        for k in range(arch_steps):
            batch.add_face([c_start, rib_start[k + 1], rib_start[k]], [(0.5, 0.28), (1.0, 0.6), (0.0, 0.6)], wall_mat)
            batch.add_face([c_end, rib_end[k], rib_end[k + 1]], [(0.5, 0.28), (0.0, 0.6), (1.0, 0.6)], wall_mat)
        return

    # 2. Mansard (inward inset top deck + sloped skirt)
    if roof_shape == "mansard":
        inset_d = min(2.2, max(0.8, math.sqrt(abs(signed_area(ring_ccw))) * 0.12))
        inner = offset_polygon(ring_ccw, -inset_d)
        if len(inner) == n and signed_area(inner) > 1.0:
            for i in range(n):
                p0, p1 = ring_ccw[i], ring_ccw[(i + 1) % n]
                q0, q1 = inner[i], inner[(i + 1) % n]
                seg = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                batch.add_face(
                    [(p0[0], p0[1], z_eave), (p1[0], p1[1], z_eave), (q1[0], q1[1], z_peak), (q0[0], q0[1], z_peak)],
                    [(0, 0), (seg / 3.0, 0), (seg / 3.0, roof_h / 3.0), (0, roof_h / 3.0)],
                    roof_mat,
                )
            for a, b, c in triangulate_polygon_earclip(inner):
                pa, pb, pc = inner[a], inner[b], inner[c]
                batch.add_face(
                    [(pa[0], pa[1], z_peak), (pb[0], pb[1], z_peak), (pc[0], pc[1], z_peak)],
                    [(pa[0] / 4.0, pa[1] / 4.0), (pb[0] / 4.0, pb[1] / 4.0), (pc[0] / 4.0, pc[1] / 4.0)],
                    roof_mat,
                )
            return

    # 3. Gabled / Hipped along oriented bounding box long axis (for clean rectangular/convex footprints)
    if roof_shape in ("gabled", "hipped", "half-hipped") and not holes and n <= 8:
        (ocx, ocy), (ux, uy), (vx, vy), hu, hv = oriented_bbox(ring_ccw)
        ridge_inset = hv * 0.85 if roof_shape == "hipped" else (hv * 0.35 if roof_shape == "half-hipped" else 0.0)
        ridge_half = max(0.2, hu - ridge_inset)
        r0 = (ocx - ux * ridge_half, ocy - uy * ridge_half, z_peak)
        r1 = (ocx + ux * ridge_half, ocy + uy * ridge_half, z_peak)

        # Project each edge onto the ridge: connect each edge to nearest ridge segment/end
        for i in range(n):
            p0 = ring_ccw[i]
            p1 = ring_ccw[(i + 1) % n]
            u0 = (p0[0] - ocx) * ux + (p0[1] - ocy) * uy
            u1 = (p1[0] - ocx) * ux + (p1[1] - ocy) * uy
            # Clamp projections onto ridge [-ridge_half, +ridge_half]
            tu0 = max(-ridge_half, min(ridge_half, u0))
            tu1 = max(-ridge_half, min(ridge_half, u1))
            q0 = (ocx + ux * tu0, ocy + uy * tu0, z_peak)
            q1 = (ocx + ux * tu1, ocy + uy * tu1, z_peak)
            seg = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            qdist = math.hypot(q1[0] - q0[0], q1[1] - q0[1])

            if qdist < 0.08:
                # Gable end triangle (wall material for gabled, roof material for hipped)
                m = wall_mat if roof_shape == "gabled" else roof_mat
                batch.add_face(
                    [(p0[0], p0[1], z_eave), (p1[0], p1[1], z_eave), q0],
                    [(0, 0.28), (seg / 3.0, 0.28), (seg / 6.0, 0.28 + roof_h / 6.0)],
                    m,
                )
            else:
                batch.add_face(
                    [(p0[0], p0[1], z_eave), (p1[0], p1[1], z_eave), q1, q0],
                    [(0, 0), (seg / 3.5, 0), (seg / 3.5, hv / 3.5), (0, hv / 3.5)],
                    roof_mat,
                )
        return

    # 4. Pyramidal / general pitched fallback (clean fan to centroid apex)
    apex = (cx, cy, z_peak)
    for i in range(n):
        p0 = ring_ccw[i]
        p1 = ring_ccw[(i + 1) % n]
        seg = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        batch.add_face(
            [(p0[0], p0[1], z_eave), (p1[0], p1[1], z_eave), apex],
            [(0, 0), (seg / 3.5, 0), (seg / 7.0, roof_h / 3.5)],
            roof_mat,
        )


def build_all_buildings(
    scene: OSMSceneData,
    proj: LocalProjection,
    z_sampler: TerrainSampler,
    cfg: GenerationConfig,
) -> Tuple[BuildingMeshBatch, BuildingMeshBatch, List[Dict]]:
    """Build all buildings into two batches: standard city buildings + landmarks.

    Returns (city_batch, landmark_batch, landmark_metadata_list).
    """
    city_batch = BuildingMeshBatch()
    landmark_batch = BuildingMeshBatch()
    landmark_meta: List[Dict] = []

    # Precompute centroids of building:parts so we skip coarse outer building boxes
    part_centroids = [polygon_centroid(p.outer) for p in scene.building_parts if len(p.outer) >= 3]

    # Filter buildings that are already represented by building:parts
    active_buildings: List[BuildingData] = []
    for b in scene.buildings:
        ring = ensure_ccw(b.outer)
        if len(ring) < 3 or abs(signed_area(ring)) < 2.0:
            continue
        # Check if 2+ building:parts sit inside this outline
        inside_parts = sum(1 for pc in part_centroids if point_in_polygon(pc, ring))
        if inside_parts >= 2:
            continue
        active_buildings.append(b)

    all_items = active_buildings + list(scene.building_parts)

    for b in all_items:
        ring = ensure_ccw(b.outer)
        area_m2 = abs(signed_area(ring))
        if len(ring) < 3 or area_m2 < 2.0:
            continue

        b.style = classify_building_style(b, area_m2)
        z_min, z_wall_top, z_roof_top = resolve_building_heights(b, cfg, area_m2)

        # Ground elevation at footprint (sink foundation -0.6m so buildings never float on slopes!)
        zs = [z_sampler.sample(p[0], p[1]) for p in ring]
        z_ground_min = min(zs)
        z_ground_ref = sum(zs) / len(zs)
        z_base = (z_ground_min - 0.6) if z_min <= 0.01 else (z_ground_ref + z_min)
        z_eave = z_ground_ref + z_wall_top
        z_peak = z_ground_ref + z_roof_top

        wall_mat = f"Facade_{b.style.capitalize()}"
        roof_mat = _quantize_roof_mat_key(b, cfg)
        use_ortho = roof_mat == "Roof_Ortho"

        target_batch = landmark_batch if b.is_landmark else city_batch

        # Walls (outer + courtyard holes)
        _add_walls(target_batch, ring, z_base, z_eave, wall_mat, cfg, is_hole=False)
        for hole in b.holes:
            h_ccw = ensure_ccw(hole)
            if len(h_ccw) >= 3:
                _add_walls(target_batch, h_ccw, z_base, z_eave, wall_mat, cfg, is_hole=True)

        # Roof
        if b.roof_shape == "flat" or z_peak <= z_eave + 0.15:
            _add_flat_roof_with_parapet(
                target_batch, ring, b.holes, z_eave, wall_mat, roof_mat, proj, use_ortho, area_m2
            )
        else:
            _add_pitched_or_domed_roof(
                target_batch, ring, b.holes, z_eave, z_peak, b.roof_shape, wall_mat, roof_mat, proj
            )

        if b.is_landmark:
            cx, cy = polygon_centroid(ring)
            landmark_meta.append({
                "osm_id": b.osm_id,
                "name": b.tags.get("name", b.tags.get("building", "Landmark")),
                "x": round(cx, 2),
                "y": round(cy, 2),
                "height_m": round(z_roof_top, 2),
                "roof_shape": b.roof_shape,
            })

    return (city_batch, landmark_batch, landmark_meta)
