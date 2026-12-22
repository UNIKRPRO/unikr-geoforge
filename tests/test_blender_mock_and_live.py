"""High-fidelity Blender bpy mock test + real Kaliningrad Ploshchad Pobedy live smoke test."""

import importlib
import json
import os
import sys
import tempfile
import types
import unittest
import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT_DIR = os.path.dirname(REPO_ROOT)
if PARENT_DIR not in sys.path:
    sys.path.insert(0, PARENT_DIR)


class _FakeCollectionContainer(dict):
    def new(self, name, *args, **kwargs):
        raise NotImplementedError

    def remove(self, item, do_unlink=False):
        for k, v in list(self.items()):
            if v is item:
                del self[k]
                break


class _FakePixels:
    def __init__(self, count):
        self.data = np.zeros(count, dtype=np.float32)

    def foreach_set(self, arr):
        arr_np = np.asarray(arr, dtype=np.float32)
        if arr_np.size != self.data.size:
            raise ValueError(f"pixels size mismatch: {arr_np.size} != {self.data.size}")
        self.data[:] = arr_np

    def foreach_get(self, buf):
        buf[:] = self.data


class _FakeImage:
    def __init__(self, name, width, height):
        self.name = name
        self.size = (width, height)
        self.pixels = _FakePixels(width * height * 4)
        self.colorspace_settings = types.SimpleNamespace(name="sRGB")
        self.packed = False

    def pack(self):
        self.packed = True


class _FakeImages(_FakeCollectionContainer):
    def new(self, name, width, height, alpha=True, float_buffer=False):
        img = _FakeImage(name, width, height)
        self[name] = img
        return img


class _FakeNodeSocket:
    def __init__(self, name):
        self.name = name
        self.default_value = None


class _FakeNode:
    def __init__(self, bl_idname):
        self.bl_idname = bl_idname
        self.location = (0, 0)
        self.image = None
        if bl_idname == "ShaderNodeOutputMaterial":
            self.inputs = {"Surface": _FakeNodeSocket("Surface")}
            self.outputs = {}
        elif bl_idname == "ShaderNodeBsdfPrincipled":
            self.inputs = {
                "Base Color": _FakeNodeSocket("Base Color"),
                "Metallic": _FakeNodeSocket("Metallic"),
                "Roughness": _FakeNodeSocket("Roughness"),
            }
            self.outputs = {"BSDF": _FakeNodeSocket("BSDF")}
        elif bl_idname == "ShaderNodeTexImage":
            self.inputs = {}
            self.outputs = {"Color": _FakeNodeSocket("Color")}
        else:
            self.inputs = {}
            self.outputs = {}


class _FakeNodes(list):
    def new(self, bl_idname):
        n = _FakeNode(bl_idname)
        self.append(n)
        return n


class _FakeLinks(list):
    def new(self, out_s, in_s):
        self.append((out_s, in_s))


class _FakeMaterial:
    def __init__(self, name):
        self.name = name
        self.use_nodes = False
        self.node_tree = types.SimpleNamespace(nodes=_FakeNodes(), links=_FakeLinks())


class _FakeMaterials(_FakeCollectionContainer):
    def new(self, name):
        m = _FakeMaterial(name)
        self[name] = m
        return m


class _FakeForeachArray:
    def __init__(self, count, item_size=1):
        self._count = count
        self._item_size = item_size
        self.values = None

    def __len__(self):
        return self._count

    def foreach_set(self, attr, seq):
        if len(seq) != self._count * self._item_size:
            raise ValueError(
                f"foreach_set({attr}) length mismatch: got {len(seq)}, expected {self._count * self._item_size}"
            )
        self.values = list(seq)


class _FakeUVLayers:
    def __init__(self, n_loops):
        self._n_loops = n_loops
        self.layers = {}

    def new(self, name="UVMap"):
        layer = types.SimpleNamespace(name=name, data=_FakeForeachArray(self._n_loops, item_size=2))
        self.layers[name] = layer
        return layer


class _FakeMesh:
    def __init__(self, name):
        self.name = name
        self.verts = []
        self.faces = []
        self.loops = []
        self.polygons = _FakeForeachArray(0, 1)
        self.uv_layers = _FakeUVLayers(0)
        self.materials = []
        self.users = 0

    def from_pydata(self, verts, edges, faces):
        self.verts = list(verts)
        self.faces = list(faces)
        n_loops = sum(len(f) for f in faces)
        self.loops = [None] * n_loops
        self.polygons = _FakeForeachArray(len(faces), 1)
        self.uv_layers = _FakeUVLayers(n_loops)

    def update(self):
        pass


class _FakeMeshes(_FakeCollectionContainer):
    def new(self, name):
        m = _FakeMesh(name)
        self[name] = m
        return m


class _FakeObject:
    def __init__(self, name, data):
        self.name = name
        self.data = data
        if data is not None:
            data.users += 1
        self.location = (0.0, 0.0, 0.0)
        self.rotation_euler = (0.0, 0.0, 0.0)
        self.scale = (1.0, 1.0, 1.0)
        self.selected = False

    def select_set(self, val):
        self.selected = bool(val)


