"""Planar, zero-z-fighting ground, road, sidewalk, plaza, railway, and water builder.

Uses Blender's native C++ Constrained Delaunay Triangulation (mathutils.geometry.delaunay_2d_cdt)
when available to merge overlapping road intersections into a single clean planar mesh,
with a pure-Python fallback for headless testing outside Blender.
"""

import math
from typing import Dict, List, Optional, Tuple

from ..core.config import GenerationConfig
from ..core.osm_model import AreaData, OSMSceneData, Point2D, RailwayData, RoadData
from ..core.projection import LocalProjection
from ..core.terrain_fetcher import TerrainSampler
from .poly2d import (
    buffer_polyline_to_polygon,
    clean_ring,
    ensure_ccw,
    merge_holes_into_ring,
    offset_polygon,
    signed_area,
    triangulate_polygon_earclip,
)

try:
    import bpy
    import bmesh
    from mathutils import Vector
    from mathutils.geometry import delaunay_2d_cdt
    _HAS_BPY = True
except ImportError:
    bpy = None
    bmesh = None
    Vector = None
    delaunay_2d_cdt = None
    _HAS_BPY = False


MeshDataTuple = Tuple[
    List[Tuple[float, float, float]],  # verts
    List[Tuple[int, ...]],             # faces
    List[Tuple[float, float]],         # face-corner UVs (flattened per face loop)
]


def _subdivide_polyline(points: List[Point2D], max_seg_m: float = 12.0) -> List[Point2D]:
    """Subdivide long polyline segments so roads conform smoothly to DEM terrain without poking."""
    if len(points) < 2:
        return list(points)
    out: List[Point2D] = [points[0]]
    for i in range(len(points) - 1):
        p0, p1 = points[i], points[i + 1]
        d = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if d > max_seg_m:
            steps = int(math.ceil(d / max_seg_m))
            for k in range(1, steps):
                t = k / steps
                out.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
        out.append(p1)
    return out


def _subdivide_ring(ring: List[Point2D], max_seg_m: float = 15.0) -> List[Point2D]:
    if len(ring) < 3:
        return list(ring)
    out: List[Point2D] = []
    n = len(ring)
    for i in range(n):
        p0, p1 = ring[i], ring[(i + 1) % n]
        out.append(p0)
        d = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if d > max_seg_m:
            steps = int(math.ceil(d / max_seg_m))
            for k in range(1, steps):
                t = k / steps
                out.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
    return out


def _union_polygons_planar(
    polygons: List[List[Point2D]],
    z_sampler: TerrainSampler,
    z_offset: float,
    uv_scale_m: float = 4.0,
    subdivide_for_dem: bool = False,
) -> MeshDataTuple:
    """Merge a list of 2D CCW polygons into a single non-overlapping planar mesh.

    Inside Blender, uses delaunay_2d_cdt(output_type=3) which computes the exact
    2D union of all overlapping polygons (ideal for road intersections!).
    """
    valid_polys = []
    for p in polygons:
        ccw = ensure_ccw(p)
        if len(ccw) >= 3 and abs(signed_area(ccw)) > 0.1:
            valid_polys.append(_subdivide_ring(ccw, 14.0) if subdivide_for_dem else ccw)
    if not valid_polys:
        return ([], [], [])

    if _HAS_BPY and delaunay_2d_cdt is not None:
        all_verts_2d: List[Vector] = []
        all_faces: List[List[int]] = []
        for poly in valid_polys:
            start = len(all_verts_2d)
            for x, y in poly:
                all_verts_2d.append(Vector((x, y)))
            all_faces.append(list(range(start, start + len(poly))))

        try:
            # output_type=3 -> CDT_INSIDE_WITH_HOLES (exact union of overlapping faces!)
            out_verts, _out_edges, out_faces, _ov, _oe, _of = delaunay_2d_cdt(
                all_verts_2d, [], all_faces, 3, 1e-4
            )
            if out_verts and out_faces:
                verts_3d = [
                    (v.x, v.y, z_sampler.sample(v.x, v.y) + z_offset)
                    for v in out_verts
                ]
                faces = [tuple(f) for f in out_faces if len(f) >= 3]
                uvs: List[Tuple[float, float]] = []
                for f in faces:
                    for vi in f:
                        vx, vy, _ = verts_3d[vi]
                        uvs.append((vx / uv_scale_m, vy / uv_scale_m))
                return (verts_3d, faces, uvs)
        except Exception:
            pass

    # Pure-Python fallback (ear-clipping per polygon)
    verts_3d: List[Tuple[float, float, float]] = []
    faces: List[Tuple[int, ...]] = []
    uvs: List[Tuple[float, float]] = []
    for poly in valid_polys:
        base = len(verts_3d)
        for x, y in poly:
            verts_3d.append((x, y, z_sampler.sample(x, y) + z_offset))
        for a, b, c in triangulate_polygon_earclip(poly):
            faces.append((base + a, base + b, base + c))
            for idx in (base + a, base + b, base + c):
                vx, vy, _ = verts_3d[idx]
                uvs.append((vx / uv_scale_m, vy / uv_scale_m))
    return (verts_3d, faces, uvs)


