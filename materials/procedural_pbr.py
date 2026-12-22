"""Pure-numpy baked PBR texture generator + Blender Principled BSDF material library.

Generates crisp tileable Albedo + Roughness textures as packed PNG/Blender images
so every material exports 1-to-1 via glTF 2.0 into Godot 4 (no lost Blender nodes!).
"""

from typing import Dict, Optional, Tuple
import numpy as np

from ..core.image_io import numpy_to_blender_image

try:
    import bpy
    _HAS_BPY = True
except ImportError:
    bpy = None
    _HAS_BPY = False


def _seeded_noise(h: int, w: int, seed: int, scale: float = 1.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.random((h, w), dtype=np.float32) * scale


def _generate_facade_trimsheet(
    style: str,
    size: int = 512,
) -> Tuple[np.ndarray, np.ndarray]:
    """Generate a first-person architectural facade trimsheet (albedo RGB, roughness gray).

    Layout (top-down image, so bottom of image = V=0 ground floor):
      - Bottom 28% (V in [0.00, 0.28]): Ground floor (plinth, shopfront windows, doors)
      - Top 72% (V in [0.28, 1.00]): 2 upper floors with realistic window frames, sills, mullions
    """
    albedo = np.zeros((size, size, 3), dtype=np.float32)
    rough = np.full((size, size), 0.78, dtype=np.float32)

    palettes = {
        "historical": {
            "wall": (0.80, 0.72, 0.58),
            "plinth": (0.44, 0.41, 0.38),
            "trim": (0.90, 0.87, 0.80),
            "glass": (0.14, 0.20, 0.26),
            "frame": (0.88, 0.86, 0.82),
            "grain": 0.045,
        },
        "soviet": {
            "wall": (0.72, 0.71, 0.67),
            "plinth": (0.42, 0.42, 0.41),
            "trim": (0.60, 0.60, 0.58),
            "glass": (0.12, 0.17, 0.22),
            "frame": (0.82, 0.82, 0.80),
            "grain": 0.055,
        },
        "modern": {
            "wall": (0.36, 0.40, 0.45),
            "plinth": (0.24, 0.26, 0.29),
            "trim": (0.55, 0.59, 0.64),
            "glass": (0.18, 0.30, 0.40),
            "frame": (0.20, 0.22, 0.25),
            "grain": 0.02,
        },
        "commercial": {
            "wall": (0.76, 0.74, 0.70),
            "plinth": (0.28, 0.29, 0.32),
            "trim": (0.52, 0.50, 0.48),
            "glass": (0.15, 0.24, 0.32),
            "frame": (0.25, 0.26, 0.28),
            "grain": 0.03,
        },
        "industrial": {
            "wall": (0.58, 0.54, 0.49),
            "plinth": (0.38, 0.36, 0.34),
            "trim": (0.48, 0.46, 0.44),
            "glass": (0.18, 0.22, 0.24),
            "frame": (0.30, 0.30, 0.30),
            "grain": 0.06,
        },
        "landmark": {
            "wall": (0.91, 0.89, 0.83),
            "plinth": (0.68, 0.65, 0.60),
            "trim": (0.96, 0.94, 0.88),
            "glass": (0.16, 0.22, 0.30),
            "frame": (0.85, 0.78, 0.55),
            "grain": 0.03,
        },
    }
    p = palettes.get(style, palettes["historical"])
    noise = _seeded_noise(size, size, abs(hash(style)) % 10000, p["grain"]) - p["grain"] * 0.5

    for c in range(3):
        albedo[:, :, c] = np.clip(p["wall"][c] + noise, 0.0, 1.0)

    # Row indices (top-down: row 0 = V=1, row size-1 = V=0)
    gf_split = int(size * 0.72)  # rows [gf_split .. size) = ground floor

    # Ground floor plinth & storefront
    for c in range(3):
        albedo[gf_split:, :, c] = np.clip(p["plinth"][c] + noise[gf_split:, :], 0.0, 1.0)
    # Cornice belt separating ground floor & upper floors
    belt_h = max(4, size // 48)
    for c in range(3):
        albedo[gf_split - belt_h : gf_split + belt_h, :, c] = p["trim"][c]

    # Ground floor wide storefront window
    sf_y0 = int(size * 0.76)
    sf_y1 = int(size * 0.95)
    sf_x0 = int(size * 0.14)
    sf_x1 = int(size * 0.86)
    for c in range(3):
        albedo[sf_y0:sf_y1, sf_x0:sf_x1, c] = p["frame"][c]
        albedo[sf_y0 + 6 : sf_y1 - 6, sf_x0 + 6 : sf_x1 - 6, c] = p["glass"][c]
    rough[sf_y0 + 6 : sf_y1 - 6, sf_x0 + 6 : sf_x1 - 6] = 0.14

    # Upper floors: 2 floors stacked in rows [0 .. gf_split)
    floor_h = gf_split // 2
    for fl in range(2):
        fy0 = fl * floor_h
        fy1 = (fl + 1) * floor_h

        # Subtle horizontal floor seam / cornice
        for c in range(3):
            albedo[fy0 : fy0 + 4, :, c] = p["trim"][c] * 0.92

        if style == "modern":
            # Curtain wall glazing with sleek metal mullions
            wy0, wy1 = fy0 + int(floor_h * 0.14), fy1 - int(floor_h * 0.10)
            wx0, wx1 = int(size * 0.06), int(size * 0.94)
            for c in range(3):
                albedo[wy0:wy1, wx0:wx1, c] = p["glass"][c]
            # Vertical mullion
            mid = size // 2
            for c in range(3):
                albedo[wy0:wy1, mid - 3 : mid + 3, c] = p["frame"][c]
            rough[wy0:wy1, wx0:wx1] = 0.10
        else:
            # Classic architectural window bay (2 bays or 1 wide bay)
            wy0 = fy0 + int(floor_h * 0.22)
            wy1 = fy1 - int(floor_h * 0.18)
            wx0 = int(size * 0.22)
            wx1 = int(size * 0.78)
            # Frame + sill
            for c in range(3):
                albedo[wy0 - 4 : wy1 + 6, wx0 - 4 : wx1 + 4, c] = p["trim"][c]
                albedo[wy0:wy1, wx0:wx1, c] = p["frame"][c]
                albedo[wy0 + 5 : wy1 - 5, wx0 + 5 : wx1 - 5, c] = p["glass"][c]
            # Cross mullions
            mx = (wx0 + wx1) // 2
            my = wy0 + int((wy1 - wy0) * 0.38)
            for c in range(3):
                albedo[wy0:wy1, mx - 2 : mx + 2, c] = p["frame"][c]
                albedo[my - 2 : my + 2, wx0:wx1, c] = p["frame"][c]
            rough[wy0 + 5 : wy1 - 5, wx0 + 5 : wx1 - 5] = 0.15

        # Soviet panel seams
        if style == "soviet":
            for c in range(3):
                albedo[fy0:fy1, 0:3, c] *= 0.80
                albedo[fy0:fy1, size - 3 : size, c] *= 0.80

    # Add subtle ambient occlusion gradient near ground
    ao = np.linspace(1.0, 0.84, size - gf_split, dtype=np.float32)[:, None, None]
    albedo[gf_split:, :, :] *= ao

    albedo_u8 = np.clip(albedo * 255.0, 0, 255).astype(np.uint8)
    rough_u8 = np.clip(rough * 255.0, 0, 255).astype(np.uint8)
    return (albedo_u8, rough_u8)


def _generate_surface_texture(kind: str, size: int = 256) -> Tuple[np.ndarray, np.ndarray]:
    """Generate crisp tileable ground/roof/tree PBR textures."""
    noise = _seeded_noise(size, size, abs(hash(kind)) % 10000, 1.0)
    albedo = np.zeros((size, size, 3), dtype=np.float32)
    rough = np.full((size, size), 0.82, dtype=np.float32)

    if kind == "asphalt":
        base = 0.21 + (noise - 0.5) * 0.08
        albedo[:, :, 0] = base
        albedo[:, :, 1] = base * 1.01
        albedo[:, :, 2] = base * 1.04
        rough[:, :] = 0.84 + (noise - 0.5) * 0.10
    elif kind == "cobblestone":
        base = 0.36 + (noise - 0.5) * 0.10
        # Grid of paving stones
        ys, xs = np.mgrid[0:size, 0:size]
        row = ys // 16
        col = (xs + (row % 2) * 12) // 24
        stone_hash = ((row * 37 + col * 73) % 17) / 17.0
        seam = ((ys % 16) < 2) | (((xs + (row % 2) * 12) % 24) < 2)
        val = np.where(seam, 0.16, 0.32 + stone_hash * 0.14 + (noise - 0.5) * 0.05)
        albedo[:, :, 0] = val * 1.02
        albedo[:, :, 1] = val * 1.00
        albedo[:, :, 2] = val * 0.96
        rough[:, :] = np.where(seam, 0.95, 0.72)
    elif kind == "plaza":
        ys, xs = np.mgrid[0:size, 0:size]
        seam = ((ys % 32) < 2) | ((xs % 32) < 2)
        tile_var = (((ys // 32) * 13 + (xs // 32) * 29) % 11) / 11.0 * 0.06
        val = np.where(seam, 0.38, 0.64 + tile_var + (noise - 0.5) * 0.04)
        albedo[:, :, 0] = val * 1.03
        albedo[:, :, 1] = val * 0.99
        albedo[:, :, 2] = val * 0.94
        rough[:, :] = np.where(seam, 0.92, 0.75)
    elif kind == "grass":
        albedo[:, :, 0] = 0.22 + (noise - 0.5) * 0.08
        albedo[:, :, 1] = 0.40 + (noise - 0.5) * 0.11
        albedo[:, :, 2] = 0.16 + (noise - 0.5) * 0.06
        rough[:, :] = 0.90
    elif kind == "water":
        albedo[:, :, 0] = 0.09
        albedo[:, :, 1] = 0.22
        albedo[:, :, 2] = 0.30
        rough[:, :] = 0.12
    elif kind == "ballast":
        val = 0.34 + (noise - 0.5) * 0.18
        albedo[:, :, 0] = val * 1.05
        albedo[:, :, 1] = val * 0.98
        albedo[:, :, 2] = val * 0.90
        rough[:, :] = 0.94
    elif kind == "steel":
        albedo[:, :, :] = 0.42 + (noise[:, :, None] - 0.5) * 0.06
        rough[:, :] = 0.38
    elif kind == "bark":
        ys, xs = np.mgrid[0:size, 0:size]
        streak = 0.5 + 0.5 * np.sin(xs * 0.35 + noise * 2.5)
        albedo[:, :, 0] = 0.24 + streak * 0.09
        albedo[:, :, 1] = 0.18 + streak * 0.07
        albedo[:, :, 2] = 0.12 + streak * 0.04
        rough[:, :] = 0.92
    elif kind == "foliage":
        albedo[:, :, 0] = 0.16 + (noise - 0.5) * 0.08
        albedo[:, :, 1] = 0.36 + (noise - 0.5) * 0.12
        albedo[:, :, 2] = 0.12 + (noise - 0.5) * 0.05
        rough[:, :] = 0.78
    else:
        # Roof tiles / metal
        roof_colors = {
            "Roof_Tile_Terracotta": (0.64, 0.29, 0.19, 0.74, True),
            "Roof_Copper_Green": (0.24, 0.47, 0.38, 0.46, False),
            "Roof_Metal_Blue": (0.25, 0.40, 0.56, 0.44, False),
            "Roof_Gold": (0.86, 0.68, 0.22, 0.22, False),
            "Roof_Flat_Light": (0.64, 0.64, 0.62, 0.84, False),
            "Roof_Flat_Gray": (0.40, 0.41, 0.42, 0.86, False),
            "Roof_Slate_Dark": (0.23, 0.24, 0.26, 0.76, True),
        }
        rc = roof_colors.get(kind, (0.45, 0.45, 0.46, 0.80, False))
        r0, g0, b0, rf, is_tiled = rc
        ys, xs = np.mgrid[0:size, 0:size]
        pat = 1.0 - 0.14 * ((ys % 16) < 2) if is_tiled else 1.0 - 0.08 * ((xs % 24) < 2)
        albedo[:, :, 0] = r0 * pat + (noise - 0.5) * 0.04
        albedo[:, :, 1] = g0 * pat + (noise - 0.5) * 0.04
        albedo[:, :, 2] = b0 * pat + (noise - 0.5) * 0.04
        rough[:, :] = rf

    albedo_u8 = np.clip(albedo * 255.0, 0, 255).astype(np.uint8)
    rough_u8 = np.clip(rough * 255.0, 0, 255).astype(np.uint8)
    return (albedo_u8, rough_u8)


def _set_bsdf_input(bsdf, names: Tuple[str, ...], value) -> None:
    for n in names:
        if n in bsdf.inputs:
            bsdf.inputs[n].default_value = value
            return


def _make_blender_pbr_material(
    mat_name: str,
    albedo_u8: np.ndarray,
    rough_u8: Optional[np.ndarray] = None,
    metallic: float = 0.0,
):
    if not _HAS_BPY:
        return None

    if mat_name in bpy.data.materials:
        mat = bpy.data.materials[mat_name]
    else:
        mat = bpy.data.materials.new(name=mat_name)

    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (100, 0)
    _set_bsdf_input(bsdf, ("Metallic",), metallic)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Albedo texture
    tex_alb = nt.nodes.new("ShaderNodeTexImage")
    tex_alb.location = (-260, 120)
    img_alb = numpy_to_blender_image(f"RWG_{mat_name}_Albedo", albedo_u8, colorspace="sRGB", pack=True)
    tex_alb.image = img_alb
    nt.links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])

    # Roughness texture
    if rough_u8 is not None:
        h, w = rough_u8.shape[:2]
        r_rgb = np.stack([rough_u8, rough_u8, rough_u8], axis=2)
        tex_r = nt.nodes.new("ShaderNodeTexImage")
        tex_r.location = (-260, -160)
        img_r = numpy_to_blender_image(f"RWG_{mat_name}_Rough", r_rgb, colorspace="Non-Color", pack=True)
        tex_r.image = img_r
        nt.links.new(tex_r.outputs["Color"], bsdf.inputs["Roughness"])

    return mat


def ensure_material_library(ortho_rgb: Optional[np.ndarray] = None) -> Dict[str, object]:
    """Create and return the full shared PBR material library inside Blender."""
    mats: Dict[str, object] = {}

    # 1. Architectural facade trimsheets
    for style in ("historical", "soviet", "modern", "commercial", "industrial", "landmark"):
        key = f"Facade_{style.capitalize()}"
        alb, rgh = _generate_facade_trimsheet(style, size=512)
        mats[key] = _make_blender_pbr_material(key, alb, rgh, metallic=0.15 if style == "modern" else 0.0)

    # 2. Ground & environment materials
    ground_specs = {
        "Ground_Asphalt": ("asphalt", 0.0),
        "Ground_Cobblestone": ("cobblestone", 0.0),
        "Ground_Plaza": ("plaza", 0.0),
        "Ground_Grass": ("grass", 0.0),
        "Ground_Water": ("water", 0.05),
        "Ground_Ballast": ("ballast", 0.0),
        "Ground_Steel": ("steel", 0.85),
        "Tree_Bark": ("bark", 0.0),
        "Tree_Foliage": ("foliage", 0.0),
    }
    for key, (kind, met) in ground_specs.items():
        alb, rgh = _generate_surface_texture(kind, size=256)
        mats[key] = _make_blender_pbr_material(key, alb, rgh, metallic=met)

    # 3. Roof palette materials
    for key in (
        "Roof_Tile_Terracotta",
        "Roof_Copper_Green",
        "Roof_Metal_Blue",
        "Roof_Gold",
        "Roof_Flat_Light",
        "Roof_Flat_Gray",
        "Roof_Slate_Dark",
    ):
        alb, rgh = _generate_surface_texture(key, size=256)
        met = 0.85 if key == "Roof_Gold" else (0.35 if "Metal" in key or "Copper" in key else 0.0)
        mats[key] = _make_blender_pbr_material(key, alb, rgh, metallic=met)

    # 4. Satellite Ortho material (for Terrain_Base & flat Roof_Ortho)
    if ortho_rgb is not None and ortho_rgb.size > 0:
        mats["Ground_Ortho"] = _make_blender_pbr_material("Ground_Ortho", ortho_rgb, None, metallic=0.0)
        mats["Roof_Ortho"] = _make_blender_pbr_material("Roof_Ortho", ortho_rgb, None, metallic=0.0)
    else:
        alb, rgh = _generate_surface_texture("asphalt", size=256)
        mats["Ground_Ortho"] = _make_blender_pbr_material("Ground_Ortho", alb, rgh, metallic=0.0)
        mats["Roof_Ortho"] = mats["Roof_Flat_Gray"]

    return mats