class _FakeObjects(_FakeCollectionContainer):
    def __iter__(self):
        return iter(self.values())

    def new(self, name, data):
        o = _FakeObject(name, data)
        self[name] = o
        return o

    def link(self, obj):
        self[obj.name] = obj


class _FakeChildren(list):
    def link(self, col):
        if col not in self:
            self.append(col)


class _FakeCollection:
    def __init__(self, name):
        self.name = name
        self.objects = _FakeObjects()
        self.children = _FakeChildren()


class _FakeCollections(_FakeCollectionContainer):
    def new(self, name):
        c = _FakeCollection(name)
        self[name] = c
        return c


def install_mock_bpy():
    """Install a high-fidelity mock bpy module into sys.modules."""
    bpy = types.ModuleType("bpy")
    bpy.types = types.SimpleNamespace(
        PropertyGroup=type("PropertyGroup", (), {}),
        Operator=type("Operator", (), {}),
        Panel=type("Panel", (), {}),
        Scene=type("Scene", (dict,), {}),
        Mesh=_FakeMesh,
    )
    bpy.props = types.ModuleType("bpy.props")
    bpy.props.BoolProperty = lambda **kw: kw
    bpy.props.EnumProperty = lambda **kw: kw
    bpy.props.FloatProperty = lambda **kw: kw
    bpy.props.IntProperty = lambda **kw: kw
    bpy.props.StringProperty = lambda **kw: kw
    bpy.props.PointerProperty = lambda **kw: kw
    bpy.__path__ = []
    sys.modules["bpy.props"] = bpy.props
    registered = []
    bpy.utils = types.SimpleNamespace(
        register_class=lambda cls: registered.append(cls),
        unregister_class=lambda cls: registered.remove(cls) if cls in registered else None,
        _registered=registered,
    )
    bpy.path = types.SimpleNamespace(abspath=lambda p: os.path.abspath(p.lstrip("/")))

    scene_obj = bpy.types.Scene()
    scene_obj.collection = _FakeCollection("Scene Collection")

    bpy.data = types.SimpleNamespace(
        collections=_FakeCollections(),
        objects=_FakeObjects(),
        meshes=_FakeMeshes(),
        materials=_FakeMaterials(),
        images=_FakeImages(),
    )
    bpy.context = types.SimpleNamespace(scene=scene_obj)

    exported_calls = []

    class _FakeGLTF:
        def __call__(self, **kwargs):
            exported_calls.append(kwargs)
            fp = kwargs["filepath"]
            with open(fp, "wb") as f:
                f.write(b"glTF_MOCK_BINARY")

        def get_rna_type(self):
            return types.SimpleNamespace(
                properties={
                    "filepath": None,
                    "export_format": None,
                    "use_selection": None,
                    "export_yup": None,
                    "export_apply": None,
                    "export_texcoords": None,
                    "export_normals": None,
                    "export_materials": None,
                    "export_image_format": None,
                    "export_cameras": None,
                    "export_lights": None,
                }
            )

    bpy.ops = types.SimpleNamespace(
        object=types.SimpleNamespace(select_all=lambda action="DESELECT": None),
        export_scene=types.SimpleNamespace(gltf=_FakeGLTF()),
        _exported_calls=exported_calls,
    )
    sys.modules["bpy"] = bpy
    return bpy


