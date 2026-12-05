"""
Step 4: PBR Materials, 4K CATC Vermilion-Red/White Two-Tone Livery Texture,
Speed-Shoe Wheel Pant Livery, Panel Bump Map, and Vector-Sharp BVH-Projected
Markings (JA71MA, 71, CATC Winged Emblem) for Cirrus SR22 (JA71MA).
"""

import importlib
import math
import os
import sys
import numpy as np
import bpy
import bmesh
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJ_DIR = os.path.dirname(SCRIPT_DIR)
TEX_DIR = os.path.join(PROJ_DIR, "textures")
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

af = importlib.import_module("01_airframe")
mod2 = importlib.import_module("02_propulsion_gear_cockpit")
save_rgba_png = mod2.save_rgba_png
get_or_create_collection = af.get_or_create_collection
clear_collection = af.clear_collection
link_to_root = af.link_to_root
set_smooth_mesh = af.set_smooth_mesh

# Side-projection UV bounding box covering entire fuselage + vertical stabilizer + rudder
UV_Y_MIN = -3.40
UV_Y_MAX = 4.28
UV_Z_MIN = 0.58
UV_Z_MAX = 2.78


# ---------------------------------------------------------------------------
# 1. GENERATE 4K FUSELAGE/TAIL LIVERY, PANEL BUMP, & WHEEL PANT LIVERY
# ---------------------------------------------------------------------------

