"""Structured OSM data model for 3D city generation."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

Point2D = Tuple[float, float]


@dataclass
class BuildingData:
    osm_id: str
    outer: List[Point2D]
    holes: List[List[Point2D]] = field(default_factory=list)
    tags: Dict[str, str] = field(default_factory=dict)
    is_part: bool = False
    is_landmark: bool = False
    # Derived properties (filled during analysis)
    height: float = 0.0
    min_height: float = 0.0
    levels: int = 0
    roof_shape: str = "flat"
    roof_height: float = 0.0
    roof_color: Optional[Tuple[float, float, float]] = None
    wall_color: Optional[Tuple[float, float, float]] = None
    style: str = "historical"  # historical | soviet | modern | commercial | industrial | landmark


@dataclass
class RoadData:
    osm_id: str
    points: List[Point2D]
    highway: str
    width: float
    lanes: int = 2
    surface: str = "asphalt"
    is_bridge: bool = False
    is_tunnel: bool = False
    layer: int = 0
    oneway: bool = False
    tags: Dict[str, str] = field(default_factory=dict)


@dataclass
class RailwayData:
    osm_id: str
    points: List[Point2D]
    railway_type: str  # rail | tram | light_rail | platform
    width: float = 3.2
    tags: Dict[str, str] = field(default_factory=dict)


@dataclass
class AreaData:
    osm_id: str
    outer: List[Point2D]
    holes: List[List[Point2D]] = field(default_factory=list)
    category: str = "grass"  # plaza | parking | grass | forest | water | railway_platform | courtyard
    surface: str = ""
    tags: Dict[str, str] = field(default_factory=dict)


@dataclass
class TreeData:
    x: float
    y: float
    crown_radius: float = 3.2
    height: float = 8.5
    species: str = "deciduous"  # deciduous | conifer | park | bush
    source: str = "osm"  # osm | satellite


@dataclass
class OSMSceneData:
    buildings: List[BuildingData] = field(default_factory=list)
    building_parts: List[BuildingData] = field(default_factory=list)
    roads: List[RoadData] = field(default_factory=list)
    footways: List[RoadData] = field(default_factory=list)
    railways: List[RailwayData] = field(default_factory=list)
    areas: List[AreaData] = field(default_factory=list)
    water_areas: List[AreaData] = field(default_factory=list)
    waterways: List[RoadData] = field(default_factory=list)
    trees: List[TreeData] = field(default_factory=list)
