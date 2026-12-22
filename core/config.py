"""Configuration dataclasses, presets, and constants for RealWorld2Godot."""

from dataclasses import dataclass, field
from typing import Dict, Tuple


@dataclass
class GeoBBox:
    """Geographic bounding box in WGS84 degrees."""
    south: float
    west: float
    north: float
    east: float

    @property
    def center_lat(self) -> float:
        return 0.5 * (self.south + self.north)

    @property
    def center_lon(self) -> float:
        return 0.5 * (self.west + self.east)

    def is_valid(self) -> bool:
        return (
            -85.0 <= self.south < self.north <= 85.0
            and -180.0 <= self.west < self.east <= 180.0
        )

    def clamped_size_ok(self, max_deg: float = 0.08) -> bool:
        return (self.north - self.south) <= max_deg and (self.east - self.west) <= max_deg


@dataclass
class GenerationConfig:
    """All settings controlling a single city generation run."""
    bbox: GeoBBox
    cache_dir: str = ""
    local_osm_path: str = ""

    # Satellite imagery
    use_satellite: bool = True
    satellite_source: str = "ESRI"  # ESRI | CUSTOM_URL | LOCAL_FILE
    satellite_custom_url: str = ""
    satellite_local_path: str = ""
    satellite_zoom: int = 18

    # Terrain
    use_terrain: bool = False
    terrain_resolution: int = 48

    # Layers
    build_roads: bool = True
    build_sidewalks: bool = True
    build_plazas: bool = True
    build_railways: bool = True
    build_water: bool = True
    build_buildings: bool = True
    build_trees: bool = True

    # Accuracy & visual options
    detect_trees_from_satellite: bool = True
    extract_roof_colors_from_satellite: bool = True
    bake_flat_roof_ortho: bool = True
    curb_height: float = 0.14
    default_floor_height: float = 3.1
    ground_floor_height: float = 3.7
    default_building_levels: int = 4
    tree_min_spacing: float = 5.5
    tree_max_count: int = 2500

    # Godot 4 conventions
    godot_collision_suffix: bool = True
    export_trees_as_instances: bool = True
    collection_name: str = "UNIKR_GeoForge_Map"


# Built-in presets (including Kaliningrad Ploshchad Pobedy from the user's screenshots)
LOCATION_PRESETS: Dict[str, Tuple[str, GeoBBox]] = {
    "KALININGRAD_POBEDY": (
        "Калининград — Площадь Победы и Собор",
        GeoBBox(south=54.7178, west=20.4945, north=54.7232, east=20.5062),
    ),
    "KALININGRAD_ISLAND": (
        "Калининград — Остров Канта",
        GeoBBox(south=54.7042, west=20.5065, north=54.7092, east=20.5180),
    ),
    "MOSCOW_PATRIARSHIE": (
        "Москва — Патриаршие пруды",
        GeoBBox(south=55.7615, west=37.5880, north=55.7660, east=37.5975),
    ),
    "SPB_PETROGRAD": (
        "Санкт-Петербург — Петроградская",
        GeoBBox(south=59.9540, west=30.3080, north=59.9585, east=30.3190),
    ),
}


# Road widths in meters by OSM highway tag (fallback when width/lanes absent)
ROAD_DEFAULT_WIDTHS: Dict[str, float] = {
    "motorway": 14.0,
    "trunk": 13.0,
    "primary": 11.5,
    "secondary": 9.5,
    "tertiary": 8.0,
    "unclassified": 6.5,
    "residential": 6.0,
    "living_street": 4.8,
    "service": 4.2,
    "motorway_link": 6.5,
    "trunk_link": 6.5,
    "primary_link": 6.0,
    "secondary_link": 5.5,
    "tertiary_link": 5.0,
    "pedestrian": 5.0,
    "footway": 2.2,
    "path": 1.6,
    "cycleway": 2.0,
    "steps": 2.4,
    "track": 3.2,
}

VEHICULAR_HIGHWAYS = {
    "motorway", "trunk", "primary", "secondary", "tertiary",
    "unclassified", "residential", "living_street", "service",
    "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link",
}

PEDESTRIAN_HIGHWAYS = {
    "pedestrian", "footway", "path", "cycleway", "steps",
}

# Overpass API mirrors with failover order
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

# Satellite XYZ tile templates
SATELLITE_SOURCES: Dict[str, str] = {
    "ESRI": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    "BING_VIRTUALEARTH": "https://ecn.t3.tiles.virtualearth.net/tiles/a{quadkey}.jpeg?g=1",
}