def generate_livery_and_bump_textures():
    w, h = 4096, 2048
    y_1d = np.linspace(UV_Y_MIN, UV_Y_MAX, w)[None, :]   # (1, W)
    z_1d = np.linspace(UV_Z_MAX, UV_Z_MIN, h)[:, None]   # (H, 1)

    # Calibrated CATC Vermilion Red-on-top / Gloss White-on-bottom dividing curve z_red_edge(y)
    knots_y = np.array([-3.40, -3.00, -2.60, -2.15, -1.40, -0.85, -0.30, 0.25, 0.80, 1.45, 2.30, 3.10, 4.28])
    knots_z = np.array([ 1.17,  1.15,  1.13,  1.09,  1.075, 1.12,  1.25, 1.41, 1.465, 1.41, 1.36, 1.34, 1.325])

    y_dense = np.linspace(UV_Y_MIN, UV_Y_MAX, 1024)
    z_raw = np.interp(y_dense, knots_y, knots_z)
    kernel = np.hanning(35)
    kernel /= kernel.sum()
    z_pad = np.pad(z_raw, 17, mode='edge')
    z_smooth_dense = np.convolve(z_pad, kernel, mode='valid')
    z_red_edge = np.interp(y_1d, y_dense, z_smooth_dense)  # (1, W)

    dz = z_1d - z_red_edge  # positive = above curve (RED zone), negative = below curve (WHITE zone)

    aa = 0.0032
    def smooth_mask(val, edge):
        t = np.clip((val - edge) / aa + 0.5, 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)

    # AgX-calibrated vivid CATC Vermilion Red-Orange & Gloss Pure White (richly saturated in sunlight!)
    col_red = np.array([168.0, 12.0, 6.0])
    col_white = np.array([238.0, 240.0, 243.0])
    col_black = np.array([16.0, 18.0, 22.0])
    col_charcoal = np.array([65.0, 70.0, 78.0])

    # Layer stack from z_red_edge downward:
    #   dz >= 0.000                     -> CATC Vermilion Red
    #   -0.005 <= dz < 0.000            -> 5 mm crisp white hairline gap
    #   -0.010 <= dz < -0.005           -> 5 mm crisp red hairline
    #   -0.016 <= dz < -0.010           -> 6 mm crisp white gap
    #   -(0.016 + w_blk) <= dz < -0.016 -> Jet Black main stripe (flares smoothly across S-curve)
    w_black = 0.014 + 0.020 * np.exp(-((y_1d - 0.10) / 0.52) ** 2)

    # Secondary tapered dark-charcoal swoop ribbon underneath main black stripe (Y = -0.75..+1.05)
    t_sw = np.clip((y_1d - (-0.75)) / (1.05 - (-0.75)), 0.0, 1.0)
    env_sw = np.sin(np.pi * t_sw) ** 1.25
    dz_sw_top = -0.016 - w_black - 0.022 * env_sw
    dz_sw_bot = dz_sw_top - 0.014 * env_sw

    m_red_top = smooth_mask(dz, 0.0)
    m_red_hair = smooth_mask(dz, -0.010) * (1.0 - smooth_mask(dz, -0.005))
    m_blk_main = smooth_mask(dz, -0.016 - w_black) * (1.0 - smooth_mask(dz, -0.016))
    m_char_sw = smooth_mask(dz, dz_sw_bot) * (1.0 - smooth_mask(dz, dz_sw_top)) * (env_sw > 0.03)

    rgb = np.broadcast_to(col_white[None, None, :], (h, w, 3)).astype(np.float32).copy()
    rgb = rgb * (1.0 - m_red_top[:, :, None]) + col_red[None, None, :] * m_red_top[:, :, None]
    rgb = rgb * (1.0 - m_red_hair[:, :, None]) + col_red[None, None, :] * m_red_hair[:, :, None]
    rgb = rgb * (1.0 - m_blk_main[:, :, None]) + col_black[None, None, :] * m_blk_main[:, :, None]
    rgb = rgb * (1.0 - m_char_sw[:, :, None]) + col_charcoal[None, None, :] * m_char_sw[:, :, None]

    # Subtle panel seams (recessed in bump + subtle 7% albedo groove; NO baggage door on shared texture)
    bump = np.full((h, w), 215.0, dtype=np.float32)

    def add_seam_y(y0, z_lo, z_hi, width_m=0.0040, depth=95.0):
        mask = (np.abs(y_1d - y0) <= width_m) & (z_1d >= z_lo) & (z_1d <= z_hi)
        bump[mask] = np.minimum(bump[mask], 215.0 - depth)
        rgb[mask] *= 0.92

    def add_seam_z(z0, y_lo, y_hi, width_m=0.0038, depth=90.0):
        mask = (np.abs(z_1d - z0) <= width_m) & (y_1d >= y_lo) & (y_1d <= y_hi)
        bump[mask] = np.minimum(bump[mask], 215.0 - depth)
        rgb[mask] *= 0.92

    # Firewall seam, cowling split & subtle Camloc fastener dots
    add_seam_y(-2.12, 0.66, 1.65, width_m=0.0042, depth=105.0)
    add_seam_z(1.28, -3.30, -2.12, width_m=0.0035, depth=90.0)
    for cy in (-3.05, -2.85, -2.62, -2.40, -2.20):
        d2 = (y_1d - cy) ** 2 + (z_1d - 1.298) ** 2
        dot_m = d2 <= (0.007 ** 2)
        bump[dot_m] = np.minimum(bump[dot_m], 165.0)
        rgb[dot_m] *= 0.88

    # Gullwing door shutlines
    add_seam_y(-1.42, 0.98, 1.98, width_m=0.0042, depth=110.0)
    add_seam_y(-0.48, 0.98, 1.98, width_m=0.0042, depth=110.0)
    add_seam_z(0.98, -1.42, -0.48, width_m=0.0040, depth=100.0)

    # Vertical stabilizer top tip cap seam & static port dot
    add_seam_z(2.57, 3.44, 4.20, width_m=0.0038, depth=95.0)
    sp_m = ((y_1d - 1.05) ** 2 + (z_1d - 1.31) ** 2) <= (0.011 ** 2)
    bump[sp_m] = 140.0
    rgb[sp_m] *= 0.72

    rgba_liv = np.zeros((h, w, 4), dtype=np.uint8)
    rgba_liv[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    rgba_liv[:, :, 3] = 255

    rgba_bmp = np.zeros((h, w, 4), dtype=np.uint8)
    b_u8 = np.clip(bump, 0, 255).astype(np.uint8)
    rgba_bmp[:, :, 0] = b_u8
    rgba_bmp[:, :, 1] = b_u8
    rgba_bmp[:, :, 2] = b_u8
    rgba_bmp[:, :, 3] = 255

    liv_path = os.path.join(TEX_DIR, "sr22_ja71ma_livery.png")
    bmp_path = os.path.join(TEX_DIR, "sr22_panel_bump.png")
    save_rgba_png(liv_path, rgba_liv)
    save_rgba_png(bmp_path, rgba_bmp)

    # --- Wheel Pant Livery (1024 x 512) matching speed-shoe normalized UVs ---
    wp_w, wp_h = 1024, 512
    u_1d = np.linspace(0.0, 1.0, wp_w)[None, :]
    v_1d = np.linspace(1.0, 0.0, wp_h)[:, None]

    wp_ku = np.array([0.00, 0.18, 0.36, 0.58, 0.80, 1.00])
    wp_kv = np.array([0.12, 0.22, 0.28, 0.26, 0.22, 0.18])
    v_curve = np.interp(u_1d, wp_ku, wp_kv)
    dv = v_1d - v_curve

    wp_aa = 0.006
    def wp_mask(val, edge):
        t = np.clip((val - edge) / wp_aa + 0.5, 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)

    m_wp_red = 1.0 - wp_mask(dv, 0.0)
    m_wp_blk = wp_mask(dv, 0.014) * (1.0 - wp_mask(dv, 0.032))

    wp_rgb = np.broadcast_to(col_white[None, None, :], (wp_h, wp_w, 3)).astype(np.float32).copy()
    wp_rgb = wp_rgb * (1.0 - m_wp_red[:, :, None]) + col_red[None, None, :] * m_wp_red[:, :, None]
    wp_rgb = wp_rgb * (1.0 - m_wp_blk[:, :, None]) + col_black[None, None, :] * m_wp_blk[:, :, None]

    rgba_wp = np.zeros((wp_h, wp_w, 4), dtype=np.uint8)
    rgba_wp[:, :, :3] = np.clip(wp_rgb, 0, 255).astype(np.uint8)
    rgba_wp[:, :, 3] = 255
    wp_path = os.path.join(TEX_DIR, "sr22_wheelpant_livery.png")
    save_rgba_png(wp_path, rgba_wp)

    return liv_path, bmp_path, wp_path


def assign_side_projection_uv(obj):
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_layer = mesh.uv_layers.active.data
    verts = mesh.vertices
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            v = verts[mesh.loops[li].vertex_index].co
            u = (v.y - UV_Y_MIN) / (UV_Y_MAX - UV_Y_MIN)
            v_coord = (v.z - UV_Z_MIN) / (UV_Z_MAX - UV_Z_MIN)
            uv_layer[li].uv = (u, v_coord)
    mesh.update()


# ---------------------------------------------------------------------------
# 2. PBR MATERIAL HELPERS (Blender 5.3 Safe: Lookup by node.type)
# ---------------------------------------------------------------------------

def set_bsdf_input(bsdf, names, value):
    for n in names:
        sock = bsdf.inputs.get(n)
        if sock is not None:
            sock.default_value = value
            return sock
    return None


def make_principled_mat(name, base_color=(0.8, 0.8, 0.8, 1.0), metallic=0.0, roughness=0.3,
                        coat=0.0, coat_roughness=0.04, emission_color=None, emission_strength=0.0):
    if name in bpy.data.materials:
        mat = bpy.data.materials[name]
    else:
        mat = bpy.data.materials.new(name)
    mat.node_tree.nodes.clear()
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (350, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    set_bsdf_input(bsdf, ["Base Color"], base_color)
    set_bsdf_input(bsdf, ["Metallic"], metallic)
    set_bsdf_input(bsdf, ["Roughness"], roughness)
    set_bsdf_input(bsdf, ["Coat Weight", "Clearcoat"], coat)
    set_bsdf_input(bsdf, ["Coat Roughness", "Clearcoat Roughness"], coat_roughness)
    if emission_color is not None:
        set_bsdf_input(bsdf, ["Emission Color", "Emission"], emission_color)
        set_bsdf_input(bsdf, ["Emission Strength"], emission_strength)
    return mat, bsdf, nodes, links, out


def load_image_fresh(path, colorspace="sRGB"):
    name = os.path.basename(path)
    if name in bpy.data.images:
        bpy.data.images.remove(bpy.data.images[name])
    img = bpy.data.images.load(path)
    img.colorspace_settings.name = colorspace
    return img


def build_all_materials(liv_path, bmp_path, wp_path):
    mats = {}

    # 1. Mat_SR22_Livery (4K Livery + Panel Bump + High-Gloss Clearcoat)
    mat_liv, bsdf_liv, nodes, links, _ = make_principled_mat(
        "Mat_SR22_Livery", roughness=0.14, coat=0.78, coat_roughness=0.04
    )
    img_liv = load_image_fresh(liv_path, "sRGB")
    img_bmp = load_image_fresh(bmp_path, "Non-Color")

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-700, 0)
    tex_liv = nodes.new("ShaderNodeTexImage")
    tex_liv.image = img_liv
    tex_liv.extension = 'EXTEND'
    tex_liv.location = (-400, 200)
    links.new(tex_coord.outputs["UV"], tex_liv.inputs["Vector"])
    links.new(tex_liv.outputs["Color"], bsdf_liv.inputs["Base Color"])

    tex_bmp = nodes.new("ShaderNodeTexImage")
    tex_bmp.image = img_bmp
    tex_bmp.extension = 'EXTEND'
    tex_bmp.location = (-400, -150)
    links.new(tex_coord.outputs["UV"], tex_bmp.inputs["Vector"])

    bump_node = nodes.new("ShaderNodeBump")
    bump_node.location = (-150, -150)
    bump_node.inputs["Strength"].default_value = 0.20
    bump_node.inputs["Distance"].default_value = 0.002
    links.new(tex_bmp.outputs["Color"], bump_node.inputs["Height"])
    links.new(bump_node.outputs["Normal"], bsdf_liv.inputs["Normal"])
    mats["livery"] = mat_liv

    # 2. Mat_White_Paint (Wings, Wingtips, Flaps, Ailerons, Brackets, HStab, Struts, Steps, Roof Antennas)
    mat_w, bsdf_w, wn, wl, _ = make_principled_mat(
        "Mat_White_Paint", base_color=(0.86, 0.875, 0.895, 1.0),
        roughness=0.12, coat=0.92, coat_roughness=0.03
    )
    noise_w = wn.new("ShaderNodeTexNoise")
    noise_w.inputs["Scale"].default_value = 25.0
    noise_w.location = (-450, -180)
    ramp_w = wn.new("ShaderNodeValToRGB")
    ramp_w.location = (-220, -180)
    ramp_w.color_ramp.elements[0].position = 0.2
    ramp_w.color_ramp.elements[0].color = (0.10, 0.10, 0.10, 1.0)
    ramp_w.color_ramp.elements[1].position = 0.8
    ramp_w.color_ramp.elements[1].color = (0.15, 0.15, 0.15, 1.0)
    wl.new(noise_w.outputs["Fac"], ramp_w.inputs["Fac"])
    wl.new(ramp_w.outputs["Color"], bsdf_w.inputs["Roughness"])
    mats["white"] = mat_w

    # 3. Mat_Red_Paint (Matches sRGB(168, 12, 6) -> Rudder Trim Tab & Nose Wheel Hub)
    mats["red"] = make_principled_mat(
        "Mat_Red_Paint", base_color=(0.38, 0.003, 0.001, 1.0),
        roughness=0.14, coat=0.78, coat_roughness=0.04
    )[0]

    # 4. Mat_WheelPant_TwoTone (Image-mapped to speed-shoe normalized UVs)
    mat_wp, bsdf_wp, wpn, wpl, _ = make_principled_mat(
        "Mat_WheelPant_TwoTone", roughness=0.12, coat=0.90, coat_roughness=0.035
    )
    img_wp = load_image_fresh(wp_path, "sRGB")
    tc_wp = wpn.new("ShaderNodeTexCoord")
    tc_wp.location = (-600, 100)
    tex_wp = wpn.new("ShaderNodeTexImage")
    tex_wp.image = img_wp
    tex_wp.extension = 'EXTEND'
    tex_wp.location = (-320, 100)
    wpl.new(tc_wp.outputs["UV"], tex_wp.inputs["Vector"])
    wpl.new(tex_wp.outputs["Color"], bsdf_wp.inputs["Base Color"])
    mats["wheel_pant"] = mat_wp

    # 5. Mat_Spinner_Black (Gloss jet black ogive spinner)
    mats["spinner_black"] = make_principled_mat(
        "Mat_Spinner_Black", base_color=(0.015, 0.016, 0.018, 1.0),
        roughness=0.14, coat=0.88, coat_roughness=0.04
    )[0]

    # 6. Mat_Prop_Blade (Satin black with TWO crisp WHITE tip stripes — NO red!)
    mat_pr, bsdf_pr, prn, prl, _ = make_principled_mat(
        "Mat_Prop_Blade", roughness=0.25, coat=0.45, coat_roughness=0.12
    )
    tc_pr = prn.new("ShaderNodeTexCoord")
    tc_pr.location = (-780, 100)
    sep_pr = prn.new("ShaderNodeSeparateXYZ")
    sep_pr.location = (-580, 100)
    mr_pr = prn.new("ShaderNodeMapRange")
    mr_pr.inputs["From Min"].default_value = 0.0
    mr_pr.inputs["From Max"].default_value = 1.0
    mr_pr.location = (-380, 100)
    ramp_pr = prn.new("ShaderNodeValToRGB")
    ramp_pr.location = (-160, 100)
    ramp_pr.color_ramp.interpolation = 'CONSTANT'
    e0 = ramp_pr.color_ramp.elements[0]
    e0.position = 0.0
    e0.color = (0.025, 0.026, 0.030, 1.0)
    e1 = ramp_pr.color_ramp.elements[1]
    e1.position = 0.860
    e1.color = (0.88, 0.89, 0.91, 1.0)
    e2 = ramp_pr.color_ramp.elements.new(0.895)
    e2.color = (0.025, 0.026, 0.030, 1.0)
    e3 = ramp_pr.color_ramp.elements.new(0.920)
    e3.color = (0.88, 0.89, 0.91, 1.0)
    e4 = ramp_pr.color_ramp.elements.new(0.955)
    e4.color = (0.025, 0.026, 0.030, 1.0)
    prl.new(tc_pr.outputs["Object"], sep_pr.inputs["Vector"])
    prl.new(sep_pr.outputs["Z"], mr_pr.inputs["Value"])
    prl.new(mr_pr.outputs["Result"], ramp_pr.inputs["Fac"])
    prl.new(ramp_pr.outputs["Color"], bsdf_pr.inputs["Base Color"])
    mats["prop_blade"] = mat_pr

    # 7. Smoked Reflective Glazing (Front/Doors vs Darker Rear Privacy Tint)
    def make_glass_mat(name, alpha_val, tint_rgb):
        mg, bg, gn, gl, g_out = make_principled_mat(
            name, base_color=tint_rgb, roughness=0.015, coat=1.0, coat_roughness=0.01
        )
        set_bsdf_input(bg, ["IOR"], 1.49)
        set_bsdf_input(bg, ["Alpha"], alpha_val)
        set_bsdf_input(bg, ["Specular IOR Level", "Specular"], 0.95)
        lp = gn.new("ShaderNodeLightPath")
        lp.location = (-200, 260)
        transp = gn.new("ShaderNodeBsdfTransparent")
        transp.inputs["Color"].default_value = (0.88, 0.92, 0.96, 1.0)
        transp.location = (0, 240)
        mix_sh = gn.new("ShaderNodeMixShader")
        mix_sh.location = (260, 100)
        gl.new(lp.outputs["Is Shadow Ray"], mix_sh.inputs["Fac"])
        gl.new(bg.outputs["BSDF"], mix_sh.inputs[1])
        gl.new(transp.outputs["BSDF"], mix_sh.inputs[2])
        gl.new(mix_sh.outputs["Shader"], g_out.inputs["Surface"])
        if hasattr(mg, "surface_render_method"):
            try:
                mg.surface_render_method = 'BLENDED'
            except Exception:
                pass
        return mg

    mats["glass_front"] = make_glass_mat("Mat_Canopy_Glass_Front", 0.52, (0.035, 0.048, 0.065, 1.0))
    mats["glass_rear"] = make_glass_mat("Mat_Canopy_Glass_Rear", 0.78, (0.018, 0.025, 0.035, 1.0))

    # 8. Trim, Metals, Rubber, Interior, & Decals
    mats["window_trim"] = make_principled_mat("Mat_Window_Trim", base_color=(0.012, 0.013, 0.015, 1.0), roughness=0.08, coat=0.85)[0]
    mats["chrome"] = make_principled_mat("Mat_Chrome", base_color=(0.86, 0.87, 0.89, 1.0), metallic=1.0, roughness=0.06)[0]
    mats["stainless"] = make_principled_mat("Mat_Stainless_Exhaust", base_color=(0.60, 0.56, 0.52, 1.0), metallic=1.0, roughness=0.28)[0]
    mats["tire"] = make_principled_mat("Mat_Rubber_Tire", base_color=(0.032, 0.033, 0.036, 1.0), roughness=0.82)[0]
    mats["seal"] = make_principled_mat("Mat_Window_Seal", base_color=(0.028, 0.030, 0.034, 1.0), roughness=0.55)[0]
    mats["intake_dark"] = make_principled_mat("Mat_Cowling_Intake_Dark", base_color=(0.018, 0.020, 0.024, 1.0), metallic=0.25, roughness=0.60)[0]
    mats["wing_walk"] = make_principled_mat("Mat_WingWalk", base_color=(0.035, 0.036, 0.040, 1.0), roughness=0.92)[0]
    mats["leather"] = make_principled_mat("Mat_Dark_Leather", base_color=(0.045, 0.045, 0.048, 1.0), roughness=0.55)[0]
    mats["cockpit_matte"] = make_principled_mat("Mat_Cockpit_Matte", base_color=(0.028, 0.030, 0.034, 1.0), roughness=0.72)[0]
    mats["decal_black"] = make_principled_mat("Mat_Decal_Black", base_color=(0.016, 0.018, 0.022, 1.0), roughness=0.14, coat=0.85)[0]
    mats["decal_white"] = make_principled_mat("Mat_Decal_White", base_color=(0.90, 0.91, 0.93, 1.0), roughness=0.12, coat=0.88)[0]
    mats["panel_line"] = make_principled_mat("Mat_Panel_Line", base_color=(0.24, 0.25, 0.27, 1.0), roughness=0.35)[0]

    # 9. CATC Winged Tail Emblem Material (RGBA Texture with Alpha)
    emb_path = os.path.join(TEX_DIR, "catc_tail_emblem.png")
    mat_emb, bsdf_emb, en, el, _ = make_principled_mat(
        "Mat_CATC_Emblem", roughness=0.12, coat=0.90, coat_roughness=0.03
    )
    img_emb = load_image_fresh(emb_path, "sRGB")
    tc_e = en.new("ShaderNodeTexCoord")
    tc_e.location = (-550, 0)
    tex_e = en.new("ShaderNodeTexImage")
    tex_e.image = img_emb
    tex_e.extension = 'CLIP'
    tex_e.location = (-300, 0)
    el.new(tc_e.outputs["UV"], tex_e.inputs["Vector"])
    el.new(tex_e.outputs["Color"], bsdf_emb.inputs["Base Color"])
    alpha_sock = bsdf_emb.inputs.get("Alpha")
    if alpha_sock is not None:
        el.new(tex_e.outputs["Alpha"], alpha_sock)
    if hasattr(mat_emb, "surface_render_method"):
        try:
            mat_emb.surface_render_method = 'BLENDED'
        except Exception:
            pass
    mats["catc_emblem"] = mat_emb

    # 10. Navigation & Landing Lights (realistic daylight glass/LEDs without neon bloom)
    mats["led_red"] = make_principled_mat("Mat_LED_Red", base_color=(0.55, 0.015, 0.015, 1), roughness=0.06, coat=0.9, emission_color=(0.8, 0.03, 0.02, 1), emission_strength=0.6)[0]
    mats["led_green"] = make_principled_mat("Mat_LED_Green", base_color=(0.015, 0.45, 0.14, 1), roughness=0.06, coat=0.9, emission_color=(0.03, 0.8, 0.22, 1), emission_strength=0.6)[0]
    mats["led_white"] = make_principled_mat("Mat_LED_White", base_color=(0.90, 0.92, 0.96, 1), roughness=0.05, coat=0.9, emission_color=(0.95, 0.97, 1.0, 1), emission_strength=1.4)[0]

    return mats


def set_single_mat(obj_name, mat):
    obj = bpy.data.objects.get(obj_name)
    if obj is None:
        return
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def assign_materials_to_aircraft(mats):
    # Fuselage: preserve slot mapping (0 -> Mat_SR22_Livery, 2 -> Mat_Cowling_Intake_Dark!)
    fus = bpy.data.objects.get("SR22_Fuselage")
    if fus is not None:
        old_indices = [p.material_index for p in fus.data.polygons]
        assign_side_projection_uv(fus)
        fus.data.materials.clear()
        fus.data.materials.append(mats["livery"])
        fus.data.materials.append(mats["intake_dark"])
        for p, old_i in zip(fus.data.polygons, old_indices):
            p.material_index = 1 if old_i == 2 else 0

    for name in ("SR22_VStab", "SR22_Rudder", "SR22_CAPS_Hatch"):
        obj = bpy.data.objects.get(name)
        if obj:
            assign_side_projection_uv(obj)
            set_single_mat(name, mats["livery"])

    ci = bpy.data.objects.get("SR22_Cowling_Intakes")
    if ci:
        assign_side_projection_uv(ci)
        ci.data.materials.clear()
        ci.data.materials.append(mats["livery"])
        ci.data.materials.append(mats["intake_dark"])
        for p in ci.data.polygons:
            p.material_index = 1 if p.center.y > -3.245 else 0

    for name in ("SR22_Chin_Scoop_Liner", "SR22_Cowling_SideVents", "SR22_Cowling_Baffles"):
        set_single_mat(name, mats["intake_dark"])

    # Pure White Surfaces (including pure white wingtips & white roof COM rod!)
    for name in (
        "SR22_Wing_Left", "SR22_Wing_Right",
        "SR22_Flap_Left", "SR22_Flap_Right",
        "SR22_Aileron_Left", "SR22_Aileron_Right",
        "SR22_FlapBracket_1_Left", "SR22_FlapBracket_2_Left", "SR22_FlapBracket_3_Left", "SR22_AilBracket_1_Left",
        "SR22_FlapBracket_1_Right", "SR22_FlapBracket_2_Right", "SR22_FlapBracket_3_Right", "SR22_AilBracket_1_Right",
        "SR22_Wingtip_Left", "SR22_Wingtip_Right",
        "SR22_WingFillet_Left", "SR22_WingFillet_Right",
        "SR22_HStab", "SR22_Elevator_Left", "SR22_Elevator_Right", "SR22_Elevator_TrimTab",
        "SR22_MainStrut_Left", "SR22_MainStrut_Right", "SR22_NoseStrut",
        "SR22_Step_Left", "SR22_Step_Right",
        "SR22_GPS_Antenna", "SR22_Roof_Rod_Antenna", "SR22_Belly_COM2_Blade",
    ):
        set_single_mat(name, mats["white"])

    # Solid CATC Red parts (Rudder Trim Tab & Nose Wheel Hub)
    set_single_mat("SR22_Rudder_TrimTab", mats["red"])
    set_single_mat("SR22_NoseWheel_Hub", mats["red"])

    # Speed-Shoe Wheel Fairings (White/Black/Red Livery)
    for name in ("SR22_NoseFairing", "SR22_MainFairing_Left", "SR22_MainFairing_Right"):
        set_single_mat(name, mats["wheel_pant"])

    # Propulsion
    set_single_mat("SR22_Spinner", mats["spinner_black"])
    for idx in (1, 2, 3):
        set_single_mat(f"SR22_Prop_Blade_{idx}", mats["prop_blade"])
    set_single_mat("SR22_Exhaust_Left", mats["stainless"])
    set_single_mat("SR22_Exhaust_Right", mats["stainless"])

    # Tires, Main Hubs, Brakes, Tail Tie-Down
    for name in ("SR22_NoseWheel", "SR22_MainWheel_Left", "SR22_MainWheel_Right"):
        set_single_mat(name, mats["tire"])
    for name in ("SR22_MainWheel_Left_Hub", "SR22_MainWheel_Right_Hub", "SR22_Tail_TieDown"):
        set_single_mat(name, mats["chrome"])
    for name in ("SR22_MainBrake_Left", "SR22_MainBrake_Right"):
        set_single_mat(name, mats["stainless"])

    # Smoked Glazing, Flush Ceramic Window Trim, Door Handles
    for name in ("SR22_Windshield", "SR22_DoorWindow_Left", "SR22_DoorWindow_Right"):
        set_single_mat(name, mats["glass_front"])
    for name in ("SR22_RearWindow_Left", "SR22_RearWindow_Right"):
        set_single_mat(name, mats["glass_rear"])
    set_single_mat("SR22_Window_Trim", mats["window_trim"])
    set_single_mat("SR22_DoorHandle_Left", mats["chrome"])
    set_single_mat("SR22_DoorHandle_Right", mats["chrome"])

    # Simple Dark Cabin Interior
    set_single_mat("SR22_Cabin_Interior_Tub", mats["cockpit_matte"])
    set_single_mat("SR22_Glareshield", mats["cockpit_matte"])
    for name in ("SR22_Seat_Pilot", "SR22_Seat_Copilot", "SR22_Seat_Rear_Left", "SR22_Seat_Rear_Right"):
        set_single_mat(name, mats["leather"])

    # Exterior Micro-Details & Lights
    set_single_mat("SR22_WingWalk_Left", mats["wing_walk"])
    set_single_mat("SR22_WingWalk_Right", mats["wing_walk"])
    set_single_mat("SR22_FuelCap_Left", mats["chrome"])
    set_single_mat("SR22_FuelCap_Right", mats["chrome"])
    set_single_mat("SR22_Pitot_Tube", mats["chrome"])
    for name in ("SR22_VOR_Whiskers", "SR22_Belly_Wire_Antenna", "SR22_Static_Wicks"):
        set_single_mat(name, mats["seal"])
    set_single_mat("SR22_NavLight_Port_Red", mats["led_red"])
    set_single_mat("SR22_NavLight_Starboard_Green", mats["led_green"])
    set_single_mat("SR22_WingtipLED_Left", mats["led_white"])
    set_single_mat("SR22_WingtipLED_Right", mats["led_white"])
    set_single_mat("SR22_TailLight_White", mats["led_white"])
    set_single_mat("SR22_Chin_LandingLight", mats["led_white"])


# ---------------------------------------------------------------------------
# 3. VECTOR-SHARP BVH-PROJECTED MARKINGS (JA71MA, 71, CATC EMBLEM)
# ---------------------------------------------------------------------------

def project_mesh_onto_target(obj_decal, target_obj, ray_dir, offset=0.0032, subdivide_max_len=0.014):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    bvh = BVHTree.FromObject(target_obj, depsgraph)

    bm = bmesh.new()
    bm.from_mesh(obj_decal.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    mw = obj_decal.matrix_world
    for _ in range(5):
        long_edges = [
            e for e in bm.edges
            if ((mw @ e.verts[0].co) - (mw @ e.verts[1].co)).length > subdivide_max_len
        ]
        if not long_edges:
            break
        bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=1, use_grid_fill=True)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])

    bm.verts.ensure_lookup_table()
    inv_mw = mw.inverted()
    ray_dir_n = Vector(ray_dir).normalized()
    tgt_mw = target_obj.matrix_world
    tgt_inv = tgt_mw.inverted()
    ray_dir_loc = (tgt_inv.to_3x3() @ ray_dir_n).normalized()

    for v in bm.verts:
        w_co = mw @ v.co
        w_origin = w_co - ray_dir_n * 0.40
        loc_origin = tgt_inv @ w_origin
        hit_loc, hit_norm, _, _ = bvh.ray_cast(loc_origin, ray_dir_loc, 1.2)
        if hit_loc is None:
            hit_loc, hit_norm, _, _ = bvh.find_nearest(tgt_inv @ w_co)
        if hit_loc is not None:
            w_hit = tgt_mw @ hit_loc
            w_norm = (tgt_mw.to_3x3().inverted().transposed() @ hit_norm).normalized()
            if w_norm.dot(ray_dir_n) > 0:
                w_norm = -w_norm
            v.co = inv_mw @ (w_hit + w_norm * offset)

    # Orient open-sheet decal normals strictly outward toward viewer (opposite ray_dir)
    bm.faces.ensure_lookup_table()
    mw3 = mw.to_3x3()
    for f in bm.faces:
        f.normal_update()
        if (mw3 @ f.normal).dot(ray_dir_n) > 0:
            f.normal_flip()

    bm.to_mesh(obj_decal.data)
    bm.free()
    obj_decal.data.update()


