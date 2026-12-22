"""Metric local projection (1 Blender unit = 1 meter) and Web Mercator tile math."""

import math
from typing import Tuple
from .config import GeoBBox

EARTH_RADIUS_M = 6378137.0
DEG_TO_RAD = math.pi / 180.0
RAD_TO_DEG = 180.0 / math.pi


class LocalProjection:
    """Local tangent-plane metric projection centered on a GeoBBox.

    +X points East, +Y points North, +Z points Up, 1 unit = 1 meter.
    For city districts (up to ~10 km), accuracy is within a few millimeters.
    """

    def __init__(self, bbox: GeoBBox):
        self.bbox = bbox
        self.origin_lat = bbox.center_lat
        self.origin_lon = bbox.center_lon
        self._cos_lat = math.cos(self.origin_lat * DEG_TO_RAD)
        # Meters per degree on WGS84 ellipsoid at origin latitude
        lat_rad = self.origin_lat * DEG_TO_RAD
        self._m_per_deg_lat = (
            111132.92
            - 559.82 * math.cos(2.0 * lat_rad)
            + 1.175 * math.cos(4.0 * lat_rad)
            - 0.0023 * math.cos(6.0 * lat_rad)
        )
        self._m_per_deg_lon = (
            111412.84 * math.cos(lat_rad)
            - 93.5 * math.cos(3.0 * lat_rad)
            + 0.118 * math.cos(5.0 * lat_rad)
        )

        self.min_x, self.min_y = self.latlon_to_xy(bbox.south, bbox.west)
        self.max_x, self.max_y = self.latlon_to_xy(bbox.north, bbox.east)

    @property
    def width_m(self) -> float:
        return self.max_x - self.min_x

    @property
    def height_m(self) -> float:
        return self.max_y - self.min_y

    def latlon_to_xy(self, lat: float, lon: float) -> Tuple[float, float]:
        x = (lon - self.origin_lon) * self._m_per_deg_lon
        y = (lat - self.origin_lat) * self._m_per_deg_lat
        return (x, y)

    def xy_to_latlon(self, x: float, y: float) -> Tuple[float, float]:
        lon = self.origin_lon + x / self._m_per_deg_lon
        lat = self.origin_lat + y / self._m_per_deg_lat
        return (lat, lon)

    def xy_to_uv(self, x: float, y: float) -> Tuple[float, float]:
        """Map local XY to [0, 1] x [0, 1] inside the bbox (u=0 West, v=0 South)."""
        u = (x - self.min_x) / max(self.width_m, 1e-6)
        v = (y - self.min_y) / max(self.height_m, 1e-6)
        return (u, v)


def latlon_to_tile_float(lat: float, lon: float, zoom: int) -> Tuple[float, float]:
    """Convert WGS84 lat/lon to fractional slippy-map tile coordinates (xtile, ytile)."""
    lat_clamped = max(-85.05112878, min(85.05112878, lat))
    lat_rad = lat_clamped * DEG_TO_RAD
    n = float(1 << zoom)
    xtile = (lon + 180.0) / 360.0 * n
    ytile = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return (xtile, ytile)


def tile_to_latlon(xtile: float, ytile: float, zoom: int) -> Tuple[float, float]:
    """Convert slippy-map tile coordinates to WGS84 (lat, lon)."""
    n = float(1 << zoom)
    lon = xtile / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1.0 - 2.0 * ytile / n)))
    lat = lat_rad * RAD_TO_DEG
    return (lat, lon)


def tile_to_quadkey(x: int, y: int, zoom: int) -> str:
    """Convert XYZ tile index to Bing Maps quadkey string."""
    chars = []
    for i in range(zoom, 0, -1):
        digit = 0
        mask = 1 << (i - 1)
        if (x & mask) != 0:
            digit += 1
        if (y & mask) != 0:
            digit += 2
        chars.append(str(digit))
    return "".join(chars)
