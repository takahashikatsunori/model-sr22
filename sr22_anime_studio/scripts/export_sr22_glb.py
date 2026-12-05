"""
Non-destructive Blender -> GLB exporter for Cirrus SR22 (JA71MA) 2D Anime Studio.
Bakes DATA_TRANSFER normals, bakes procedural prop-blade stripes & clean glTF glass,
adds clean Propeller & Flap animation pivots, exports GLB, and reloads untouched .blend.
"""

import math
import os
import struct
import zlib
import numpy as np
import bpy
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
STUDIO_DIR = os.path.dirname(SCRIPT_DIR)
ASSETS_DIR = os.path.join(STUDIO_DIR, "assets")
REPO_DIR = os.path.dirname(STUDIO_DIR)
BLEND_PATH = os.path.join(REPO_DIR, "cirrus_sr22_catc", "cirrus_sr22_ja71ma.blend")
GLB_PATH = os.path.join(ASSETS_DIR, "sr22_ja71ma.glb")
PROP_TEX_PATH = os.path.join(ASSETS_DIR, "prop_blade_tex.png")


def save_rgba_png(filepath, rgba_u8):
    h, w, c = rgba_u8.shape
    assert c == 4
    raw_rows = b"".join(b"\x00" + rgba_u8[y].tobytes() for y in range(h))
    compressed = zlib.compress(raw_rows, level=6)

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "wb") as f:
        f.write(png)


def make_prop_blade_texture():
    """Bake crisp radial propeller blade stripe texture (black + double white tip stripes)."""
    w, h = 64, 512
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[:, :, 3] = 255
    # Row 0 = top (v = 1.0, blade tip), Row h-1 = bottom (v = 0.0, hub root)
    v_1d = np.linspace(1.0, 0.0, h)[:, None]
    is_white = ((v_1d >= 0.860) & (v_1d <= 0.895)) | ((v_1d >= 0.920) & (v_1d <= 0.955))
    rgba[:, :, 0] = np.where(is_white, 236, 28)
    rgba[:, :, 1] = np.where(is_white, 238, 29)
    rgba[:, :, 2] = np.where(is_white, 242, 32)
    save_rgba_png(PROP_TEX_PATH, rgba)
    return PROP_TEX_PATH


def set_bsdf_input(bsdf, names, value):
    for n in names:
        sock = bsdf.inputs.get(n)
        if sock is not None:
            sock.default_value = value
            return sock
    return None


def bake_modifiers_preserving_normals(obj_names):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for name in obj_names:
        obj = bpy.data.objects.get(name)
        if obj is None or obj.type != 'MESH' or not obj.modifiers:
            continue
        eval_obj = obj.evaluated_get(depsgraph)
        baked_mesh = bpy.data.meshes.new_from_object(eval_obj)
        baked_mesh.name = obj.data.name + "_Baked"
        old_mesh = obj.data
        obj.modifiers.clear()
        obj.data = baked_mesh
        if old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)
        print(f"  Baked modifiers on {name}: verts={len(baked_mesh.vertices)}, polys={len(baked_mesh.polygons)}")


