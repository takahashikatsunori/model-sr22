"""
Step 5: Concrete Airport Apron Environment, Physical Sky Lighting,
Color Management, Cycles Render Config, and 5 Reference-Matched Cameras.
"""

import importlib
import math
import os
import sys
import bpy
import bmesh
from mathutils import Vector, Matrix

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

af = importlib.import_module("01_airframe")
matmod = importlib.import_module("03_materials_livery")
get_or_create_collection = af.get_or_create_collection
clear_collection = af.clear_collection
make_principled_mat = matmod.make_principled_mat


def build_apron_environment():
    col = get_or_create_collection("Environment_Apron")
    clear_collection(col)

    # 1. Concrete Airport Apron Ground Plane (440 m x 440 m at z = 0.000)
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=16, y_segments=16, size=220.0)
    m_ground = bpy.data.meshes.new("Apron_Ground_Mesh")
    bm.to_mesh(m_ground)
    bm.free()
    o_ground = bpy.data.objects.new("Apron_Ground", m_ground)
    o_ground.location = (0.0, 0.0, 0.0)
    col.objects.link(o_ground)

    mat_c, bsdf_c, cn, cl, _ = make_principled_mat("Mat_Airport_Concrete", roughness=0.72)
    tc = cn.new("ShaderNodeTexCoord")
    tc.location = (-1000, 0)

    brick = cn.new("ShaderNodeTexBrick")
    brick.location = (-700, 220)
    brick.inputs["Scale"].default_value = 0.25
    brick.inputs["Mortar Size"].default_value = 0.008
    brick.inputs["Mortar Smooth"].default_value = 0.25
    brick.inputs["Color1"].default_value = (0.34, 0.345, 0.34, 1.0)
    brick.inputs["Color2"].default_value = (0.39, 0.395, 0.39, 1.0)
    brick.inputs["Mortar"].default_value = (0.14, 0.145, 0.15, 1.0)
    brick.offset = 0.0
    brick.squash = 1.0
    cl.new(tc.outputs["Object"], brick.inputs["Vector"])

    noise = cn.new("ShaderNodeTexNoise")
    noise.location = (-700, -140)
    noise.inputs["Scale"].default_value = 4.5
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.65
    cl.new(tc.outputs["Object"], noise.inputs["Vector"])

    mix_col = cn.new("ShaderNodeMix")
    mix_col.data_type = 'RGBA'
    mix_col.blend_type = 'MULTIPLY'
    mix_col.inputs["Factor"].default_value = 0.28
    mix_col.location = (-360, 140)
    a_sock = mix_col.inputs[6] if len(mix_col.inputs) > 6 else mix_col.inputs.get("A")
    b_sock = mix_col.inputs[7] if len(mix_col.inputs) > 7 else mix_col.inputs.get("B")
    cl.new(brick.outputs["Color"], a_sock)
    cl.new(noise.outputs["Color"], b_sock)
    out_sock = mix_col.outputs[2] if len(mix_col.outputs) > 2 else mix_col.outputs.get("Result")
    cl.new(out_sock, bsdf_c.inputs["Base Color"])

    ramp_r = cn.new("ShaderNodeValToRGB")
    ramp_r.location = (-360, -140)
    ramp_r.color_ramp.elements[0].position = 0.25
    ramp_r.color_ramp.elements[0].color = (0.58, 0.58, 0.58, 1.0)
    ramp_r.color_ramp.elements[1].position = 0.80
    ramp_r.color_ramp.elements[1].color = (0.86, 0.86, 0.86, 1.0)
    cl.new(noise.outputs["Fac"], ramp_r.inputs["Fac"])
    cl.new(ramp_r.outputs["Color"], bsdf_c.inputs["Roughness"])

    bump = cn.new("ShaderNodeBump")
    bump.location = (-160, -280)
    bump.inputs["Strength"].default_value = 0.18
    bump.inputs["Distance"].default_value = 0.008
    cl.new(brick.outputs["Fac"], bump.inputs["Height"])
    cl.new(bump.outputs["Normal"], bsdf_c.inputs["Normal"])

    o_ground.data.materials.append(mat_c)

    # 2. Painted Yellow Apron Lead-In Line & Nose-Wheel Stop T-Bar (at y = -2.86 under nose wheel!)
    mat_yel, _, _, _, _ = make_principled_mat("Mat_Apron_Yellow_Paint", base_color=(0.76, 0.48, 0.02, 1.0), roughness=0.58)
    mat_blk, _, _, _, _ = make_principled_mat("Mat_Apron_Black_Border", base_color=(0.04, 0.04, 0.045, 1.0), roughness=0.68)

    def add_apron_strip(name, cx, cy, w, l, z, mat):
        bm_s = bmesh.new()
        bmesh.ops.create_grid(
            bm_s, x_segments=1, y_segments=1, size=0.5,
            matrix=Matrix.Translation((cx, cy, z)) @ Matrix.Diagonal((w, l, 1.0, 1.0))
        )
        m_s = bpy.data.meshes.new(name + "_Mesh")
        bm_s.to_mesh(m_s)
        bm_s.free()
        o_s = bpy.data.objects.new(name, m_s)
        o_s.data.materials.append(mat)
        col.objects.link(o_s)

    add_apron_strip("Apron_LeadLine_Border", 0.0, -3.5, 0.24, 26.0, 0.0008, mat_blk)
    add_apron_strip("Apron_LeadLine_Yellow", 0.0, -3.5, 0.14, 26.0, 0.0014, mat_yel)
    add_apron_strip("Apron_StopBar_Border", 0.0, -2.86, 1.70, 0.24, 0.0009, mat_blk)
    add_apron_strip("Apron_StopBar_Yellow", 0.0, -2.86, 1.60, 0.14, 0.0015, mat_yel)