def create_projected_text(name, text_str, font_path, size, location, rotation_euler,
                          target_obj, ray_dir, mat, col, offset=0.0015,
                          space_char=1.04, x_condense=1.0):
    curve_data = bpy.data.curves.new(name=name + "_Curve", type='FONT')
    curve_data.body = text_str
    curve_data.size = size
    curve_data.align_x = 'CENTER'
    curve_data.align_y = 'CENTER'
    curve_data.space_character = space_char
    curve_data.resolution_u = 8
    curve_data.fill_mode = 'FRONT'
    if os.path.exists(font_path):
        curve_data.font = bpy.data.fonts.load(font_path, check_existing=True)

    font_obj = bpy.data.objects.new(name + "_TmpFont", curve_data)
    font_obj.location = location
    font_obj.rotation_euler = rotation_euler
    bpy.context.scene.collection.objects.link(font_obj)

    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = font_obj.evaluated_get(depsgraph)
    mesh = bpy.data.meshes.new_from_object(eval_obj)
    bpy.data.objects.remove(font_obj, do_unlink=True)
    bpy.data.curves.remove(curve_data)

    if abs(x_condense - 1.0) > 1e-4:
        for v in mesh.vertices:
            v.co.x *= x_condense
        mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler = rotation_euler
    link_to_root(obj, col)
    bpy.context.view_layer.update()

    project_mesh_onto_target(obj, target_obj, ray_dir=ray_dir, offset=offset)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


