"""OpenStreetMap Overpass API fetcher, cache manager, and XML parser."""

import hashlib
import math
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional, Tuple

from .config import (
    GeoBBox,
    OVERPASS_ENDPOINTS,
    PEDESTRIAN_HIGHWAYS,
    ROAD_DEFAULT_WIDTHS,
    VEHICULAR_HIGHWAYS,
)
from .osm_model import (
    AreaData,
    BuildingData,
    OSMSceneData,
    Point2D,
    RailwayData,
    RoadData,
    TreeData,
)
from .projection import LocalProjection


USER_AGENT = "UNIKR-GeoForge-BlenderAddon/1.0 (unikr_1c@mail.ru)"

LANDMARK_AMENITIES = {
    "place_of_worship", "theatre", "arts_centre", "townhall", "courthouse",
}
LANDMARK_BUILDINGS = {
    "cathedral", "church", "chapel", "train_station", "stadium", "museum", "palace",
}


def _make_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    return ctx


def _parse_float_metric(val: Optional[str]) -> Optional[float]:
    """Parse OSM metric value like '18', '18.5 m', '60 ft' into meters."""
    if not val:
        return None
    s = val.strip().lower().replace(",", ".")
    m = re.match(r"^([+-]?\d+(?:\.\d+)?)\s*([a-z'\"]*)", s)
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2)
    if unit in ("", "m", "meter", "meters"):
        return num
    if unit in ("ft", "feet", "'"):
        return num * 0.3048
    if unit == "cm":
        return num * 0.01
    return num


def _parse_int(val: Optional[str]) -> Optional[int]:
    if not val:
        return None
    m = re.search(r"-?\d+", val.strip())
    return int(m.group(0)) if m else None


def _parse_osm_color(val: Optional[str]) -> Optional[Tuple[float, float, float]]:
    """Parse CSS hex or named OSM color into linear-friendly (r, g, b) in [0, 1]."""
    if not val:
        return None
    s = val.strip().lower()
    named = {
        "white": (0.92, 0.92, 0.90),
        "black": (0.12, 0.12, 0.13),
        "grey": (0.55, 0.55, 0.56),
        "gray": (0.55, 0.55, 0.56),
        "lightgrey": (0.76, 0.76, 0.76),
        "lightgray": (0.76, 0.76, 0.76),
        "darkgrey": (0.34, 0.34, 0.36),
        "darkgray": (0.34, 0.34, 0.36),
        "red": (0.68, 0.24, 0.20),
        "darkred": (0.48, 0.16, 0.14),
        "brown": (0.46, 0.30, 0.20),
        "maroon": (0.45, 0.18, 0.18),
        "orange": (0.76, 0.42, 0.22),
        "yellow": (0.85, 0.76, 0.45),
        "beige": (0.84, 0.79, 0.68),
        "cream": (0.90, 0.86, 0.76),
        "green": (0.24, 0.46, 0.34),
        "darkgreen": (0.16, 0.34, 0.24),
        "blue": (0.26, 0.42, 0.62),
        "lightblue": (0.52, 0.68, 0.80),
        "gold": (0.88, 0.72, 0.26),
        "copper": (0.32, 0.56, 0.48),
        "terracotta": (0.72, 0.36, 0.24),
        "brick": (0.62, 0.30, 0.22),
        "sand": (0.82, 0.76, 0.62),
    }
    if s in named:
        return named[s]
    if s.startswith("#"):
        hx = s[1:]
        if len(hx) == 3:
            hx = "".join(c * 2 for c in hx)
        if len(hx) == 6:
            try:
                r = int(hx[0:2], 16) / 255.0
                g = int(hx[2:4], 16) / 255.0
                b = int(hx[4:6], 16) / 255.0
                return (r, g, b)
            except ValueError:
                return None
    return None


