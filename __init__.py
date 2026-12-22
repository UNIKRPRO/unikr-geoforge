# Copyright (c) 2026 Kazantsev Vladimir (Russia) <unikr_1c@mail.ru>
# All Rights Reserved. Modification, adaptation, or creation of derivative works
# without the prior written consent of the author is strictly prohibited.
# See LICENSE file for full terms.

"""UNIKR GeoForge — Accurate Real-World 3D City Generator for Blender & Godot 4."""

bl_info = {
    "name": "UNIKR GeoForge",
    "author": "Kazantsev Vladimir (Russia) <unikr_1c@mail.ru>",
    "version": (1, 1, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar (N) > UNIKR GeoForge",
    "description": "Generate accurate, game-ready 3D copies of real-world locations (OSM + satellite) for Godot 4",
    "category": "Import-Export",
}

try:
    import bpy
    from .ui.properties import RWGSceneProperties
    from .ui.operators import (
        RWG_OT_ClearCity,
        RWG_OT_ExportGodot,
        RWG_OT_GenerateCity,
        RWG_OT_PasteCoords,
    )
    from .ui.panels import RWG_PT_MainPanel

    _CLASSES = (
        RWGSceneProperties,
        RWG_OT_PasteCoords,
        RWG_OT_GenerateCity,
        RWG_OT_ClearCity,
        RWG_OT_ExportGodot,
        RWG_PT_MainPanel,
    )
except ImportError:
    bpy = None
    _CLASSES = ()


def register():
    if bpy is None:
        return
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.unikr_geoforge = bpy.props.PointerProperty(type=RWGSceneProperties)


def unregister():
    if bpy is None:
        return
    if hasattr(bpy.types.Scene, "unikr_geoforge"):
        del bpy.types.Scene.unikr_geoforge
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
