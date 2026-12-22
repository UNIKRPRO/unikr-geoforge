"""Master Blender scene builder and Godot 4 (.glb + metadata) exporter."""

import json
import os
import time
from typing import Dict, List, Optional, Tuple

from ..core.config import GenerationConfig
from ..core.osm_fetcher import fetch_osm_xml, parse_osm_xml
from ..core.overture_fetcher import enrich_heights_from_overture, fetch_overture_geojson
from ..core.projection import LocalProjection
from ..core.satellite_analysis import detect_trees_from_satellite, extract_building_roof_colors
from ..core.satellite_fetcher import fetch_satellite_ortho
from ..core.terrain_fetcher import fetch_terrain_sampler
from ..geometry.building_builder import BuildingMeshBatch, build_all_buildings
from ..geometry.ground_builder import MeshDataTuple, build_all_ground_layers
from ..geometry.tree_builder import build_tree_instance_transforms, build_tree_templates
from ..materials.procedural_pbr import ensure_material_library

try:
    import bpy
    _HAS_BPY = True
except ImportError:
    bpy = None
    _HAS_BPY = False


GROUND_MAT_MAP = {
    "Terrain_Base": "Ground_Ortho",
    "Parks_Grass": "Ground_Grass",
    "Water": "Ground_Water",
    "Roads_Asphalt": "Ground_Asphalt",
    "Roads_Cobblestone": "Ground_Cobblestone",
    "Parking_Lots": "Ground_Asphalt",
    "Plazas_Paved": "Ground_Plaza",
    "Footways_Paths": "Ground_Plaza",
    "Railways_Ballast": "Ground_Ballast",
    "Railways_Steel": "Ground_Steel",
}

COLLIDABLE_GROUND_LAYERS = {
    "Terrain_Base",
    "Roads_Asphalt",
    "Roads_Cobblestone",
    "Parking_Lots",
    "Plazas_Paved",
    "Footways_Paths",
    "Railways_Ballast",
}


def _get_or_create_collection(name: str, parent=None):
    if name in bpy.data.collections:
        col = bpy.data.collections[name]
    else:
        col = bpy.data.collections.new(name)
        if parent is None:
            bpy.context.scene.collection.children.link(col)
        else:
            parent.children.link(col)
    return col


def clear_collection_hierarchy(root_name: str) -> None:
    """Remove previously generated objects and sub-collections cleanly."""
    if not _HAS_BPY or root_name not in bpy.data.collections:
        return
    root = bpy.data.collections[root_name]

    def _purge(col):
        for child in list(col.children):
            _purge(child)
            bpy.data.collections.remove(child)
        for obj in list(col.objects):
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data and data.users == 0 and isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)

    _purge(root)
    bpy.data.collections.remove(root)


