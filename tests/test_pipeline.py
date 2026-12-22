"""Comprehensive automated test suite for RealWorld2Godot addon."""

import ast
import json
import math
import os
import sys
import tempfile
import types
import unittest
import numpy as np

# Ensure parent directory is importable as package 'realworld_godot'
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT_DIR = os.path.dirname(REPO_ROOT)
if PARENT_DIR not in sys.path:
    sys.path.insert(0, PARENT_DIR)

from unikr_geoforge.core.config import GeoBBox, GenerationConfig
TEST_BBOX = GeoBBox(south=54.7178, west=20.4945, north=54.7232, east=20.5062)
from unikr_geoforge.core.image_io import save_png_rgba, load_image_rgb
from unikr_geoforge.core.osm_fetcher import parse_osm_xml
from unikr_geoforge.core.projection import LocalProjection, latlon_to_tile_float, tile_to_quadkey
from unikr_geoforge.core.satellite_analysis import (
    detect_trees_from_satellite,
    extract_building_roof_colors,
)
from unikr_geoforge.core.terrain_fetcher import TerrainSampler
from unikr_geoforge.geometry.building_builder import build_all_buildings
from unikr_geoforge.geometry.ground_builder import build_all_ground_layers
from unikr_geoforge.geometry.poly2d import (
    buffer_polyline_to_polygon,
    ensure_ccw,
    merge_holes_into_ring,
    offset_polygon,
    oriented_bbox,
    signed_area,
    triangulate_polygon_earclip,
)
from unikr_geoforge.geometry.tree_builder import build_tree_instance_transforms, build_tree_templates
from unikr_geoforge.materials.procedural_pbr import _generate_facade_trimsheet, _generate_surface_texture
from unikr_geoforge.ui.operators import parse_coords_or_url