def _extrude_flat_slab(
    polygons_with_holes: List[Tuple[List[Point2D], List[List[Point2D]]]],
    z_sampler: TerrainSampler,
    z_top: float,
    z_bottom: float,
    uv_scale_m: float = 3.0,
) -> MeshDataTuple:
    """Build raised flat slabs with vertical curb skirts (sidewalks, plazas, platforms)."""
    verts_3d: List[Tuple[float, float, float]] = []
    faces: List[Tuple[int, ...]] = []
    uvs: List[Tuple[float, float]] = []

    for outer, holes in polygons_with_holes:
        ring = ensure_ccw(outer)
        if len(ring) < 3 or abs(signed_area(ring)) < 0.2:
            continue

        # Top surface (with holes spliced if present)
        merged = merge_holes_into_ring(ring, holes) if holes else ring
        base = len(verts_3d)
        for x, y in merged:
            verts_3d.append((x, y, z_sampler.sample(x, y) + z_top))
        for a, b, c in triangulate_polygon_earclip(merged):
            faces.append((base + a, base + b, base + c))
            for idx in (base + a, base + b, base + c):
                vx, vy, _ = verts_3d[idx]
                uvs.append((vx / uv_scale_m, vy / uv_scale_m))

        # Vertical curb skirt around outer ring
        n = len(ring)
        u_acc = 0.0
        for i in range(n):
            p0 = ring[i]
            p1 = ring[(i + 1) % n]
            seg_len = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if seg_len < 1e-4:
                continue
            z0 = z_sampler.sample(p0[0], p0[1])
            z1 = z_sampler.sample(p1[0], p1[1])
            b_idx = len(verts_3d)
            verts_3d.append((p0[0], p0[1], z0 + z_bottom))
            verts_3d.append((p1[0], p1[1], z1 + z_bottom))
            verts_3d.append((p1[0], p1[1], z1 + z_top))
            verts_3d.append((p0[0], p0[1], z0 + z_top))
            faces.append((b_idx, b_idx + 1, b_idx + 2, b_idx + 3))
            h_curb = z_top - z_bottom
            uvs.extend([
                (u_acc / uv_scale_m, 0.0),
                ((u_acc + seg_len) / uv_scale_m, 0.0),
                ((u_acc + seg_len) / uv_scale_m, h_curb / uv_scale_m),
                (u_acc / uv_scale_m, h_curb / uv_scale_m),
            ])
            u_acc += seg_len

    return (verts_3d, faces, uvs)