def create_projected_catc_emblem(name, side, y_c, z_c, width_m, height_m, target_obj, mat, col):
    """Project CATC winged tail emblem onto vertical stabilizer (non-mirrored UVs on both sides)."""
    ray_dir = (-1.0, 0.0, 0.0) if side > 0 else (1.0, 0.0, 0.0)
    rot = (math.pi * 0.5, 0.0, math.pi * 0.5) if side > 0 else (math.pi * 0.5, 0.0, -math.pi * 0.5)
    x_pos = side * 0.30

    bm = bmesh.new()
    nx, ny = 16, 8
    hw = 0.5 * width_m
    hh = 0.5 * height_m
    grid = []
    for iy in range(ny + 1):
        row = []
        for ix in range(nx + 1):
            row.append(bm.verts.new((-hw + width_m * ix / nx, -hh + height_m * iy / ny, 0.0)))
        grid.append(row)
    uv_layer = bm.loops.layers.uv.verify()
    for iy in range(ny):
        for ix in range(nx):
            f = bm.faces.new((grid[iy][ix], grid[iy][ix + 1], grid[iy + 1][ix + 1], grid[iy + 1][ix]))
            uvs = [
                (ix / float(nx), iy / float(ny)),
                ((ix + 1) / float(nx), iy / float(ny)),
                ((ix + 1) / float(nx), (iy + 1) / float(ny)),
                (ix / float(nx), (iy + 1) / float(ny)),
            ]
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv

    m = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(m)
    bm.free()
    obj = bpy.data.objects.new(name, m)
    obj.location = (x_pos, y_c, z_c)
    obj.rotation_euler = rot
    link_to_root(obj, col)
    bpy.context.view_layer.update()

    project_mesh_onto_target(obj, target_obj, ray_dir=ray_dir, offset=0.0018, subdivide_max_len=0.025)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