def setup_world_and_lights():
    scene = bpy.context.scene
    col = get_or_create_collection("Environment_Apron")

    if scene.world is None:
        scene.world = bpy.data.worlds.new("Miyazaki_Sky_World")
    world = scene.world
    world.node_tree.nodes.clear()
    wn = world.node_tree.nodes
    wl = world.node_tree.links

    w_out = wn.new("ShaderNodeOutputWorld")
    w_out.location = (350, 0)
    bg = wn.new("ShaderNodeBackground")
    bg.location = (120, 0)
    bg.inputs["Strength"].default_value = 0.145

    sky = wn.new("ShaderNodeTexSky")
    sky.location = (-200, 0)
    sky_items = [i.identifier for i in bpy.types.ShaderNodeTexSky.bl_rna.properties["sky_type"].enum_items]
    for pref in ("MULTIPLE_SCATTERING", "SINGLE_SCATTERING", "HOSEK_WILKIE", "PREETHAM"):
        if pref in sky_items:
            sky.sky_type = pref
            break
    if hasattr(sky, "sun_disc"):
        sky.sun_disc = True
    if hasattr(sky, "sun_size"):
        sky.sun_size = math.radians(0.65)
    if hasattr(sky, "sun_intensity"):
        sky.sun_intensity = 0.52
    if hasattr(sky, "sun_elevation"):
        sky.sun_elevation = math.radians(24.0)
    if hasattr(sky, "sun_rotation"):
        sky.sun_rotation = math.radians(242.0)
    if hasattr(sky, "air_density"):
        sky.air_density = 1.25
    if hasattr(sky, "dust_density"):
        sky.dust_density = 0.55
    if hasattr(sky, "ozone_density"):
        sky.ozone_density = 3.4

    wl.new(sky.outputs["Color"], bg.inputs["Color"])
    wl.new(bg.outputs["Background"], w_out.inputs["Surface"])

    # Soft cool sky fill Area Light from Port side so shadowed side & wheel pants stay nicely sculpted
    lt_data = bpy.data.lights.new("Sky_Fill_Area", type='AREA')
    lt_data.energy = 180.0
    lt_data.color = (0.78, 0.87, 1.0)
    lt_data.size = 11.0
    lt_obj = bpy.data.objects.new("Sky_Fill_Area", lt_data)
    lt_obj.location = (8.5, -3.5, 4.2)
    direction = Vector((0.0, 0.0, 1.1)) - lt_obj.location
    lt_obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    col.objects.link(lt_obj)


def setup_render_and_cameras():
    scene = bpy.context.scene
    col = get_or_create_collection("Environment_Apron")

    try:
        scene.render.engine = 'CYCLES'
    except TypeError as e:
        print("Render engine notice:", e)

    if scene.render.engine == 'CYCLES':
        scene.cycles.device = 'CPU'
        scene.cycles.samples = 48
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.025
        scene.cycles.use_denoising = True
        try:
            scene.cycles.denoiser = 'OPENIMAGEDENOISE'
        except Exception:
            pass
        scene.cycles.max_bounces = 6
        scene.cycles.diffuse_bounces = 3
        scene.cycles.glossy_bounces = 4
        scene.cycles.transmission_bounces = 6
        scene.cycles.transparent_max_bounces = 6

    try:
        scene.view_settings.view_transform = 'AgX'
    except TypeError as e:
        print("View transform notice:", e)
    for lk in ("AgX - Medium High Contrast", "AgX - Base Contrast", "None"):
        try:
            scene.view_settings.look = lk
            print("Using color look:", lk)
            break
        except TypeError:
            continue
    scene.view_settings.exposure = 0.00

    def make_cam(name, loc, target_loc, lens_mm, dof_fstop=None):
        tgt = bpy.data.objects.new(name + "_Target", None)
        tgt.location = target_loc
        col.objects.link(tgt)

        cam_data = bpy.data.cameras.new(name)
        cam_data.lens = lens_mm
        cam_data.clip_start = 0.05
        cam_data.clip_end = 500.0
        if dof_fstop:
            cam_data.dof.use_dof = True
            cam_data.dof.focus_object = tgt
            cam_data.dof.aperture_fstop = dof_fstop

        cam_obj = bpy.data.objects.new(name, cam_data)
        cam_obj.location = loc
        con = cam_obj.constraints.new(type='TRACK_TO')
        con.target = tgt
        con.track_axis = 'TRACK_NEGATIVE_Z'
        con.up_axis = 'UP_Y'
        col.objects.link(cam_obj)
        return cam_obj

    # 5 Reference-Matched Cameras (generous margin around both wingtips)
    hero_cam = make_cam("Hero_Camera", (-9.4, -10.8, 2.05), (0.0, 0.20, 1.15), 42.0, dof_fstop=8.0)
    make_cam("Profile_Left_Camera", (22.0, 0.25, 1.35), (0.0, 0.25, 1.35), 95.0)
    make_cam("Profile_Right_Camera", (-22.0, 0.25, 1.35), (0.0, 0.25, 1.35), 95.0)
    make_cam("Rear_Left_Camera", (8.6, 8.0, 1.50), (0.0, 0.45, 1.25), 46.0)
    make_cam("Belly_Front_Camera", (6.6, -7.2, 0.36), (-0.2, -0.50, 1.05), 40.0)

    scene.camera = hero_cam
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'


def main():
    build_apron_environment()
    setup_world_and_lights()
    setup_render_and_cameras()
    print("STEP5_COMPLETE: engine=", bpy.context.scene.render.engine, "camera=", bpy.context.scene.camera.name)


if __name__ == "__main__":
    main()