def convert_materials_for_gltf():
    # 1. Bake Prop Blade Texture & assign UVs + standard Image Texture
    prop_tex = make_prop_blade_texture()
    img_prop = bpy.data.images.load(prop_tex, check_existing=False)
    img_prop.colorspace_settings.name = "sRGB"

    for idx in (1, 2, 3):
        bobj = bpy.data.objects.get(f"SR22_Prop_Blade_{idx}")
        if bobj and bobj.type == 'MESH':
            mesh = bobj.data
            if not mesh.uv_layers:
                mesh.uv_layers.new(name="UVMap")
            uv_layer = mesh.uv_layers.active.data
            verts = mesh.vertices
            for poly in mesh.polygons:
                for li in poly.loop_indices:
                    co = verts[mesh.loops[li].vertex_index].co
                    v_coord = max(0.0, min(1.0, co.z))
                    uv_layer[li].uv = (0.5, v_coord)
            mesh.update()

    mat_pr = bpy.data.materials.get("Mat_Prop_Blade")
    if mat_pr and mat_pr.use_nodes:
        nodes = mat_pr.node_tree.nodes
        links = mat_pr.node_tree.links
        nodes.clear()
        out = nodes.new("ShaderNodeOutputMaterial")
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = img_prop
        tex.extension = 'EXTEND'
        tc = nodes.new("ShaderNodeTexCoord")
        links.new(tc.outputs["UV"], tex.inputs["Vector"])
        links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        set_bsdf_input(bsdf, ["Roughness"], 0.25)
        set_bsdf_input(bsdf, ["Coat Weight", "Clearcoat"], 0.40)
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # 2. Convert Glazing Materials to clean single-Principled Alpha BSDF for glTF BLEND
    for mname, alpha_val, col in (
        ("Mat_Canopy_Glass_Front", 0.48, (0.04, 0.08, 0.14, 1.0)),
        ("Mat_Canopy_Glass_Rear", 0.74, (0.02, 0.04, 0.08, 1.0)),
    ):
        mat = bpy.data.materials.get(mname)
        if mat and mat.use_nodes:
            nodes = mat.node_tree.nodes
            links = mat.node_tree.links
            nodes.clear()
            out = nodes.new("ShaderNodeOutputMaterial")
            bsdf = nodes.new("ShaderNodeBsdfPrincipled")
            set_bsdf_input(bsdf, ["Base Color"], col)
            set_bsdf_input(bsdf, ["Roughness"], 0.04)
            set_bsdf_input(bsdf, ["IOR"], 1.49)
            set_bsdf_input(bsdf, ["Alpha"], alpha_val)
            links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
            if hasattr(mat, "blend_method"):
                try:
                    mat.blend_method = 'BLEND'
                except Exception:
                    pass
            if hasattr(mat, "surface_render_method"):
                try:
                    mat.surface_render_method = 'BLENDED'
                except Exception:
                    pass

    # 3. Clean scalar roughness on Mat_White_Paint (remove procedural Noise)
    mat_w = bpy.data.materials.get("Mat_White_Paint")
    if mat_w and mat_w.use_nodes:
        bsdf_w = next((n for n in mat_w.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf_w:
            r_sock = bsdf_w.inputs.get("Roughness")
            if r_sock:
                for lk in list(r_sock.links):
                    mat_w.node_tree.links.remove(lk)
                r_sock.default_value = 0.14


def reparent_preserving_world(child, new_parent):
    world_mat = child.matrix_world.copy()
    child.parent = new_parent
    child.matrix_parent_inverse = new_parent.matrix_world.inverted()
    child.matrix_world = world_mat


def setup_animation_pivots():
    root = bpy.data.objects.get("Cirrus_SR22_JA71MA_Root")
    col_prop = bpy.data.collections.get("SR22_Propulsion")
    col_air = bpy.data.collections.get("SR22_Airframe")

    # Propeller Pivot at hub (0.0, -3.41, 1.30)
    prop_pivot = bpy.data.objects.new("SR22_Propeller_Pivot", None)
    prop_pivot.location = (0.0, -3.41, 1.300)
    if col_prop:
        col_prop.objects.link(prop_pivot)
    else:
        bpy.context.scene.collection.objects.link(prop_pivot)
    prop_pivot.parent = root
    bpy.context.view_layer.update()

    for pname in ("SR22_Spinner", "SR22_Prop_Blade_1", "SR22_Prop_Blade_2", "SR22_Prop_Blade_3"):
        obj = bpy.data.objects.get(pname)
        if obj:
            reparent_preserving_world(obj, prop_pivot)

    # Flap Pivots aligned with 5.5 deg wing dihedral
    for side, tag in ((1.0, "Left"), (-1.0, "Right")):
        fp = bpy.data.objects.new(f"SR22_Flap_Pivot_{tag}", None)
        fp.location = (side * 1.88, -0.25, 0.91)
        fp.rotation_euler = (0.0, math.radians(-side * 5.5), 0.0)
        if col_air:
            col_air.objects.link(fp)
        else:
            bpy.context.scene.collection.objects.link(fp)
        fp.parent = root
        bpy.context.view_layer.update()

        flap = bpy.data.objects.get(f"SR22_Flap_{tag}")
        if flap:
            reparent_preserving_world(flap, fp)

    return prop_pivot


def _get_override_ctx():
    wm = bpy.context.window_manager
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                reg = next((r for r in area.regions if r.type == 'WINDOW'), None)
                return {"window": win, "screen": win.screen, "area": area, "region": reg}
        if win.screen.areas:
            return {"window": win, "screen": win.screen, "area": win.screen.areas[0]}
    return {}


def main():
    os.makedirs(ASSETS_DIR, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=BLEND_PATH)

    # 1. Bake DATA_TRANSFER & Solidify modifiers while SR22_Fuselage_Master is present
    bake_modifiers_preserving_normals([
        "SR22_Fuselage",
        "SR22_Windshield",
        "SR22_DoorWindow_Left", "SR22_DoorWindow_Right",
        "SR22_RearWindow_Left", "SR22_RearWindow_Right",
        "SR22_Window_Trim",
        "SR22_Exhaust_Left", "SR22_Exhaust_Right",
    ])

    # 2. Convert procedural Blender shader trees into glTF-native materials
    convert_materials_for_gltf()

    # 3. Create Propeller & Flap Pivots
    setup_animation_pivots()

    # 4. Select ONLY Root + Pivots + Visible Aircraft Meshes
    override = _get_override_ctx()
    with bpy.context.temp_override(**override):
        bpy.ops.object.select_all(action='DESELECT')
        root = bpy.data.objects.get("Cirrus_SR22_JA71MA_Root")
        if root:
            root.select_set(True)
            bpy.context.view_layer.objects.active = root

        for p_name in ("SR22_Propeller_Pivot", "SR22_Flap_Pivot_Left", "SR22_Flap_Pivot_Right"):
            o = bpy.data.objects.get(p_name)
            if o:
                o.select_set(True)

        aircraft_cols = (
            "SR22_Airframe",
            "SR22_Propulsion",
            "SR22_Landing_Gear",
            "SR22_Glazing_And_Doors",
            "SR22_Cockpit_Interior",
            "SR22_Details_And_Antennas",
            "SR22_Livery_Markings",
        )
        selected_count = 0
        for cname in aircraft_cols:
            col = bpy.data.collections.get(cname)
            if not col:
                continue
            for o in col.objects:
                if o.name == "SR22_Fuselage_Master" or o.hide_viewport:
                    o.select_set(False)
                    continue
                o.select_set(True)
                selected_count += 1

        print(f"Exporting {selected_count} aircraft objects to {GLB_PATH}...")
        bpy.ops.export_scene.gltf(
            filepath=GLB_PATH,
            export_format='GLB',
            use_selection=True,
            export_apply=True,
            export_yup=True,
            export_normals=True,
            export_materials='EXPORT',
            export_lights=False,
            export_cameras=False,
        )
    print(f"GLB_EXPORT_SUCCESS: {os.path.getsize(GLB_PATH)} bytes")

    # 5. Non-destructive restore of original untouched Cycles .blend
    bpy.ops.wm.open_mainfile(filepath=BLEND_PATH)
    print("RESTORED_ORIGINAL_BLEND:", BLEND_PATH)


if __name__ == "__main__":
    main()
