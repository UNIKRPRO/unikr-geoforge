"""Blender 3D Viewport N-panel for UNIKR GeoForge."""

import bpy


class RWG_PT_MainPanel(bpy.types.Panel):
    bl_label = "UNIKR GeoForge"
    bl_idname = "UNIKR_GF_PT_main_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "UNIKR GeoForge"

    def draw(self, context):
        layout = self.layout
        props = context.scene.unikr_geoforge

        # 1. Map Area & Coordinates
        box = layout.box()
        box.label(text="1. Map Area (Coordinates)", icon="WORLD")
        row = box.row(align=True)
        row.operator("unikr_gf.paste_coords", icon="PASTEDOWN")
        box.prop(props, "paste_radius_m")

        col = box.column(align=True)
        col.prop(props, "bbox_north")
        row = col.row(align=True)
        row.prop(props, "bbox_west")
        row.prop(props, "bbox_east")
        col.prop(props, "bbox_south")

        # 2. Satellite & Data Sources
        box = layout.box()
        box.label(text="2. Satellite & Data", icon="IMAGE_DATA")
        box.prop(props, "use_satellite")
        if props.use_satellite:
            box.prop(props, "satellite_source", text="Source")
            if props.satellite_source == "CUSTOM_URL":
                box.prop(props, "satellite_custom_url")
            elif props.satellite_source == "LOCAL_FILE":
                box.prop(props, "satellite_local_path")
            else:
                box.prop(props, "satellite_zoom")
            box.prop(props, "extract_roof_colors_from_satellite")
            box.prop(props, "bake_flat_roof_ortho")
            box.prop(props, "detect_trees_from_satellite")
        box.prop(props, "use_terrain")
        box.prop(props, "use_overture_heights")
        if props.use_overture_heights:
            box.prop(props, "overture_geojson_path")
        box.prop(props, "local_osm_path")

        # 3. 3D Scene Layers
        box = layout.box()
        box.label(text="3. 3D Layers (First-Person)", icon="MOD_BUILD")
        grid = box.grid_flow(columns=2, align=True)
        grid.prop(props, "build_roads")
        grid.prop(props, "build_sidewalks")
        grid.prop(props, "build_plazas")
        grid.prop(props, "build_railways")
        grid.prop(props, "build_water")
        grid.prop(props, "build_buildings")
        grid.prop(props, "build_trees")

        box.prop(props, "curb_height")
        if props.build_trees:
            box.prop(props, "tree_min_spacing")
        box.prop(props, "godot_collision_suffix")

        # 4. Actions
        col = layout.column(align=True)
        col.scale_y = 1.4
        col.operator("unikr_gf.generate_city", icon="PLAY")

        row = layout.row(align=True)
        row.operator("unikr_gf.clear_city", icon="TRASH")

        # 5. Godot 4 Export
        box = layout.box()
        box.label(text="4. Export to Godot 4", icon="EXPORT")
        box.prop(props, "export_glb_path", text="")
        row = box.row()
        row.scale_y = 1.25
        row.operator("unikr_gf.export_godot", icon="MESH_CUBE")

        # Status & Author footer
        if props.last_status:
            sbox = layout.box()
            sbox.label(text=props.last_status, icon="INFO")

        footer = layout.column(align=True)
        footer.scale_y = 0.75
        footer.label(text="© 2026 Kazantsev Vladimir (Russia)")
        footer.label(text="unikr_1c@mail.ru")
