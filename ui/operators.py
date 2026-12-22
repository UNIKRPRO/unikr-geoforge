"""Blender Operators and smart URL/clipboard coordinate parser for UNIKR GeoForge."""

import math
import re
from typing import Optional

from ..core.config import GeoBBox

try:
    import bpy
    from ..godot.exporter import build_blender_scene, clear_collection_hierarchy, export_godot_glb
    _HAS_BPY = True
except ImportError:
    bpy = None
    _HAS_BPY = False


def parse_coords_or_url(text: str, radius_m: float = 350.0) -> Optional[GeoBBox]:
    """Parse bbox or center point from Yandex Maps, OpenStreetMap, Google Maps URLs, or raw coords.

    Supported formats:
      - Yandex Maps: https://yandex.ru/maps/.../?ll=20.500800%2C54.720900&z=16
      - OpenStreetMap: https://www.openstreetmap.org/#map=16/54.7209/20.5008
      - Google Maps: https://www.google.com/maps/@54.7209,20.5008,16z
      - 4 numbers (south, west, north, east): 54.7178, 20.4945, 54.7232, 20.5062
      - 2 numbers (lat, lon): 54.7209, 20.5008
    """
    if not text or not text.strip():
        return None
    s = text.strip().replace("%2C", ",").replace("%2c", ",")

    # 1. Yandex Maps ?ll=lon,lat
    m = re.search(r"[?&]ll=([+-]?\d+\.\d+),([+-]?\d+\.\d+)", s)
    if m:
        lon, lat = float(m.group(1)), float(m.group(2))
        return _bbox_from_center(lat, lon, radius_m)

    # 2. OpenStreetMap #map=zoom/lat/lon
    m = re.search(r"#map=\d+(?:\.\d+)?/([+-]?\d+\.\d+)/([+-]?\d+\.\d+)", s)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        return _bbox_from_center(lat, lon, radius_m)

    # 3. Google Maps @lat,lon
    m = re.search(r"@([+-]?\d+\.\d+),([+-]?\d+\.\d+)", s)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        return _bbox_from_center(lat, lon, radius_m)

    # 4. Raw 4-number bbox or 2-number center
    nums = [float(x) for x in re.findall(r"[+-]?\d+\.\d+", s)]
    if len(nums) >= 4:
        a, b, c, d = nums[0], nums[1], nums[2], nums[3]
        south, north = min(a, c), max(a, c)
        west, east = min(b, d), max(b, d)
        bb = GeoBBox(south=south, west=west, north=north, east=east)
        return bb if bb.is_valid() else None
    if len(nums) == 2:
        lat, lon = nums[0], nums[1]
        if -85.0 <= lat <= 85.0 and -180.0 <= lon <= 180.0:
            return _bbox_from_center(lat, lon, radius_m)

    return None


def _bbox_from_center(lat: float, lon: float, radius_m: float) -> Optional[GeoBBox]:
    if not (-85.0 <= lat <= 85.0 and -180.0 <= lon <= 180.0):
        return None
    d_lat = radius_m / 111320.0
    d_lon = radius_m / max(1000.0, 111320.0 * math.cos(math.radians(lat)))
    bb = GeoBBox(south=lat - d_lat, west=lon - d_lon, north=lat + d_lat, east=lon + d_lon)
    return bb if bb.is_valid() else None


if _HAS_BPY:

    class RWG_OT_PasteCoords(bpy.types.Operator):
        bl_idname = "unikr_gf.paste_coords"
        bl_label = "Paste URL / Coordinates"
        bl_description = "Parse a Yandex Maps, OpenStreetMap, Google Maps URL or raw coordinates from clipboard"

        def execute(self, context):
            props = context.scene.unikr_geoforge
            clip = context.window_manager.clipboard
            bb = parse_coords_or_url(clip, radius_m=props.paste_radius_m)
            if bb is None:
                self.report({"WARNING"}, "Could not parse coordinates or map URL from clipboard")
                return {"CANCELLED"}
            props.bbox_south = bb.south
            props.bbox_west = bb.west
            props.bbox_north = bb.north
            props.bbox_east = bb.east
            props.last_status = f"Coordinates set ({bb.center_lat:.4f}, {bb.center_lon:.4f})"
            self.report({"INFO"}, props.last_status)
            return {"FINISHED"}

    class RWG_OT_GenerateCity(bpy.types.Operator):
        bl_idname = "unikr_gf.generate_city"
        bl_label = "Generate 3D Map"
        bl_description = "Download OSM + satellite imagery and build a game-ready 3D map for Godot 4"

        def execute(self, context):
            props = context.scene.unikr_geoforge
            cfg = props.to_generation_config()
            if not cfg.bbox.is_valid():
                self.report({"ERROR"}, "Invalid bounding box (set South < North and West < East, or paste a map URL)")
                return {"CANCELLED"}
            if not cfg.bbox.clamped_size_ok(max_deg=0.06):
                self.report({"ERROR"}, "Selected area is too large (> ~6 km). Reduce bounds for high detail.")
                return {"CANCELLED"}

            try:
                stats = build_blender_scene(cfg)
            except Exception as exc:
                props.last_status = f"Error: {exc}"
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}

            props.last_status = (
                f"Done in {stats['elapsed_s']}s: "
                f"{stats['buildings_count']} buildings, {stats['roads_count']} roads, "
                f"{stats['trees_total']} trees (+{stats['trees_satellite']} sat)"
            )
            self.report({"INFO"}, props.last_status)
            return {"FINISHED"}

    class RWG_OT_ClearCity(bpy.types.Operator):
        bl_idname = "unikr_gf.clear_city"
        bl_label = "Clear Scene"
        bl_description = "Remove the generated UNIKR_GeoForge_Map collection"

        def execute(self, context):
            clear_collection_hierarchy("UNIKR_GeoForge_Map")
            context.scene.unikr_geoforge.last_status = "Scene cleared"
            return {"FINISHED"}

    class RWG_OT_ExportGodot(bpy.types.Operator):
        bl_idname = "unikr_gf.export_godot"
        bl_label = "Export to Godot 4 (.glb)"
        bl_description = "Export generated 3D map with textures and -col collisions to .glb + metadata.json"

        def execute(self, context):
            props = context.scene.unikr_geoforge
            raw_path = props.export_glb_path.strip()
            if not raw_path:
                self.report({"ERROR"}, "Please specify an output .glb file path")
                return {"CANCELLED"}
            abs_path = bpy.path.abspath(raw_path)
            try:
                glb_path, meta_path = export_godot_glb(abs_path, collection_name="UNIKR_GeoForge_Map")
            except Exception as exc:
                self.report({"ERROR"}, f"Export failed: {exc}")
                return {"CANCELLED"}
            props.last_status = f"Exported: {glb_path}"
            self.report({"INFO"}, f"Saved: {glb_path} (+ {meta_path})")
            return {"FINISHED"}