def create_projected_baggage_door_outline(target_obj, mat, col):
    """Port (+X) side ONLY subtle rounded-rectangle baggage door seam behind rear window."""
    bm = bmesh.new()
    corners = [(0.18, 0.85), (0.82, 0.85), (0.82, 1.38), (0.18, 1.38)]
    pts = af.rounded_poly_2d(corners, [0.04, 0.04, 0.04, 0.04], segs_per_corner=6)
    pts_in = af._offset_poly_2d(pts, -0.0035)
    n = len(pts)
    v_out = [bm.verts.new((0.75, y, z)) for y, z in pts]
    v_in = [bm.verts.new((0.75, y, z)) for y, z in pts_in]
    for i in range(n):
        inext = (i + 1) % n
        bm.faces.new((v_out[i], v_out[inext], v_in[inext], v_in[i]))
    m = bpy.data.meshes.new("Decal_BaggageDoor_Port_Mesh")
    bm.to_mesh(m)
    bm.free()
    obj = bpy.data.objects.new("Decal_BaggageDoor_Port", m)
    link_to_root(obj, col)
    bpy.context.view_layer.update()
    project_mesh_onto_target(obj, target_obj, ray_dir=(-1.0, 0.0, 0.0), offset=0.0012, subdivide_max_len=0.03)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