SYNTHETIC_OSM_XML = """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6">
  <!-- Cathedral outline + 2 building:parts (body + onion dome) -->
  <node id="1" lat="54.72040" lon="20.50050"/>
  <node id="2" lat="54.72040" lon="20.50100"/>
  <node id="3" lat="54.72080" lon="20.50100"/>
  <node id="4" lat="54.72080" lon="20.50050"/>

  <node id="5" lat="54.72050" lon="20.50062"/>
  <node id="6" lat="54.72050" lon="20.50088"/>
  <node id="7" lat="54.72070" lon="20.50088"/>
  <node id="8" lat="54.72070" lon="20.50062"/>

  <!-- Commercial Mall (flat roof) -->
  <node id="11" lat="54.71920" lon="20.49850"/>
  <node id="12" lat="54.71920" lon="20.49960"/>
  <node id="13" lat="54.71980" lon="20.49960"/>
  <node id="14" lat="54.71980" lon="20.49850"/>

  <!-- Historical pitched roof building (no roof:colour -> filled from satellite!) -->
  <node id="21" lat="54.71960" lon="20.50180"/>
  <node id="22" lat="54.71960" lon="20.50260"/>
  <node id="23" lat="54.72010" lon="20.50260"/>
  <node id="24" lat="54.72010" lon="20.50180"/>

  <!-- Intersecting roads -->
  <node id="31" lat="54.71850" lon="20.50000"/>
  <node id="32" lat="54.72000" lon="20.50000"/>
  <node id="33" lat="54.72200" lon="20.50000"/>
  <node id="34" lat="54.72000" lon="20.49700"/>
  <node id="35" lat="54.72000" lon="20.50300"/>

  <!-- Tramway & Railway -->
  <node id="41" lat="54.71860" lon="20.49980"/>
  <node id="42" lat="54.72190" lon="20.49980"/>
  <node id="43" lat="54.72100" lon="20.49600"/>
  <node id="44" lat="54.72250" lon="20.49750"/>

  <!-- Pedestrian Plaza -->
  <node id="51" lat="54.71985" lon="20.49980"/>
  <node id="52" lat="54.71985" lon="20.50040"/>
  <node id="53" lat="54.72030" lon="20.50040"/>
  <node id="54" lat="54.72030" lon="20.49980"/>

  <!-- Stream (Парковый ручей) -->
  <node id="61" lat="54.72150" lon="20.50050"/>
  <node id="62" lat="54.72130" lon="20.50350"/>

  <!-- Park area -->
  <node id="71" lat="54.72100" lon="20.50100"/>
  <node id="72" lat="54.72100" lon="20.50400"/>
  <node id="73" lat="54.72260" lon="20.50400"/>
  <node id="74" lat="54.72260" lon="20.50100"/>

  <!-- Standalone OSM tree -->
  <node id="81" lat="54.72180" lon="20.50200">
    <tag k="natural" v="tree"/>
    <tag k="height" v="11"/>
    <tag k="diameter_crown" v="7"/>
  </node>

  <!-- Ways -->
  <way id="100">
    <nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="1"/>
    <tag k="building" v="cathedral"/>
    <tag k="name" v="Собор Христа Спасителя"/>
    <tag k="height" v="51"/>
  </way>
  <way id="101">
    <nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="1"/>
    <tag k="building:part" v="cathedral"/>
    <tag k="amenity" v="place_of_worship"/>
    <tag k="height" v="28"/>
    <tag k="roof:shape" v="hipped"/>
  </way>
  <way id="102">
    <nd ref="5"/><nd ref="6"/><nd ref="7"/><nd ref="8"/><nd ref="5"/>
    <tag k="building:part" v="cathedral"/>
    <tag k="amenity" v="place_of_worship"/>
    <tag k="min_height" v="28"/>
    <tag k="height" v="51"/>
    <tag k="roof:shape" v="onion"/>
    <tag k="roof:height" v="12"/>
    <tag k="roof:colour" v="gold"/>
  </way>
  <way id="103">
    <nd ref="11"/><nd ref="12"/><nd ref="13"/><nd ref="14"/><nd ref="11"/>
    <tag k="building" v="mall"/>
    <tag k="building:levels" v="4"/>
    <tag k="roof:shape" v="flat"/>
  </way>
  <way id="104">
    <nd ref="21"/><nd ref="22"/><nd ref="23"/><nd ref="24"/><nd ref="21"/>
    <tag k="building" v="university"/>
    <tag k="building:levels" v="4"/>
    <tag k="roof:shape" v="gabled"/>
  </way>
  <way id="200">
    <nd ref="31"/><nd ref="32"/><nd ref="33"/>
    <tag k="highway" v="primary"/>
    <tag k="lanes" v="4"/>
    <tag k="surface" v="asphalt"/>
  </way>
  <way id="201">
    <nd ref="34"/><nd ref="32"/><nd ref="35"/>
    <tag k="highway" v="secondary"/>
    <tag k="lanes" v="2"/>
    <tag k="surface" v="cobblestone"/>
  </way>
  <way id="202">
    <nd ref="41"/><nd ref="42"/>
    <tag k="railway" v="tram"/>
  </way>
  <way id="203">
    <nd ref="43"/><nd ref="44"/>
    <tag k="railway" v="rail"/>
  </way>
  <way id="204">
    <nd ref="51"/><nd ref="52"/><nd ref="53"/><nd ref="54"/><nd ref="51"/>
    <tag k="highway" v="pedestrian"/>
    <tag k="area" v="yes"/>
  </way>
  <way id="205">
    <nd ref="61"/><nd ref="62"/>
    <tag k="waterway" v="stream"/>
    <tag k="width" v="4.0"/>
  </way>
  <way id="206">
    <nd ref="71"/><nd ref="72"/><nd ref="73"/><nd ref="74"/><nd ref="71"/>
    <tag k="leisure" v="park"/>
  </way>
</osm>
"""


def _assert_mesh_valid(tc: unittest.TestCase, verts, faces, uvs, label: str):
    tc.assertGreater(len(verts), 0, f"{label}: empty verts")
    tc.assertGreater(len(faces), 0, f"{label}: empty faces")
    n_verts = len(verts)
    for x, y, z in verts:
        tc.assertTrue(math.isfinite(x) and math.isfinite(y) and math.isfinite(z), f"{label}: NaN/Inf vert")
    total_loops = 0
    for f in faces:
        tc.assertGreaterEqual(len(f), 3, f"{label}: degenerate face")
        total_loops += len(f)
        for vi in f:
            tc.assertTrue(0 <= vi < n_verts, f"{label}: out-of-range vert index {vi}/{n_verts}")
    tc.assertEqual(len(uvs), total_loops, f"{label}: UV loop count mismatch ({len(uvs)} != {total_loops})")