def _create_mesh_object(
    name: str,
    verts: List[Tuple[float, float, float]],
    faces: List[Tuple[int, ...]],
    uvs: List[Tuple[float, float]],
    collection,
    materials: List[object],
    mat_indices: Optional[List[int]] = None,
):
    if not verts or not faces:
        return None
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)

    # Assign UV map
    if uvs and len(mesh.loops) == len(uvs):
        uv_layer = mesh.uv_layers.new(name="UVMap")
        flat_uv = [c for uv in uvs for c in uv]
        uv_layer.data.foreach_set("uv", flat_uv)

    # Assign materials
    for m in materials:
        mesh.materials.append(m)
    if mat_indices and len(mat_indices) == len(mesh.polygons):
        mesh.polygons.foreach_set("material_index", mat_indices)

    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def build_blender_scene(cfg: GenerationConfig) -> Dict:
    """Execute the full city generation pipeline and populate the Blender scene."""
    if not _HAS_BPY:
        raise RuntimeError("build_blender_scene() requires Blender's bpy module.")
    if not cfg.bbox.is_valid():
        raise ValueError("Invalid geographic bounding box.")

    t0 = time.perf_counter()
    cache_dir = cfg.cache_dir or os.path.join(os.path.expanduser("~"), ".unikr_geoforge_cache")
    os.makedirs(cache_dir, exist_ok=True)

    proj = LocalProjection(cfg.bbox)

    # 1. Fetch & parse OSM
    osm_path = fetch_osm_xml(cfg.bbox, cache_dir, local_osm_path=cfg.local_osm_path)
    scene_data = parse_osm_xml(osm_path, proj)
    osm_trees_count = len(scene_data.trees)

    # 1b. Optional Overture Maps building height enrichment
    overture_enriched = 0
    if cfg.use_overture_heights or cfg.overture_geojson_path:
        ov_path = fetch_overture_geojson(
            cfg.bbox,
            cache_dir,
            local_geojson_path=cfg.overture_geojson_path,
            use_cli=cfg.use_overture_heights,
        )
        overture_enriched = enrich_heights_from_overture(scene_data, ov_path, proj)

    # 2. Fetch satellite ortho (optional)
    ortho_rgb = None
    if cfg.use_satellite:
        ortho_rgb = fetch_satellite_ortho(
            cfg.bbox,
            cache_dir,
            source=cfg.satellite_source,
            custom_url=cfg.satellite_custom_url,
            local_path=cfg.satellite_local_path,
            zoom=cfg.satellite_zoom,
        )

    # 3. Satellite analysis (roof colors + tree canopy detection)
    enriched_roofs = 0
    if ortho_rgb is not None and cfg.extract_roof_colors_from_satellite:
        enriched_roofs = extract_building_roof_colors(scene_data, ortho_rgb, proj)

    if cfg.build_trees and cfg.detect_trees_from_satellite and ortho_rgb is not None:
        scene_data.trees = detect_trees_from_satellite(
            scene_data,
            ortho_rgb,
            proj,
            min_spacing_m=cfg.tree_min_spacing,
            max_trees=cfg.tree_max_count,
        )
    sat_trees_count = max(0, len(scene_data.trees) - osm_trees_count)

    # 4. Terrain sampler
    z_sampler = fetch_terrain_sampler(cfg.bbox, proj, cache_dir, enabled=cfg.use_terrain)

    # 5. Prepare collections & shared PBR materials
    clear_collection_hierarchy(cfg.collection_name)
    root_col = _get_or_create_collection(cfg.collection_name)
    col_ground = _get_or_create_collection("Ground", root_col)
    col_buildings = _get_or_create_collection("Buildings", root_col)
    col_landmarks = _get_or_create_collection("Landmarks", root_col)
    col_trees = _get_or_create_collection("Trees", root_col)

    mats = ensure_material_library(ortho_rgb)
    col_sfx = "-col" if cfg.godot_collision_suffix else ""

    # 6. Build Ground & Road layers
    ground_layers = build_all_ground_layers(scene_data, proj, z_sampler, cfg)
    for layer_name, (verts, faces, uvs) in ground_layers.items():
        if not verts or not faces:
            continue
        mat_key = GROUND_MAT_MAP.get(layer_name, "Ground_Asphalt")
        mat = mats.get(mat_key)
        obj_name = f"{layer_name}{col_sfx}" if layer_name in COLLIDABLE_GROUND_LAYERS else layer_name
        _create_mesh_object(obj_name, verts, faces, uvs, col_ground, [mat] if mat else [])

    # 7. Build LOD2+ Buildings & Landmarks
    landmark_meta: List[Dict] = []
    if cfg.build_buildings:
        city_batch, landmark_batch, landmark_meta = build_all_buildings(scene_data, proj, z_sampler, cfg)
        if city_batch.verts:
            city_mats = [mats.get(k, mats["Facade_Historical"]) for k in city_batch.mat_keys]
            _create_mesh_object(
                f"City_Buildings{col_sfx}",
                city_batch.verts,
                city_batch.faces,
                city_batch.uvs,
                col_buildings,
                city_mats,
                city_batch.mat_indices,
            )
        if landmark_batch.verts:
            lm_mats = [mats.get(k, mats["Facade_Landmark"]) for k in landmark_batch.mat_keys]
            _create_mesh_object(
                f"City_Landmarks{col_sfx}",
                landmark_batch.verts,
                landmark_batch.faces,
                landmark_batch.uvs,
                col_landmarks,
                lm_mats,
                landmark_batch.mat_indices,
            )

    # 8. Build Instanced Trees (shared mesh datablocks -> GPU instanced in Blender & Godot!)
    tree_instances: List[Dict] = []
    if cfg.build_trees and scene_data.trees:
        templates = build_tree_templates()
        tpl_meshes = {}
        tree_mats = [mats["Tree_Bark"], mats["Tree_Foliage"]]
        for tpl_name, (v, f, u, m_idx) in templates.items():
            mesh = bpy.data.meshes.new(f"RWG_TreeMesh_{tpl_name}")
            mesh.from_pydata(v, [], f)
            if u and len(mesh.loops) == len(u):
                uv_layer = mesh.uv_layers.new(name="UVMap")
                uv_layer.data.foreach_set("uv", [c for uv in u for c in uv])
            for tm in tree_mats:
                mesh.materials.append(tm)
            mesh.polygons.foreach_set("material_index", m_idx)
            mesh.update()
            tpl_meshes[tpl_name] = mesh

        tree_instances = build_tree_instance_transforms(scene_data.trees, z_sampler)
        for i, inst in enumerate(tree_instances):
            mesh = tpl_meshes[inst["template"]]
            obj = bpy.data.objects.new(f"Tree_{i:04d}", mesh)
            obj.location = (inst["x"], inst["y"], inst["z"])
            obj.rotation_euler = (0.0, 0.0, inst["rot_z"])
            obj.scale = (inst["scale_xy"], inst["scale_xy"], inst["scale_z"])
            col_trees.objects.link(obj)

    elapsed = time.perf_counter() - t0
    stats = {
        "bbox": {
            "south": cfg.bbox.south,
            "west": cfg.bbox.west,
            "north": cfg.bbox.north,
            "east": cfg.bbox.east,
        },
        "origin_latlon": [proj.origin_lat, proj.origin_lon],
        "size_m": [round(proj.width_m, 2), round(proj.height_m, 2)],
        "buildings_count": len(scene_data.buildings) + len(scene_data.building_parts),
        "overture_heights_enriched": overture_enriched,
        "roofs_colored_from_satellite": enriched_roofs,
        "roads_count": len(scene_data.roads),
        "railways_count": len(scene_data.railways),
        "trees_osm": osm_trees_count,
        "trees_satellite": sat_trees_count,
        "trees_total": len(tree_instances),
        "landmarks": landmark_meta,
        "trees_instances": tree_instances,
        "elapsed_s": round(elapsed, 2),
    }

    # Save metadata on scene for one-click Godot export
    bpy.context.scene["unikr_geoforge_metadata_json"] = json.dumps(stats, ensure_ascii=False)
    return stats