def create_projected_cirrus_badge(name, side, y_c, z_c, target_obj, mats, col):
    """Tiny square Cirrus placard badge on forward red fuselage cheek (Y=-1.78, Z=1.42)."""
    ray_dir = (-1.0, 0.0, 0.0) if side > 0 else (1.0, 0.0, 0.0)
    rot = (math.pi * 0.5, 0.0, math.pi * 0.5) if side > 0 else (math.pi * 0.5, 0.0, -math.pi * 0.5)
    x_pos = side * 0.80

    for suffix, s_h, off, mat in (("Border", 0.042, 0.0012, mats["decal_black"]), ("Inner", 0.034, 0.0018, mats["decal_white"])):
        bm = bmesh.new()
        h = 0.5 * s_h
        bm.faces.new((bm.verts.new((-h, -h, 0)), bm.verts.new((h, -h, 0)), bm.verts.new((h, h, 0)), bm.verts.new((-h, h, 0))))
        m = bpy.data.meshes.new(name + f"_{suffix}_Mesh")
        bm.to_mesh(m)
        bm.free()
        obj = bpy.data.objects.new(name + f"_{suffix}", m)
        obj.location = (x_pos, y_c, z_c)
        obj.rotation_euler = rot
        link_to_root(obj, col)
        bpy.context.view_layer.update()
        project_mesh_onto_target(obj, target_obj, ray_dir=ray_dir, offset=off, subdivide_max_len=0.02)
        obj.data.materials.append(mat)


