"""Blender Scene PropertyGroup for RealWorld2Godot settings."""

import os
import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from ..core.config import GeoBBox, GenerationConfig, LOCATION_PRESETS


_PRESET_ITEMS = [("CUSTOM", "Свои координаты", "Ввести координаты вручную или из буфера")] + [
    (key, label, label) for key, (label, _bbox) in LOCATION_PRESETS.items()
]


def _on_preset_changed(self, context):
    key = self.location_preset
    if key in LOCATION_PRESETS:
        _label, bbox = LOCATION_PRESETS[key]
        self.bbox_south = bbox.south
        self.bbox_west = bbox.west
        self.bbox_north = bbox.north
        self.bbox_east = bbox.east


class RWGSceneProperties(bpy.types.PropertyGroup):
    location_preset: EnumProperty(
        name="Локация",
        description="Быстрый выбор тестовой локации",
        items=_PRESET_ITEMS,
        default="KALININGRAD_POBEDY",
        update=_on_preset_changed,
    )

    # Default: Kaliningrad Ploshchad Pobedy & Cathedral
    bbox_south: FloatProperty(name="Юг (South)", default=54.7178, min=-85.0, max=85.0, precision=6)
    bbox_west: FloatProperty(name="Запад (West)", default=20.4945, min=-180.0, max=180.0, precision=6)
    bbox_north: FloatProperty(name="Север (North)", default=54.7232, min=-85.0, max=85.0, precision=6)
    bbox_east: FloatProperty(name="Восток (East)", default=20.5062, min=-180.0, max=180.0, precision=6)
    paste_radius_m: FloatProperty(
        name="Радиус при вставке точки (м)",
        description="Половина стороны квадрата при вставке ссылки/точки из Яндекс/OSM/Google Карт",
        default=350.0,
        min=50.0,
        max=2500.0,
    )

    # Data sources
    local_osm_path: StringProperty(
        name="Локальный .osm (опционально)",
        subtype="FILE_PATH",
        default="",
    )
    use_satellite: BoolProperty(
        name="Спутниковый снимок (крыши и деревья)",
        description="Загрузить ортофото для цветов крыш, плоских крыш и детекции крон деревьев",
        default=True,
    )
    satellite_source: EnumProperty(
        name="Источник спутника",
        items=[
            ("ESRI", "Esri World Imagery (бесплатно)", "Открытые спутниковые тайлы Esri"),
            ("BING_VIRTUALEARTH", "Bing Aerial", "Спутниковые тайлы Bing"),
            ("CUSTOM_URL", "Свой XYZ URL", "Шаблон URL с {z}/{x}/{y}"),
            ("LOCAL_FILE", "Свой локальный снимок", "PNG/JPG/GeoTIFF файл, покрывающий выбранную рамку"),
        ],
        default="ESRI",
    )
    satellite_custom_url: StringProperty(
        name="XYZ URL",
        default="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    )
    satellite_local_path: StringProperty(
        name="Файл снимка",
        subtype="FILE_PATH",
        default="",
    )
    satellite_zoom: IntProperty(name="Зум спутника", default=18, min=14, max=19)

    use_terrain: BoolProperty(
        name="Рельеф (DEM)",
        description="Загрузить карту высот (для плоского города лучше оставить выкл.)",
        default=False,
    )

    # Layers
    build_roads: BoolProperty(name="Дороги и перекрёстки", default=True)
    build_sidewalks: BoolProperty(name="Тротуары и дорожки", default=True)
    build_plazas: BoolProperty(name="Площади и бордюры", default=True)
    build_railways: BoolProperty(name="Трамваи и ж/д пути", default=True)
    build_water: BoolProperty(name="Водоёмы и ручьи", default=True)
    build_buildings: BoolProperty(name="Здания (LOD2+ и крыши)", default=True)
    build_trees: BoolProperty(name="Деревья (инстансы)", default=True)

    # Smart options
    detect_trees_from_satellite: BoolProperty(
        name="Искать деревья по спутнику",
        description="Дополняет деревья OSM реальными кронами со спутникового снимка",
        default=True,
    )
    extract_roof_colors_from_satellite: BoolProperty(
        name="Цвета крыш со спутника",
        description="Автоматически подбирает цвет крыши каждого дома по снимку",
        default=True,
    )
    bake_flat_roof_ortho: BoolProperty(
        name="Текстура ортофото на плоские крыши",
        description="Проецирует реальный спутник на плоские крыши ТЦ и крупных зданий",
        default=True,
    )
    curb_height: FloatProperty(name="Высота бордюра (м)", default=0.14, min=0.04, max=0.35)
    tree_min_spacing: FloatProperty(name="Шаг деревьев (м)", default=5.5, min=2.5, max=15.0)
    godot_collision_suffix: BoolProperty(
        name="Коллизии Godot (-col)",
        description="Добавляет суффикс -col к земле, дорогам и зданиям для авто-коллизий в Godot 4",
        default=True,
    )

    # Export
    export_glb_path: StringProperty(
        name="Путь экспорта .glb",
        subtype="FILE_PATH",
        default="//unikr_geoforge_map.glb",
    )
    last_status: StringProperty(name="Статус", default="Готов к генерации")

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