def export_godot_glb(filepath: str, collection_name: str = "UNIKR_GeoForge_Map") -> Tuple[str, str]:
    """Export the generated collection to a Godot 4 ready .glb + companion metadata .json."""
    if not _HAS_BPY:
        raise RuntimeError("export_godot_glb() requires Blender's bpy module.")

    if not filepath.lower().endswith(".glb"):
        filepath = filepath + ".glb"
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)

    # Select only objects in collection_name hierarchy
    bpy.ops.object.select_all(action="DESELECT")
    if collection_name in bpy.data.collections:
        def _select_col(col):
            for obj in col.objects:
                obj.select_set(True)
            for child in col.children:
                _select_col(child)
        _select_col(bpy.data.collections[collection_name])

    # Build version-safe glTF export kwargs dynamically
    valid_props = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
    desired = {
        "filepath": filepath,
        "export_format": "GLB",
        "use_selection": True,
        "export_yup": True,
        "export_apply": True,
        "export_texcoords": True,
        "export_normals": True,
        "export_materials": "EXPORT",
        "export_image_format": "AUTO",
        "export_cameras": False,
        "export_lights": False,
    }
    kwargs = {k: v for k, v in desired.items() if k in valid_props}
    bpy.ops.export_scene.gltf(**kwargs)

    # Write companion metadata JSON (GPS origin, landmarks, MultiMesh tree coordinates)
    meta_path = os.path.splitext(filepath)[0] + "_metadata.json"
    raw_meta = bpy.context.scene.get("unikr_geoforge_metadata_json", "{}")
    with open(meta_path, "w", encoding="utf-8") as f:
        f.write(raw_meta)

    return (filepath, meta_path)