class TestRealWorld2Godot(unittest.TestCase):
    def test_01_all_python_files_parse_cleanly(self):
        py_files = []
        for root, _dirs, files in os.walk(REPO_ROOT):
            for fn in files:
                if fn.endswith(".py"):
                    py_files.append(os.path.join(root, fn))
        self.assertGreaterEqual(len(py_files), 15)
        for path in py_files:
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            ast.parse(src, filename=path)

    def test_02_projection_and_tiles(self):
        bbox = TEST_BBOX
        proj = LocalProjection(bbox)
        self.assertGreater(proj.width_m, 500.0)
        self.assertGreater(proj.height_m, 400.0)
        x, y = proj.latlon_to_xy(bbox.center_lat, bbox.center_lon)
        self.assertAlmostEqual(x, 0.0, places=5)
        self.assertAlmostEqual(y, 0.0, places=5)
        lat2, lon2 = proj.xy_to_latlon(123.4, -56.7)
        x2, y2 = proj.latlon_to_xy(lat2, lon2)
        self.assertAlmostEqual(x2, 123.4, places=3)
        self.assertAlmostEqual(y2, -56.7, places=3)
        xt, yt = latlon_to_tile_float(54.7209, 20.5008, 17)
        qk = tile_to_quadkey(int(xt), int(yt), 17)
        self.assertEqual(len(qk), 17)

    def test_03_url_and_coord_parser(self):
        bb1 = parse_coords_or_url("https://yandex.ru/maps/22/kaliningrad/?ll=20.500800%2C54.720900&z=16")
        self.assertIsNotNone(bb1)
        self.assertAlmostEqual(bb1.center_lat, 54.7209, places=4)
        self.assertAlmostEqual(bb1.center_lon, 20.5008, places=4)

        bb2 = parse_coords_or_url("https://www.openstreetmap.org/#map=17/54.7209/20.5008")
        self.assertIsNotNone(bb2)
        self.assertAlmostEqual(bb2.center_lat, 54.7209, places=4)

        bb3 = parse_coords_or_url("https://www.google.com/maps/@54.7209,20.5008,16z")
        self.assertIsNotNone(bb3)
        self.assertAlmostEqual(bb3.center_lon, 20.5008, places=4)

        bb4 = parse_coords_or_url("54.7178, 20.4945, 54.7232, 20.5062")
        self.assertIsNotNone(bb4)
        self.assertAlmostEqual(bb4.south, 54.7178, places=4)
        self.assertAlmostEqual(bb4.east, 20.5062, places=4)

        self.assertIsNone(parse_coords_or_url("not a coordinate"))

    def test_04_poly2d_geometry(self):
        # Concave L-shape polygon
        l_shape = [(0, 0), (10, 0), (10, 4), (4, 4), (4, 10), (0, 10)]
        ccw = ensure_ccw(l_shape)
        self.assertAlmostEqual(signed_area(ccw), 64.0, places=3)
        tris = triangulate_polygon_earclip(ccw)
        self.assertEqual(len(tris), len(ccw) - 2)

        # Polygon with courtyard hole
        outer = [(0, 0), (20, 0), (20, 20), (0, 20)]
        hole = [(6, 6), (14, 6), (14, 14), (6, 14)]
        merged = merge_holes_into_ring(outer, [hole])
        tris_h = triangulate_polygon_earclip(merged)
        self.assertGreater(len(tris_h), 4)

        # Polyline buffer
        buf = buffer_polyline_to_polygon([(0, 0), (20, 0), (20, 20)], half_width=3.5)
        self.assertGreater(signed_area(buf), 100.0)

        # Offset & OBB
        inset = offset_polygon(outer, -1.0)
        self.assertAlmostEqual(signed_area(inset), 18.0 * 18.0, places=1)
        _c, _u, _v, hu, hv = oriented_bbox(outer)
        self.assertAlmostEqual(hu, 10.0, places=2)
        self.assertAlmostEqual(hv, 10.0, places=2)

    def test_05_full_synthetic_pipeline_and_satellite_cv(self):
        bbox = TEST_BBOX
        proj = LocalProjection(bbox)

        with tempfile.TemporaryDirectory() as tmp:
            osm_file = os.path.join(tmp, "test.osm")
            with open(osm_file, "w", encoding="utf-8") as f:
                f.write(SYNTHETIC_OSM_XML)

            scene = parse_osm_xml(osm_file, proj)
            self.assertEqual(len(scene.buildings), 3)
            self.assertEqual(len(scene.building_parts), 2)
            self.assertEqual(len(scene.roads), 2)
            self.assertEqual(len(scene.railways), 2)
            self.assertEqual(len(scene.waterways), 1)
            self.assertEqual(len(scene.trees), 1)

            # Build synthetic 512x512 satellite ortho:
            # - terracotta red roof over building 104
            # - rich textured green tree canopy blobs in the NE park area
            ortho = np.full((512, 512, 3), 110, dtype=np.uint8)
            rng = np.random.default_rng(42)

            # Paint terracotta red over historical building 104 (lat 54.7196..54.7201, lon 20.5018..20.5026)
            for lat_s, lon_s in [(54.71985, 20.50220)]:
                x, y = proj.latlon_to_xy(lat_s, lon_s)
                u, v = proj.xy_to_uv(x, y)
                px, py = int(u * 511), int((1.0 - v) * 511)
                ortho[max(0, py - 25) : min(512, py + 25), max(0, px - 25) : min(512, px + 25)] = [185, 78, 52]

            # Paint textured forest canopy in the park (lat 54.7212..54.7224, lon 20.5014..20.5036)
            x0, y0 = proj.latlon_to_xy(54.7224, 20.5014)
            x1, y1 = proj.latlon_to_xy(54.7212, 20.5036)
            u0, v0 = proj.xy_to_uv(x0, y0)
            u1, v1 = proj.xy_to_uv(x1, y1)
            c0, c1 = int(u0 * 511), int(u1 * 511)
            r0, r1 = int((1.0 - v0) * 511), int((1.0 - v1) * 511)
            ph, pw = max(1, r1 - r0), max(1, c1 - c0)
            canopy_tex = np.zeros((ph, pw, 3), dtype=np.uint8)
            noise = rng.integers(-22, 22, size=(ph, pw))
            canopy_tex[:, :, 0] = np.clip(44 + noise, 10, 120)
            canopy_tex[:, :, 1] = np.clip(95 + noise, 35, 160)
            canopy_tex[:, :, 2] = np.clip(36 + noise, 10, 100)
            ortho[r0:r1, c0:c1] = canopy_tex

            # 1) Roof color extraction
            enriched = extract_building_roof_colors(scene, ortho, proj)
            self.assertGreaterEqual(enriched, 1)
            hist_b = [b for b in scene.buildings if b.osm_id == "w104"][0]
            self.assertIsNotNone(hist_b.roof_color)
            self.assertGreater(hist_b.roof_color[0], hist_b.roof_color[1] * 1.4)

            # 2) Satellite tree canopy detection
            trees_all = detect_trees_from_satellite(scene, ortho, proj, min_spacing_m=8.0)
            self.assertGreater(len(trees_all), 5, "Should detect multiple park trees from satellite")

            # 3) Ground layers
            cfg = GenerationConfig(bbox=bbox)
            z_sampler = TerrainSampler(proj, None)
            ground = build_all_ground_layers(scene, proj, z_sampler, cfg)
            for key in ("Terrain_Base", "Roads_Asphalt", "Roads_Cobblestone", "Plazas_Paved", "Railways_Ballast", "Railways_Steel", "Water"):
                self.assertIn(key, ground, f"Missing ground layer {key}")
                _assert_mesh_valid(self, *ground[key], label=key)

            # 4) Buildings & Landmarks (verify outer cathedral outline skipped in favor of its 2 parts!)
            city_batch, lm_batch, lm_meta = build_all_buildings(scene, proj, z_sampler, cfg)
            _assert_mesh_valid(self, city_batch.verts, city_batch.faces, city_batch.uvs, "City_Buildings")
            self.assertEqual(len(city_batch.mat_indices), len(city_batch.faces))
            _assert_mesh_valid(self, lm_batch.verts, lm_batch.faces, lm_batch.uvs, "City_Landmarks")
            self.assertEqual(len(lm_batch.mat_indices), len(lm_batch.faces))
            self.assertEqual(len(lm_meta), 2, "Cathedral should be represented by its 2 detailed building:parts")
            self.assertIn("Roof_Tile_Terracotta", city_batch.mat_keys)
            self.assertIn("Roof_Gold", lm_batch.mat_keys)

            # 5) Tree templates & instances
            templates = build_tree_templates()
            for tname, (v, f, u, m) in templates.items():
                _assert_mesh_valid(self, v, f, u, f"TreeTemplate_{tname}")
                self.assertEqual(len(m), len(f))
            insts = build_tree_instance_transforms(trees_all, z_sampler)
            self.assertEqual(len(insts), len(trees_all))

    def test_06_procedural_pbr_textures_and_png_roundtrip(self):
        for style in ("historical", "soviet", "modern", "commercial", "industrial", "landmark"):
            alb, rgh = _generate_facade_trimsheet(style, size=256)
            self.assertEqual(alb.shape, (256, 256, 3))
            self.assertEqual(rgh.shape, (256, 256))
            self.assertEqual(alb.dtype, np.uint8)

        for surf in ("asphalt", "cobblestone", "plaza", "grass", "water", "Roof_Tile_Terracotta", "Roof_Gold"):
            alb, rgh = _generate_surface_texture(surf, size=128)
            self.assertEqual(alb.shape, (128, 128, 3))
            self.assertEqual(rgh.shape, (128, 128))

        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "test.png")
            save_png_rgba(p, alb)
            loaded = load_image_rgb(p)
            self.assertIsNotNone(loaded)
            self.assertTrue(np.array_equal(alb, loaded))

    def test_07_v11_height_sanity_round_roof_overture_and_poisson(self):
        from unikr_geoforge.core.osm_model import BuildingData, OSMSceneData
        from unikr_geoforge.core.overture_fetcher import enrich_heights_from_overture
        from unikr_geoforge.geometry.building_builder import resolve_building_heights

        bbox = TEST_BBOX
        proj = LocalProjection(bbox)
        cfg = GenerationConfig(bbox=bbox)

        # 1) Corrupted OSM height (3-story school tagged height=51 -> must clamp to ~10m!)
        bad_school = BuildingData(
            osm_id="w128028009",
            outer=[(0, 0), (20, 0), (20, 10), (0, 10)],
            tags={"building": "school", "building:levels": "3", "height": "51"},
            height=51.0,
            levels=3,
        )
        _zmin, _zwall, ztop = resolve_building_heights(bad_school, cfg, 200.0)
        self.assertLess(ztop, 14.0, f"Corrupted school height was not sanitized: {ztop}")
        self.assertGreater(ztop, 8.0)

        # 2) Round barrel vault roof + dome with drum
        sc = OSMSceneData(
            buildings=[
                BuildingData(
                    osm_id="w_arch",
                    outer=[(0, 0), (8, 0), (8, 5), (0, 5)],
                    tags={"building": "church", "height": "7", "roof:shape": "round"},
                    height=7.0,
                    roof_shape="round",
                ),
                BuildingData(
                    osm_id="w_dome",
                    outer=[(20, 0), (28, 0), (28, 8), (20, 8)],
                    tags={"building": "cathedral", "height": "55", "roof:shape": "dome"},
                    height=55.0,
                    roof_shape="dome",
                    is_landmark=True,
                ),
            ]
        )
        cb, lb, _lm = build_all_buildings(sc, proj, TerrainSampler(proj, None), cfg)
        _assert_mesh_valid(self, cb.verts, cb.faces, cb.uvs, "RoundRoof")
        _assert_mesh_valid(self, lb.verts, lb.faces, lb.uvs, "DomeWithDrum")

        # 3) Overture Maps GeoJSON height enrichment
        lat0, lon0 = proj.xy_to_latlon(5.0, 5.0)
        ov_geojson = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"height": 14.5, "num_floors": 4},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[
                            [lon0 - 0.0001, lat0 - 0.0001],
                            [lon0 + 0.0001, lat0 - 0.0001],
                            [lon0 + 0.0001, lat0 + 0.0001],
                            [lon0 - 0.0001, lat0 + 0.0001],
                            [lon0 - 0.0001, lat0 - 0.0001],
                        ]],
                    },
                }
            ],
        }
        sc_ov = OSMSceneData(
            buildings=[
                BuildingData(osm_id="w_no_h", outer=[(0, 0), (10, 0), (10, 10), (0, 10)], tags={"building": "yes"})
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            gp = os.path.join(tmp, "overture.geojson")
            with open(gp, "w", encoding="utf-8") as f:
                json.dump(ov_geojson, f)
            cnt = enrich_heights_from_overture(sc_ov, gp, proj)
            self.assertEqual(cnt, 1)
            self.assertAlmostEqual(sc_ov.buildings[0].height, 14.5, places=2)
            self.assertEqual(sc_ov.buildings[0].levels, 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