def build_markings(mats):
    col = get_or_create_collection("SR22_Livery_Markings")
    clear_collection(col)

    fus = bpy.data.objects["SR22_Fuselage_Master"]  # Project onto smooth uncut Master skin!
    vstab = bpy.data.objects["SR22_VStab"]
    wing_r = bpy.data.objects["SR22_Wing_Right"]
    wing_l = bpy.data.objects["SR22_Wing_Left"]

    font_bold = r"C:\Windows\Fonts\arialbd.ttf"

    # 1. Fuselage & Vertical Tail Port (+X) and Starboard (-X) Markings
    for side, tag in ((1.0, "Port"), (-1.0, "Starboard")):
        ray_dir = (-1.0, 0.0, 0.0) if side > 0 else (1.0, 0.0, 0.0)
        rot = (math.pi * 0.5, 0.0, math.pi * 0.5) if side > 0 else (math.pi * 0.5, 0.0, -math.pi * 0.5)
        x_start = side * 0.80

        # Huge bold condensed black JA71MA across white tailcone (cap-height ~ 0.35 m)
        create_projected_text(
            f"Decal_JA71MA_{tag}", "JA71MA", font_bold, 0.68,
            (x_start, 1.76, 1.14), rot, fus, ray_dir, mats["decal_black"], col,
            offset=0.0032, space_char=1.03, x_condense=0.78
        )

        # Small bold black "71" on white lower cowling (cap-height ~ 0.12 m)
        create_projected_text(
            f"Decal_NoseNum71_{tag}", "71", font_bold, 0.23,
            (x_start, -2.38, 0.96), rot, fus, ray_dir, mats["decal_black"], col,
            offset=0.0032, space_char=1.03, x_condense=0.80
        )

        # Tiny Cirrus forward cheek placard badge
        create_projected_cirrus_badge(f"Decal_Placard_{tag}", side, -1.78, 1.42, fus, mats, col)

        # White "71" near top of red vertical stabilizer (cap-height ~ 0.15 m)
        create_projected_text(
            f"Decal_TailNum71_{tag}", "71", font_bold, 0.29,
            (side * 0.30, 3.66, 2.46), rot, vstab, ray_dir, mats["decal_white"], col,
            offset=0.0032, space_char=1.02, x_condense=0.80
        )

        # CATC Winged Emblem on mid vertical stabilizer
        create_projected_catc_emblem(
            f"Decal_CATC_Emblem_{tag}", side, y_c=3.48, z_c=2.10,
            width_m=0.42, height_m=0.162, target_obj=vstab, mat=mats["catc_emblem"], col=col
        )

    # Port (+X) side ONLY subtle baggage door outline
    create_projected_baggage_door_outline(fus, mats["panel_line"], col)

    # 2. Upper Starboard (-X) Wing Registration JA71MA (J inboard -> A outboard, tops toward nose -Y)
    create_projected_text(
        "Decal_JA71MA_WingTop_Starboard", "JA71MA", font_bold, 0.80,
        (-3.00, -0.56, 1.65), (0.0, 0.0, math.pi),
        wing_r, (0.0, 0.0, -1.0), mats["decal_black"], col,
        offset=0.0034, space_char=1.05, x_condense=0.80
    )

    # 3. Lower Port (+X) Wing Registration JA71MA (readable from ground with tops toward nose -Y)
    create_projected_text(
        "Decal_JA71MA_WingBottom_Port", "JA71MA", font_bold, 0.80,
        (3.00, -0.56, 0.45), (math.pi, 0.0, 0.0),
        wing_l, (0.0, 0.0, 1.0), mats["decal_black"], col,
        offset=0.0034, space_char=1.05, x_condense=0.80
    )


def main():
    liv_path, bmp_path, wp_path = generate_livery_and_bump_textures()
    mats = build_all_materials(liv_path, bmp_path, wp_path)
    assign_materials_to_aircraft(mats)
    build_markings(mats)

    col_m = get_or_create_collection("SR22_Livery_Markings")
    print(f"STEP4_COMPLETE: {len(mats)} materials, {len(col_m.objects)} projected markings")


if __name__ == "__main__":
    main()