def _build_rail_strips(
    railways: List[RailwayData],
    z_sampler: TerrainSampler,
    z_base: float = 0.07,
) -> Tuple[MeshDataTuple, MeshDataTuple]:
    """Build railway ballast beds and twin 3D steel rail bars (1.0m tram / 1.52m rail)."""
    bed_polys: List[List[Point2D]] = []
    rail_verts: List[Tuple[float, float, float]] = []
    rail_faces: List[Tuple[int, ...]] = []
    rail_uvs: List[Tuple[float, float]] = []

    rail_w = 0.08
    rail_h = 0.09

    for rw in railways:
        if len(rw.points) < 2:
            continue
        is_tram = rw.railway_type == "tram"
        # Russian standard gauge = 1.52m; Kaliningrad tram gauge = 1.00m
        gauge = 1.00 if is_tram else 1.52
        half_g = gauge * 0.5

        if not is_tram:
            bed = buffer_polyline_to_polygon(rw.points, rw.width * 0.5, round_caps=False)
            if bed:
                bed_polys.append(bed)

        # Twin steel rails along polyline
        for side in (-1.0, 1.0):
            offset = side * half_g
            pts = rw.points
            for i in range(len(pts) - 1):
                p0, p1 = pts[i], pts[i + 1]
                dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                seg = math.hypot(dx, dy)
                if seg < 0.05:
                    continue
                nx, ny = -dy / seg, dx / seg
                c0x, c0y = p0[0] + nx * offset, p0[1] + ny * offset
                c1x, c1y = p1[0] + nx * offset, p1[1] + ny * offset
                hw = rail_w * 0.5
                z0 = z_sampler.sample(c0x, c0y) + z_base
                z1 = z_sampler.sample(c1x, c1y) + z_base
                zt0 = z0 + rail_h
                zt1 = z1 + rail_h

                b = len(rail_verts)
                rail_verts.extend([
                    (c0x - nx * hw, c0y - ny * hw, z0),
                    (c0x + nx * hw, c0y + ny * hw, z0),
                    (c0x + nx * hw, c0y + ny * hw, zt0),
                    (c0x - nx * hw, c0y - ny * hw, zt0),
                    (c1x - nx * hw, c1y - ny * hw, z1),
                    (c1x + nx * hw, c1y + ny * hw, z1),
                    (c1x + nx * hw, c1y + ny * hw, zt1),
                    (c1x - nx * hw, c1y - ny * hw, zt1),
                ])
                # Top, left, right faces of rail
                for quad in ((b + 3, b + 2, b + 6, b + 7), (b + 0, b + 3, b + 7, b + 4), (b + 1, b + 5, b + 6, b + 2)):
                    rail_faces.append(quad)
                    rail_uvs.extend([(0.0, 0.0), (1.0, 0.0), (1.0, seg), (0.0, seg)])

    bed_mesh = _union_polygons_planar(bed_polys, z_sampler, z_offset=0.055, uv_scale_m=3.5)
    return (bed_mesh, (rail_verts, rail_faces, rail_uvs))


def build_base_terrain_mesh(
    proj: LocalProjection,
    z_sampler: TerrainSampler,
    resolution: int = 32,
) -> MeshDataTuple:
    """Build the base ground grid covering the bbox (with ortho UV in [0,1])."""
    nx = max(2, resolution)
    ny = max(2, resolution)
    verts: List[Tuple[float, float, float]] = []
    faces: List[Tuple[int, ...]] = []
    uvs: List[Tuple[float, float]] = []

    for iy in range(ny + 1):
        v = iy / ny
        y = proj.min_y + v * proj.height_m
        for ix in range(nx + 1):
            u = ix / nx
            x = proj.min_x + u * proj.width_m
            verts.append((x, y, z_sampler.sample(x, y)))

    stride = nx + 1
    for iy in range(ny):
        for ix in range(nx):
            i00 = iy * stride + ix
            i10 = i00 + 1
            i11 = i00 + stride + 1
            i01 = i00 + stride
            faces.append((i00, i10, i11, i01))
            u0, u1 = ix / nx, (ix + 1) / nx
            v0, v1 = iy / ny, (iy + 1) / ny
            uvs.extend([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])

    return (verts, faces, uvs)