class TestBlenderMockAndLiveKaliningrad(unittest.TestCase):
    def test_01_blender_addon_register_generate_export(self):
        bpy = install_mock_bpy()

        # Reload modules that check _HAS_BPY at import time
        for mod_name in [
            "unikr_geoforge.core.image_io",
            "unikr_geoforge.materials.procedural_pbr",
            "unikr_geoforge.godot.exporter",
            "unikr_geoforge.ui.properties",
            "unikr_geoforge.ui.operators",
            "unikr_geoforge.ui.panels",
            "unikr_geoforge",
        ]:
            if mod_name in sys.modules:
                importlib.reload(sys.modules[mod_name])
            else:
                importlib.import_module(mod_name)

        import unikr_geoforge
        from unikr_geoforge.core.config import GenerationConfig, LOCATION_PRESETS
        from unikr_geoforge.godot.exporter import build_blender_scene, export_godot_glb
        from unikr_geoforge.tests.test_pipeline import SYNTHETIC_OSM_XML

        # Test register / unregister lifecycle
        unikr_geoforge.register()
        self.assertEqual(len(bpy.utils._registered), 6)
        self.assertTrue(hasattr(bpy.types.Scene, "unikr_geoforge"))

        _label, bbox = LOCATION_PRESETS["KALININGRAD_POBEDY"]
        with tempfile.TemporaryDirectory() as tmp:
            osm_path = os.path.join(tmp, "kaliningrad_synth.osm")
            with open(osm_path, "w", encoding="utf-8") as f:
                f.write(SYNTHETIC_OSM_XML)

            cfg = GenerationConfig(
                bbox=bbox,
                cache_dir=tmp,
                local_osm_path=osm_path,
                use_satellite=False,
                use_terrain=False,
            )
            stats = build_blender_scene(cfg)
            self.assertGreater(stats["buildings_count"], 0)
            self.assertGreater(stats["roads_count"], 0)
            self.assertGreater(len(bpy.data.meshes), 5)
            self.assertGreater(len(bpy.data.materials), 15)
            self.assertGreater(len(bpy.data.images), 15)
            self.assertIn("UNIKR_GeoForge_Map", bpy.data.collections)
            self.assertIn("City_Buildings-col", bpy.data.objects)
            self.assertIn("Roads_Asphalt-col", bpy.data.objects)

            glb_out = os.path.join(tmp, "kaliningrad_pobedy.glb")
            glb_path, meta_path = export_godot_glb(glb_out, collection_name="UNIKR_GeoForge_Map")
            self.assertTrue(os.path.isfile(glb_path))
            self.assertTrue(os.path.isfile(meta_path))
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            self.assertEqual(meta["buildings_count"], stats["buildings_count"])

        unikr_geoforge.unregister()
        self.assertEqual(len(bpy.utils._registered), 0)

    def test_02_live_kaliningrad_ploshchad_pobedy_real_data(self):
        """Fetch real Kaliningrad Ploshchad Pobedy OSM + Esri satellite tiles and verify full pipeline!"""
        from unikr_geoforge.core.config import GenerationConfig, LOCATION_PRESETS
        from unikr_geoforge.core.osm_fetcher import fetch_osm_xml, parse_osm_xml
        from unikr_geoforge.core.projection import LocalProjection
        from unikr_geoforge.core.satellite_analysis import (
            detect_trees_from_satellite,
            extract_building_roof_colors,
        )
        from unikr_geoforge.core.satellite_fetcher import fetch_satellite_ortho
        from unikr_geoforge.core.terrain_fetcher import TerrainSampler
        from unikr_geoforge.geometry.building_builder import build_all_buildings
        from unikr_geoforge.geometry.ground_builder import build_all_ground_layers
        from unikr_geoforge.geometry.tree_builder import build_tree_instance_transforms
        from unikr_geoforge.tests.test_pipeline import _assert_mesh_valid

        _label, bbox = LOCATION_PRESETS["KALININGRAD_POBEDY"]
        proj = LocalProjection(bbox)

        with tempfile.TemporaryDirectory() as tmp:
            try:
                osm_path = fetch_osm_xml(bbox, tmp, timeout=35)
            except Exception as exc:
                self.skipTest(f"Live Overpass unavailable in this environment: {exc}")

            scene = parse_osm_xml(osm_path, proj)
            print(
                f"\n[LIVE KALININGRAD] OSM parsed: buildings={len(scene.buildings)}, "
                f"parts={len(scene.building_parts)}, roads={len(scene.roads)}, "
                f"railways={len(scene.railways)}, areas={len(scene.areas)}, osm_trees={len(scene.trees)}"
            )
            self.assertGreater(len(scene.buildings), 30)
            self.assertGreater(len(scene.roads), 20)

            ortho = fetch_satellite_ortho(bbox, tmp, source="ESRI", zoom=17)
            if ortho is not None:
                print(f"[LIVE KALININGRAD] Esri ortho stitched: shape={ortho.shape}")
                enriched = extract_building_roof_colors(scene, ortho, proj)
                trees_all = detect_trees_from_satellite(scene, ortho, proj, min_spacing_m=6.0)
                print(f"[LIVE KALININGRAD] Roofs colored={enriched}, total trees={len(trees_all)}")
                self.assertGreater(enriched, 10)
                self.assertGreater(len(trees_all), len(scene.trees))
            else:
                trees_all = scene.trees

            cfg = GenerationConfig(bbox=bbox, use_satellite=(ortho is not None))
            z_sampler = TerrainSampler(proj, None)

            ground = build_all_ground_layers(scene, proj, z_sampler, cfg)
            for k, mesh_tuple in ground.items():
                _assert_mesh_valid(self, *mesh_tuple, label=f"Live_{k}")

            city_batch, lm_batch, lm_meta = build_all_buildings(scene, proj, z_sampler, cfg)
            _assert_mesh_valid(self, city_batch.verts, city_batch.faces, city_batch.uvs, "Live_City_Buildings")
            self.assertEqual(len(city_batch.mat_indices), len(city_batch.faces))
            if lm_batch.verts:
                _assert_mesh_valid(self, lm_batch.verts, lm_batch.faces, lm_batch.uvs, "Live_Landmarks")
                self.assertEqual(len(lm_batch.mat_indices), len(lm_batch.faces))

            insts = build_tree_instance_transforms(trees_all, z_sampler)
            self.assertEqual(len(insts), len(trees_all))
            print(
                f"[LIVE KALININGRAD] Meshes verified! City faces={len(city_batch.faces)}, "
                f"Landmark faces={len(lm_batch.faces)}, Landmarks={len(lm_meta)}, "
                f"Ground layers={list(ground.keys())}"
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
