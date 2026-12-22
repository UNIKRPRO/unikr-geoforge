"""Game-ready instanced low-poly tree template generator for Blender & Godot 4."""

import math
from typing import Dict, List, Tuple

from ..core.osm_model import TreeData
from ..core.terrain_fetcher import TerrainSampler


TreeMeshTemplate = Tuple[
    List[Tuple[float, float, float]],  # verts
    List[Tuple[int, ...]],             # faces
    List[Tuple[float, float]],         # uvs
    List[int],                         # mat_indices (0 = Bark, 1 = Foliage)
]


def _add_cylinder(
    verts: list,
    faces: list,
    uvs: list,
    mats: list,
    r_bot: float,
    r_top: float,
    z0: float,
    z1: float,
    segs: int,
    mat_idx: int,
    cx: float = 0.0,
    cy: float = 0.0,
) -> None:
    base = len(verts)
    for s in range(segs):
        ang = 2.0 * math.pi * s / segs
        ca, sa = math.cos(ang), math.sin(ang)
        verts.append((cx + ca * r_bot, cy + sa * r_bot, z0))
        verts.append((cx + ca * r_top, cy + sa * r_top, z1))
    for s in range(segs):
        sn = (s + 1) % segs
        i0, i1 = base + s * 2, base + s * 2 + 1
        j0, j1 = base + sn * 2, base + sn * 2 + 1
        faces.append((i0, j0, j1, i1))
        u0, u1 = s / segs, (s + 1) / segs
        uvs.extend([(u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0)])
        mats.append(mat_idx)


def _add_foliage_blob(
    verts: list,
    faces: list,
    uvs: list,
    mats: list,
    cx: float,
    cy: float,
    cz: float,
    rx: float,
    ry: float,
    rz: float,
    segs: int = 7,
    rings: int = 4,
    mat_idx: int = 1,
    seed: int = 0,
) -> None:
    """Create a slightly organic faceted ellipsoid crown (low-poly, crisp shading for Godot)."""
    ring_verts: List[List[int]] = []
    # Bottom pole
    bot_idx = len(verts)
    verts.append((cx, cy, cz - rz * 0.85))

    for ri in range(1, rings):
        phi = -math.pi * 0.5 + math.pi * (ri / rings)
        cp, sp = math.cos(phi), math.sin(phi)
        r_indices = []
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            # Deterministic subtle organic variation
            jitter = 1.0 + 0.12 * math.sin(ang * 3.0 + ri * 1.7 + seed)
            x = cx + math.cos(ang) * cp * rx * jitter
            y = cy + math.sin(ang) * cp * ry * jitter
            z = cz + sp * rz * (0.95 + 0.08 * math.cos(ang * 2.0 + seed))
            r_indices.append(len(verts))
            verts.append((x, y, z))
        ring_verts.append(r_indices)

    top_idx = len(verts)
    verts.append((cx, cy, cz + rz))

    # Bottom cap
    first_r = ring_verts[0]
    for s in range(segs):
        sn = (s + 1) % segs
        faces.append((bot_idx, first_r[sn], first_r[s]))
        uvs.extend([(0.5, 0.0), (1.0, 0.25), (0.0, 0.25)])
        mats.append(mat_idx)

    # Middle bands
    for ri in range(len(ring_verts) - 1):
        r0, r1 = ring_verts[ri], ring_verts[ri + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            faces.append((r0[s], r0[sn], r1[sn], r1[s]))
            uvs.extend([(0.0, 0.25), (1.0, 0.25), (1.0, 0.75), (0.0, 0.75)])
            mats.append(mat_idx)

    # Top cap
    last_r = ring_verts[-1]
    for s in range(segs):
        sn = (s + 1) % segs
        faces.append((last_r[s], last_r[sn], top_idx))
        uvs.extend([(0.0, 0.75), (1.0, 0.75), (0.5, 1.0)])
        mats.append(mat_idx)


def build_tree_templates() -> Dict[str, TreeMeshTemplate]:
    """Build 3 unit-normalized game-ready tree mesh templates (unit height=1.0, crown radius~0.4).

    Templates are scaled per-instance to match exact OSM/satellite crown radius and height!
    """
    templates: Dict[str, TreeMeshTemplate] = {}

    # 1. Deciduous Broadleaf (park/street oak/linden — multi-cluster crown, ~160 tris)
    v, f, u, m = [], [], [], []
    _add_cylinder(v, f, u, m, r_bot=0.045, r_top=0.025, z0=-0.05, z1=0.45, segs=6, mat_idx=0)
    _add_foliage_blob(v, f, u, m, 0.0, 0.0, 0.66, 0.36, 0.36, 0.30, segs=7, rings=4, mat_idx=1, seed=1)
    _add_foliage_blob(v, f, u, m, 0.16, 0.10, 0.56, 0.22, 0.22, 0.20, segs=6, rings=3, mat_idx=1, seed=2)
    _add_foliage_blob(v, f, u, m, -0.15, -0.11, 0.58, 0.23, 0.21, 0.19, segs=6, rings=3, mat_idx=1, seed=3)
    templates["deciduous_a"] = (v, f, u, m)

    # 2. Deciduous Tall Park Tree (birch/poplar silhouette)
    v, f, u, m = [], [], [], []
    _add_cylinder(v, f, u, m, r_bot=0.038, r_top=0.020, z0=-0.05, z1=0.52, segs=6, mat_idx=0)
    _add_foliage_blob(v, f, u, m, 0.0, 0.0, 0.68, 0.28, 0.28, 0.34, segs=7, rings=4, mat_idx=1, seed=5)
    _add_foliage_blob(v, f, u, m, -0.10, 0.12, 0.52, 0.20, 0.20, 0.18, segs=6, rings=3, mat_idx=1, seed=6)
    templates["deciduous_b"] = (v, f, u, m)

    # 3. Conifer (spruce/pine — 3 stacked cones)
    v, f, u, m = [], [], [], []
    _add_cylinder(v, f, u, m, r_bot=0.042, r_top=0.018, z0=-0.05, z1=0.35, segs=6, mat_idx=0)
    for tier, (z0, z1, r0, r1) in enumerate([
        (0.22, 0.60, 0.34, 0.06),
        (0.45, 0.82, 0.26, 0.04),
        (0.68, 1.00, 0.18, 0.005),
    ]):
        _add_cylinder(v, f, u, m, r_bot=r0, r_top=r1, z0=z0, z1=z1, segs=7, mat_idx=1)
    templates["conifer"] = (v, f, u, m)

    return templates


def build_tree_instance_transforms(
    trees: List[TreeData],
    z_sampler: TerrainSampler,
) -> List[Dict]:
    """Compute per-tree template choice, position, rotation, and scale."""
    instances: List[Dict] = []
    for idx, t in enumerate(trees):
        z = z_sampler.sample(t.x, t.y)
        if t.species == "conifer":
            tpl = "conifer"
        else:
            tpl = "deciduous_a" if (idx % 2 == 0) else "deciduous_b"

        # Deterministic rotation from coordinates
        rot_z = ((int(abs(t.x * 13.7 + t.y * 29.3)) % 360) * math.pi) / 180.0
        scale_xy = max(0.5, t.crown_radius / 0.38)
        scale_z = max(3.5, t.height)

        instances.append({
            "template": tpl,
            "x": round(t.x, 3),
            "y": round(t.y, 3),
            "z": round(z, 3),
            "rot_z": round(rot_z, 4),
            "scale_xy": round(scale_xy, 3),
            "scale_z": round(scale_z, 3),
            "source": t.source,
        })
    return instances