def build_all_ground_layers(
    scene: OSMSceneData,
    proj: LocalProjection,
    z_sampler: TerrainSampler,
    cfg: GenerationConfig,
) -> Dict[str, MeshDataTuple]:
    """Generate all non-overlapping ground layers with crisp vertical separation (zero z-fighting)."""
    layers: Dict[str, MeshDataTuple] = {}
    has_dem = z_sampler.grid is not None
    # Extra clearance above coarse DEM triangles so terrain never pokes through flat roads/plazas
    dem_lift = 0.25 if has_dem else 0.0

    # 1. Base terrain slab (receives satellite ortho or urban ground base material)
    res = cfg.terrain_resolution if cfg.use_terrain else 8
    layers["Terrain_Base"] = build_base_terrain_mesh(proj, z_sampler, resolution=res)

    # 2. Water (ponds, rivers, streams like ручей Парковый)
    if cfg.build_water:
        water_polys = [a.outer for a in scene.water_areas]
        for ww in scene.waterways:
            pts = _subdivide_polyline(ww.points, 12.0) if has_dem else ww.points
            poly = buffer_polyline_to_polygon(pts, ww.width * 0.5, round_caps=True)
            if poly:
                water_polys.append(poly)
        if water_polys:
            layers["Water"] = _union_polygons_planar(
                water_polys, z_sampler, z_offset=0.04 + dem_lift * 0.4, uv_scale_m=8.0, subdivide_for_dem=has_dem
            )

    # 3. Parks & grass areas
    grass_polys = [a.outer for a in scene.areas if a.category in ("grass", "forest")]
    if grass_polys:
        layers["Parks_Grass"] = _union_polygons_planar(
            grass_polys, z_sampler, z_offset=0.08 + dem_lift * 0.6, uv_scale_m=6.0, subdivide_for_dem=has_dem
        )

    # 4. Parking lots
    parking_polys = [a.outer for a in scene.areas if a.category == "parking"]
    if parking_polys:
        layers["Parking_Lots"] = _union_polygons_planar(
            parking_polys, z_sampler, z_offset=0.12 + dem_lift * 0.8, uv_scale_m=5.0, subdivide_for_dem=has_dem
        )

    # 5. Vehicular roadways (asphalt vs cobblestone) — unified planar mesh!
    if cfg.build_roads and scene.roads:
        asphalt_polys: List[List[Point2D]] = []
        cobble_polys: List[List[Point2D]] = []

        for rd in scene.roads:
            pts = _subdivide_polyline(rd.points, 12.0) if has_dem else rd.points
            poly = buffer_polyline_to_polygon(pts, rd.width * 0.5, round_caps=True)
            if not poly:
                continue
            surf = rd.surface.lower()
            if surf in ("cobblestone", "sett", "unhewn_cobblestone", "paving_stones"):
                cobble_polys.append(poly)
            else:
                asphalt_polys.append(poly)

        if asphalt_polys:
            layers["Roads_Asphalt"] = _union_polygons_planar(
                asphalt_polys, z_sampler, z_offset=0.16 + dem_lift, uv_scale_m=5.0, subdivide_for_dem=has_dem
            )
        if cobble_polys:
            layers["Roads_Cobblestone"] = _union_polygons_planar(
                cobble_polys, z_sampler, z_offset=0.19 + dem_lift, uv_scale_m=3.0, subdivide_for_dem=has_dem
            )

    # 6. Plazas, footways & railway platforms (raised with crisp 14cm curbs for first-person!)
    if cfg.build_plazas:
        plaza_items: List[Tuple[List[Point2D], List[List[Point2D]]]] = []
        for a in scene.areas:
            if a.category in ("plaza", "railway_platform"):
                outer = _subdivide_ring(a.outer, 14.0) if has_dem else a.outer
                plaza_items.append((outer, a.holes))
        if plaza_items:
            layers["Plazas_Paved"] = _extrude_flat_slab(
                plaza_items,
                z_sampler,
                z_top=0.16 + dem_lift + cfg.curb_height,
                z_bottom=0.08 + dem_lift * 0.5,
                uv_scale_m=3.0,
            )

    if cfg.build_sidewalks and scene.footways:
        fw_polys = [
            buffer_polyline_to_polygon(
                _subdivide_polyline(fw.points, 12.0) if has_dem else fw.points,
                fw.width * 0.5,
                round_caps=True,
            )
            for fw in scene.footways
        ]
        fw_polys = [p for p in fw_polys if p]
        if fw_polys:
            layers["Footways_Paths"] = _union_polygons_planar(
                fw_polys, z_sampler, z_offset=0.24 + dem_lift, uv_scale_m=2.5, subdivide_for_dem=has_dem
            )

    # 7. Railways & Tramways
    if cfg.build_railways and scene.railways:
        bed_mesh, rails_mesh = _build_rail_strips(scene.railways, z_sampler, z_base=0.22 + dem_lift)
        if bed_mesh[0]:
            layers["Railways_Ballast"] = bed_mesh
        if rails_mesh[0]:
            layers["Railways_Steel"] = rails_mesh

    return layers