def build_overpass_query(bbox: GeoBBox) -> str:
    """Build a compact Overpass QL query fetching map geometry inside bbox.

    Restricts relations to multipolygon/building so regional bus/route relations
    don't pull thousands of out-of-bbox roads.
    """
    b = f"{bbox.south:.6f},{bbox.west:.6f},{bbox.north:.6f},{bbox.east:.6f}"
    return (
        f"[out:xml][timeout:60];\n"
        f"(\n"
        f"  way({b});\n"
        f"  relation[\"type\"=\"multipolygon\"]({b});\n"
        f"  relation[\"type\"=\"building\"]({b});\n"
        f"  node[\"natural\"=\"tree\"]({b});\n"
        f");\n"
        f"(._;>;);\n"
        f"out body;\n"
    )


def fetch_osm_xml(
    bbox: GeoBBox,
    cache_dir: str,
    local_osm_path: str = "",
    timeout: int = 30,
) -> str:
    """Return path to an OSM XML file (from local path, disk cache, OSM API 0.6, or Overpass)."""
    if local_osm_path and os.path.isfile(local_osm_path):
        return local_osm_path

    os.makedirs(cache_dir, exist_ok=True)
    key = f"{bbox.south:.5f}_{bbox.west:.5f}_{bbox.north:.5f}_{bbox.east:.5f}"
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    cache_path = os.path.join(cache_dir, f"osm_{h}.osm")
    if os.path.isfile(cache_path) and os.path.getsize(cache_path) > 256:
        return cache_path

    ctx = _make_ssl_context()
    last_err = None

    # 1. Primary: Official OpenStreetMap API v0.6 (very fast ~1-2s, no Overpass 504 timeouts)
    osm_api_url = (
        f"https://api.openstreetmap.org/api/0.6/map"
        f"?bbox={bbox.west:.6f},{bbox.south:.6f},{bbox.east:.6f},{bbox.north:.6f}"
    )
    try:
        req = urllib.request.Request(
            osm_api_url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/xml"},
        )
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = resp.read()
        if b"<osm" in data[:512]:
            with open(cache_path, "wb") as f:
                f.write(data)
            return cache_path
    except Exception as exc:
        last_err = exc

    # 2. Fallback: Overpass API mirrors
    query = build_overpass_query(bbox)
    payload = urllib.parse.urlencode({"data": query}).encode("utf-8")

    for endpoint in OVERPASS_ENDPOINTS:
        try:
            req = urllib.request.Request(
                endpoint,
                data=payload,
                headers={"User-Agent": USER_AGENT},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                data = resp.read()
            if b"<osm" not in data[:512]:
                raise RuntimeError(f"Non-OSM response from {endpoint}")
            with open(cache_path, "wb") as f:
                f.write(data)
            return cache_path
        except Exception as exc:
            last_err = exc
            time.sleep(0.5)

    raise RuntimeError(f"Failed to download OSM data (API 0.6 & Overpass): {last_err}")


def _stitch_rings(ways_coords: List[List[Point2D]]) -> List[List[Point2D]]:
    """Stitch open/closed OSM way segments into closed polygon rings."""
    rings: List[List[Point2D]] = []
    open_chains: List[List[Point2D]] = []

    for pts in ways_coords:
        if len(pts) < 2:
            continue
        if _pts_close(pts[0], pts[-1]) and len(pts) >= 4:
            rings.append(pts[:-1])
        else:
            open_chains.append(list(pts))

    while open_chains:
        chain = open_chains.pop(0)
        changed = True
        while changed:
            changed = False
            if _pts_close(chain[0], chain[-1]):
                break
            for idx, other in enumerate(open_chains):
                if _pts_close(chain[-1], other[0]):
                    chain.extend(other[1:])
                    open_chains.pop(idx)
                    changed = True
                    break
                elif _pts_close(chain[-1], other[-1]):
                    chain.extend(reversed(other[:-1]))
                    open_chains.pop(idx)
                    changed = True
                    break
                elif _pts_close(chain[0], other[-1]):
                    chain = other[:-1] + chain
                    open_chains.pop(idx)
                    changed = True
                    break
                elif _pts_close(chain[0], other[0]):
                    chain = list(reversed(other[1:])) + chain
                    open_chains.pop(idx)
                    changed = True
                    break
        if len(chain) >= 3:
            if _pts_close(chain[0], chain[-1]):
                chain = chain[:-1]
            if len(chain) >= 3:
                rings.append(chain)

    return rings


def _pts_close(a: Point2D, b: Point2D, eps: float = 1e-3) -> bool:
    return abs(a[0] - b[0]) <= eps and abs(a[1] - b[1]) <= eps


def _compute_road_width(tags: Dict[str, str], highway: str) -> Tuple[float, int]:
    """Infer road width (meters) and lane count from OSM tags."""
    lanes = _parse_int(tags.get("lanes"))
    explicit_width = _parse_float_metric(tags.get("width"))
    if explicit_width and 1.0 <= explicit_width <= 45.0:
        return (explicit_width, lanes or max(1, int(round(explicit_width / 3.2))))

    if lanes and lanes > 0:
        lane_w = 3.35 if highway in ("motorway", "trunk", "primary", "secondary") else 3.0
        return (lanes * lane_w, lanes)

    default_w = ROAD_DEFAULT_WIDTHS.get(highway, 6.0)
    if tags.get("oneway") in ("yes", "1", "true") and highway in VEHICULAR_HIGHWAYS:
        default_w = max(3.6, default_w * 0.65)
    return (default_w, max(1, int(round(default_w / 3.2))))


def _is_landmark(tags: Dict[str, str]) -> bool:
    btype = tags.get("building", "")
    amenity = tags.get("amenity", "")
    historic = tags.get("historic", "")
    tourism = tags.get("tourism", "")
    if btype in LANDMARK_BUILDINGS or amenity in LANDMARK_AMENITIES:
        return True
    if historic in ("monument", "memorial", "cathedral", "church", "castle"):
        return True
    if tourism in ("museum", "attraction") and btype:
        return True
    return False


def _classify_area(tags: Dict[str, str]) -> Optional[Tuple[str, str]]:
    """Return (category, surface) if tags describe a ground area polygon."""
    if tags.get("natural") in ("water", "bay") or tags.get("waterway") in ("riverbank", "dock"):
        return ("water", "water")
    if tags.get("landuse") in ("reservoir", "basin"):
        return ("water", "water")

    amenity = tags.get("amenity", "")
    if amenity == "parking":
        return ("parking", tags.get("surface", "asphalt"))

    highway = tags.get("highway", "")
    if highway in ("pedestrian", "footway", "service") and tags.get("area") == "yes":
        return ("plaza", tags.get("surface", "paving_stones"))
    if tags.get("place") == "square" or tags.get("leisure") == "common":
        return ("plaza", tags.get("surface", "paving_stones"))

    if tags.get("railway") == "platform" or tags.get("public_transport") == "platform":
        return ("railway_platform", tags.get("surface", "paving_stones"))

    landuse = tags.get("landuse", "")
    leisure = tags.get("leisure", "")
    natural = tags.get("natural", "")

    if natural in ("wood", "scrub") or landuse == "forest":
        return ("forest", "grass")
    if (
        leisure in ("park", "garden", "pitch", "playground", "recreation_ground")
        or landuse in ("grass", "meadow", "recreation_ground", "village_green", "cemetery")
        or natural in ("grassland", "heath")
    ):
        return ("grass", tags.get("surface", "grass"))

    return None


def parse_osm_xml(osm_path: str, proj: LocalProjection) -> OSMSceneData:
    """Parse an OSM XML file into projected metric OSMSceneData."""
    tree = ET.parse(osm_path)
    root = tree.getroot()

    nodes_xy: Dict[str, Point2D] = {}
    way_refs: Dict[str, List[str]] = {}
    way_tags: Dict[str, Dict[str, str]] = {}
    scene = OSMSceneData()

    # Pass 1: Nodes (and standalone trees)
    for elem in root.findall("node"):
        nid = elem.attrib["id"]
        lat = float(elem.attrib["lat"])
        lon = float(elem.attrib["lon"])
        x, y = proj.latlon_to_xy(lat, lon)
        nodes_xy[nid] = (x, y)

        tags = {t.attrib["k"]: t.attrib["v"] for t in elem.findall("tag")}
        if tags.get("natural") == "tree":
            if proj.min_x <= x <= proj.max_x and proj.min_y <= y <= proj.max_y:
                crown = _parse_float_metric(tags.get("diameter_crown"))
                height = _parse_float_metric(tags.get("height"))
                leaf = tags.get("leaf_type", "broadleaved")
                species = "conifer" if leaf == "needleleaved" else "deciduous"
                scene.trees.append(
                    TreeData(
                        x=x,
                        y=y,
                        crown_radius=(crown * 0.5) if crown else 3.2,
                        height=height if height else 8.5,
                        species=species,
                        source="osm",
                    )
                )

    # Pass 2: Ways
    for elem in root.findall("way"):
        wid = elem.attrib["id"]
        nds = [nd.attrib["ref"] for nd in elem.findall("nd")]
        tags = {t.attrib["k"]: t.attrib["v"] for t in elem.findall("tag")}
        way_refs[wid] = nds
        way_tags[wid] = tags

    # Track ways consumed by multipolygon relations so we don't duplicate them
    consumed_way_ids = set()

    # Pass 3: Relations (multipolygons for buildings, building:parts, parks, water, plazas)
    for rel in root.findall("relation"):
        rid = rel.attrib["id"]
        tags = {t.attrib["k"]: t.attrib["v"] for t in rel.findall("tag")}
        rtype = tags.get("type", "")
        if rtype not in ("multipolygon", "building"):
            continue

        outer_segs: List[List[Point2D]] = []
        inner_segs: List[List[Point2D]] = []

        for mem in rel.findall("member"):
            if mem.attrib.get("type") != "way":
                continue
            ref = mem.attrib.get("ref", "")
            role = mem.attrib.get("role", "outer")
            nds = way_refs.get(ref)
            if not nds:
                continue
            pts = [nodes_xy[n] for n in nds if n in nodes_xy]
            if len(pts) < 2:
                continue
            if role == "inner":
                inner_segs.append(pts)
            elif role in ("outer", "outline", ""):
                outer_segs.append(pts)
                if not way_tags.get(ref):
                    consumed_way_ids.add(ref)

        outer_rings = _stitch_rings(outer_segs)
        inner_rings = _stitch_rings(inner_segs)
        if not outer_rings:
            continue

        is_bldg = "building" in tags and tags["building"] != "no"
        is_part = "building:part" in tags and tags["building:part"] != "no"

        if is_bldg or is_part:
            for ring in outer_rings:
                b = _make_building(f"r{rid}", ring, inner_rings, tags, is_part=is_part)
                if is_part:
                    scene.building_parts.append(b)
                else:
                    scene.buildings.append(b)
            continue

        area_info = _classify_area(tags)
        if area_info:
            cat, surf = area_info
            for ring in outer_rings:
                ad = AreaData(
                    osm_id=f"r{rid}",
                    outer=ring,
                    holes=inner_rings,
                    category=cat,
                    surface=surf,
                    tags=tags,
                )
                if cat == "water":
                    scene.water_areas.append(ad)
                else:
                    scene.areas.append(ad)

    # Pass 4: Standalone Ways
    pad_m = 40.0
    for wid, nds in way_refs.items():
        if wid in consumed_way_ids:
            continue
        tags = way_tags.get(wid, {})
        if not tags:
            continue
        pts = [nodes_xy[n] for n in nds if n in nodes_xy]
        if len(pts) < 2:
            continue

        # Skip ways completely outside the requested bbox (+ small margin)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if (
            max(xs) < proj.min_x - pad_m
            or min(xs) > proj.max_x + pad_m
            or max(ys) < proj.min_y - pad_m
            or min(ys) > proj.max_y + pad_m
        ):
            continue

        is_closed = len(pts) >= 4 and (nds[0] == nds[-1] or _pts_close(pts[0], pts[-1]))
        ring = pts[:-1] if is_closed else pts

        # Buildings & building:parts
        if is_closed and len(ring) >= 3:
            if "building:part" in tags and tags["building:part"] != "no":
                scene.building_parts.append(_make_building(f"w{wid}", ring, [], tags, is_part=True))
                continue
            if "building" in tags and tags["building"] != "no":
                scene.buildings.append(_make_building(f"w{wid}", ring, [], tags, is_part=False))
                continue

        # Area features (plazas, parks, parking, water, railway platforms)
        if is_closed and len(ring) >= 3:
            area_info = _classify_area(tags)
            if area_info:
                cat, surf = area_info
                ad = AreaData(osm_id=f"w{wid}", outer=ring, category=cat, surface=surf, tags=tags)
                if cat == "water":
                    scene.water_areas.append(ad)
                else:
                    scene.areas.append(ad)
                continue

        # Waterways (streams/canals like ручей Парковый)
        waterway = tags.get("waterway", "")
        if waterway in ("stream", "river", "canal", "ditch", "drain"):
            w = _parse_float_metric(tags.get("width")) or (6.0 if waterway == "river" else 3.5 if waterway == "canal" else 2.6)
            scene.waterways.append(
                RoadData(
                    osm_id=f"w{wid}",
                    points=pts,
                    highway=waterway,
                    width=w,
                    surface="water",
                    tags=tags,
                )
            )
            continue

        # Railways & Trams
        railway = tags.get("railway", "")
        if railway in ("rail", "tram", "light_rail", "narrow_gauge", "subway"):
            if tags.get("tunnel") in ("yes", "building_passage") or (_parse_int(tags.get("layer")) or 0) < 0:
                continue
            w = 2.6 if railway == "tram" else 3.6
            scene.railways.append(
                RailwayData(
                    osm_id=f"w{wid}",
                    points=pts,
                    railway_type=railway,
                    width=w,
                    tags=tags,
                )
            )
            continue

        # Roads & Footways
        highway = tags.get("highway", "")
        if highway in VEHICULAR_HIGHWAYS or highway in PEDESTRIAN_HIGHWAYS:
            if tags.get("tunnel") in ("yes", "building_passage") and highway not in PEDESTRIAN_HIGHWAYS:
                continue
            width, lanes = _compute_road_width(tags, highway)
            rd = RoadData(
                osm_id=f"w{wid}",
                points=pts,
                highway=highway,
                width=width,
                lanes=lanes,
                surface=tags.get("surface", "asphalt" if highway in VEHICULAR_HIGHWAYS else "paving_stones"),
                is_bridge=tags.get("bridge") in ("yes", "viaduct", "cantilever"),
                is_tunnel=tags.get("tunnel") in ("yes", "building_passage"),
                layer=_parse_int(tags.get("layer")) or 0,
                oneway=tags.get("oneway") in ("yes", "1", "true"),
                tags=tags,
            )
            if highway in VEHICULAR_HIGHWAYS:
                scene.roads.append(rd)
            else:
                scene.footways.append(rd)

    return scene


