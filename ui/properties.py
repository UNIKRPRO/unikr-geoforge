"""Blender Scene PropertyGroup for UNIKR GeoForge settings."""

import os
import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from ..core.config import GeoBBox, GenerationConfig


class RWGSceneProperties(bpy.types.PropertyGroup):
    # Bounding box coordinates (WGS84 decimal degrees)
    bbox_south: FloatProperty(name="South", default=0.0, min=-85.0, max=85.0, precision=6)
    bbox_west: FloatProperty(name="West", default=0.0, min=-180.0, max=180.0, precision=6)
    bbox_north: FloatProperty(name="North", default=0.0, min=-85.0, max=85.0, precision=6)
    bbox_east: FloatProperty(name="East", default=0.0, min=-180.0, max=180.0, precision=6)
    paste_radius_m: FloatProperty(
        name="Paste Radius (m)",
        description="Half-size of the square area created when pasting a map URL or center point",
        default=350.0,
        min=50.0,
        max=2500.0,
    )

    # Data sources
    local_osm_path: StringProperty(
        name="Local .osm (optional)",
        subtype="FILE_PATH",
        default="",
    )
    use_satellite: BoolProperty(
        name="Satellite Imagery (roofs & trees)",
        description="Download ortho imagery for roof colors, flat roof textures, and tree canopy detection",
        default=True,
    )
    satellite_source: EnumProperty(
        name="Satellite Source",
        items=[
            ("ESRI", "Esri World Imagery (Free)", "Open satellite tiles from Esri"),
            ("BING_VIRTUALEARTH", "Bing Aerial", "Bing Aerial satellite tiles"),
            ("CUSTOM_URL", "Custom XYZ URL", "Tile URL template containing {z}/{x}/{y}"),
            ("LOCAL_FILE", "Local Image File", "PNG/JPG ortho image covering the selected bounding box"),
        ],
        default="ESRI",
    )
    satellite_custom_url: StringProperty(
        name="XYZ URL",
        default="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    )
    satellite_local_path: StringProperty(
        name="Image File",
        subtype="FILE_PATH",
        default="",
    )
    satellite_zoom: IntProperty(name="Satellite Zoom", default=18, min=14, max=19)

    use_terrain: BoolProperty(
        name="Terrain Elevation (DEM)",
        description="Download elevation tiles (leave off for flat urban ground)",
        default=False,
    )
    use_overture_heights: BoolProperty(
        name="Overture Maps Heights (optional)",
        description="Enrich missing/invalid OSM building heights via local Overture GeoJSON or overturemaps CLI",
        default=False,
    )
    overture_geojson_path: StringProperty(
        name="Overture .geojson",
        subtype="FILE_PATH",
        default="",
    )

    # Layers
    build_roads: BoolProperty(name="Roads & Intersections", default=True)
    build_sidewalks: BoolProperty(name="Sidewalks & Paths", default=True)
    build_plazas: BoolProperty(name="Plazas & Curbs", default=True)
    build_railways: BoolProperty(name="Trams & Railways", default=True)
    build_water: BoolProperty(name="Water & Streams", default=True)
    build_buildings: BoolProperty(name="Buildings (LOD2+ & Roofs)", default=True)
    build_trees: BoolProperty(name="Trees (Instanced)", default=True)

    # Smart options
    detect_trees_from_satellite: BoolProperty(
        name="Detect Trees from Satellite",
        description="Augment OSM trees with real tree canopies detected from satellite imagery",
        default=True,
    )
    extract_roof_colors_from_satellite: BoolProperty(
        name="Roof Colors from Satellite",
        description="Automatically sample each building's roof color from satellite imagery",
        default=True,
    )
    bake_flat_roof_ortho: BoolProperty(
        name="Ortho Texture on Flat Roofs",
        description="Project real satellite ortho imagery onto flat commercial/mall roofs",
        default=True,
    )
    curb_height: FloatProperty(name="Curb Height (m)", default=0.14, min=0.04, max=0.35)
    tree_min_spacing: FloatProperty(name="Tree Spacing (m)", default=7.0, min=2.5, max=18.0)
    godot_collision_suffix: BoolProperty(
        name="Godot Collisions (-col)",
        description="Append -col suffix to ground, roads, plazas, and buildings for auto-collisions in Godot 4",
        default=True,
    )

    # Export
    export_glb_path: StringProperty(
        name="Export .glb Path",
        subtype="FILE_PATH",
        default=os.path.join(os.path.expanduser("~"), "unikr_geoforge_map.glb"),
    )
    last_status: StringProperty(name="Status", default="Ready")

    def to_generation_config(self) -> GenerationConfig:
        return GenerationConfig(
            bbox=GeoBBox(
                south=self.bbox_south,
                west=self.bbox_west,
                north=self.bbox_north,
                east=self.bbox_east,
            ),
            cache_dir=os.path.join(os.path.expanduser("~"), ".unikr_geoforge_cache"),
            local_osm_path=bpy.path.abspath(self.local_osm_path) if self.local_osm_path else "",
            use_satellite=self.use_satellite,
            satellite_source=self.satellite_source,
            satellite_custom_url=self.satellite_custom_url,
            satellite_local_path=bpy.path.abspath(self.satellite_local_path) if self.satellite_local_path else "",
            satellite_zoom=self.satellite_zoom,
            use_terrain=self.use_terrain,
            use_overture_heights=self.use_overture_heights,
            overture_geojson_path=bpy.path.abspath(self.overture_geojson_path) if self.overture_geojson_path else "",
            build_roads=self.build_roads,
            build_sidewalks=self.build_sidewalks,
            build_plazas=self.build_plazas,
            build_railways=self.build_railways,
            build_water=self.build_water,
            build_buildings=self.build_buildings,
            build_trees=self.build_trees,
            detect_trees_from_satellite=self.detect_trees_from_satellite,
            extract_roof_colors_from_satellite=self.extract_roof_colors_from_satellite,
            bake_flat_roof_ortho=self.bake_flat_roof_ortho,
            curb_height=self.curb_height,
            tree_min_spacing=self.tree_min_spacing,
            godot_collision_suffix=self.godot_collision_suffix,
        )