def _make_building(
    osm_id: str,
    outer: List[Point2D],
    holes: List[List[Point2D]],
    tags: Dict[str, str],
    is_part: bool,
) -> BuildingData:
    b = BuildingData(
        osm_id=osm_id,
        outer=outer,
        holes=holes,
        tags=tags,
        is_part=is_part,
        is_landmark=_is_landmark(tags),
    )
    h = _parse_float_metric(tags.get("height"))
    min_h = _parse_float_metric(tags.get("min_height")) or 0.0
    levels = _parse_int(tags.get("building:levels")) or 0
    roof_h = _parse_float_metric(tags.get("roof:height")) or 0.0
    roof_levels = _parse_int(tags.get("roof:levels")) or 0

    if roof_h <= 0.0 and roof_levels > 0:
        roof_h = roof_levels * 2.6

    b.height = h if (h and h > 0.5) else 0.0
    b.min_height = max(0.0, min_h)
    b.levels = max(0, levels)
    b.roof_height = max(0.0, roof_h)
    b.roof_shape = (tags.get("roof:shape") or "flat").strip().lower()
    b.roof_color = _parse_osm_color(tags.get("roof:colour") or tags.get("roof:color"))
    b.wall_color = _parse_osm_color(tags.get("building:colour") or tags.get("building:color"))
    return b
