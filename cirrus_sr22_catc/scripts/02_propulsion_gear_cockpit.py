"""
Step 3: Propulsion, Forward-Raked Landing Gear & Speed-Shoe Wheel Fairings,
Flush Smoked Glazing + Ceramic Trim, Simple Dark Cabin Shell (No Avionics),
and Exact Antennas / Details for Cirrus SR22 (JA71MA).
"""

import importlib
import math
import os
import sys
import zlib
import struct
import bpy
import bmesh
from mathutils import Vector, Matrix

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJ_DIR = os.path.dirname(SCRIPT_DIR)
TEX_DIR = os.path.join(PROJ_DIR, "textures")
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

af = importlib.import_module("01_airframe")
get_or_create_collection = af.get_or_create_collection
clear_collection = af.clear_collection
link_to_root = af.link_to_root
set_smooth_mesh = af.set_smooth_mesh
lerp = af.lerp
smoothstep = af.smoothstep


def save_rgba_png(filepath, rgba_u8):
    """Write an HxWx4 uint8 numpy array to a PNG file using pure stdlib zlib."""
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


def make_bmesh_cylinder_path(bm, pts, radii, n_seg=14, cap_ends=True):
    """Loft a smooth circular tube along a 3D point list."""
    rings = []
    n_pts = len(pts)
    for i, (p, r) in enumerate(zip(pts, radii)):
        if i == 0:
            tangent = (pts[1] - pts[0]).normalized()
        elif i == n_pts - 1:
            tangent = (pts[-1] - pts[-2]).normalized()
        else:
            tangent = (pts[i + 1] - pts[i - 1]).normalized()
        up = Vector((0, 0, 1)) if abs(tangent.z) < 0.92 else Vector((1, 0, 0))
        u = tangent.cross(up).normalized()
        v = tangent.cross(u).normalized()
        ring = []
        for k in range(n_seg):
            ang = 2.0 * math.pi * k / n_seg
            ring.append(bm.verts.new(p + (u * math.cos(ang) + v * math.sin(ang)) * r))
        rings.append(ring)
    for i in range(n_pts - 1):
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            bm.faces.new((rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]))
    if cap_ends:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])


# ---------------------------------------------------------------------------
# 1. PROPULSION: GLOSS BLACK OGIVE SPINNER, 3-BLADE HARTZELL PROP, BAFFLES, EXHAUSTS
# ---------------------------------------------------------------------------

def build_propulsion():
    col = get_or_create_collection("SR22_Propulsion")
    clear_collection(col)

    hub_z = 1.300

    # A. Sleek Pointed Ogive Spinner (Y = -3.30 backplate to Y = -3.72 tip, R = 0.190)
    bm = bmesh.new()
    n_y = 28
    n_seg = 48
    rings = []
    for iy in range(n_y):
        t = iy / float(n_y)
        y = lerp(-3.30, -3.715, t)
        r = 0.190 * ((1.0 - t ** 1.35) ** 0.65)
        ring = []
        for k in range(n_seg):
            ang = 2.0 * math.pi * k / n_seg
            ring.append(bm.verts.new((r * math.cos(ang), y, hub_z + r * math.sin(ang))))
        rings.append(ring)
    for i in range(len(rings) - 1):
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            bm.faces.new((rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]))
    tip_v = bm.verts.new((0.0, -3.720, hub_z))
    for k in range(n_seg):
        kn = (k + 1) % n_seg
        bm.faces.new((rings[-1][k], rings[-1][kn], tip_v))
    back_c = bm.verts.new((0.0, -3.295, hub_z))
    for k in range(n_seg):
        kn = (k + 1) % n_seg
        bm.faces.new((back_c, rings[0][kn], rings[0][k]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m_sp = bpy.data.meshes.new("SR22_Spinner_Mesh")
    bm.to_mesh(m_sp)
    bm.free()
    set_smooth_mesh(m_sp)
    link_to_root(bpy.data.objects.new("SR22_Spinner", m_sp), col)

    # B. 3-Blade Hartzell Scimitar Propeller (R = 0.99 m, parked at 10, 130, 250 deg)
    pts_prop = af.naca4_loop(0.015, 0.40, 0.12, n_half=16)
    blade_angles = [10.0, 130.0, 250.0]
    for idx, ang_deg in enumerate(blade_angles, 1):
        bm_b = bmesh.new()
        n_r = 22
        b_rings = []
        for ir in range(n_r + 1):
            tr = ir / float(n_r)
            rad = lerp(0.11, 0.99, tr)
            if tr < 0.12:
                chord = lerp(0.065, 0.112, tr / 0.12)
                thick_scale = lerp(1.0, 0.35, tr / 0.12)
                pitch = math.radians(40.0)
                sweep_x = 0.0
            else:
                t_eff = (tr - 0.12) / 0.88
                chord = 0.172 * math.sin(math.pi * (0.18 + 0.78 * t_eff)) ** 0.65
                if tr > 0.92:
                    chord *= math.sqrt(max(0.08, 1.0 - ((tr - 0.92) / 0.08) ** 2))
                thick_scale = lerp(0.28, 0.055, t_eff ** 0.8) / 0.12
                pitch = math.radians(lerp(38.0, 15.0, t_eff))
                sweep_x = 0.030 * math.sin(math.pi * t_eff) - 0.042 * (t_eff ** 2.5)

            ring = []
            for s, zn in pts_prop:
                cy = (s - 0.35) * chord
                cx = zn * chord * thick_scale
                ry = cy * math.sin(pitch) + cx * math.cos(pitch)
                rx = cy * math.cos(pitch) - cx * math.sin(pitch) + sweep_x
                ring.append(bm_b.verts.new((rx, ry, rad)))
            b_rings.append(ring)

        n_bp = len(b_rings[0])
        for i in range(n_r):
            for j in range(n_bp):
                jn = (j + 1) % n_bp
                bm_b.faces.new((b_rings[i][j], b_rings[i][jn], b_rings[i + 1][jn], b_rings[i + 1][j]))
        bm_b.faces.new(list(reversed(b_rings[0])))
        bm_b.faces.new(b_rings[-1])

        bmesh.ops.recalc_face_normals(bm_b, faces=bm_b.faces)
        m_b = bpy.data.meshes.new(f"SR22_Prop_Blade_{idx}_Mesh")
        bm_b.to_mesh(m_b)
        bm_b.free()
        set_smooth_mesh(m_b)

        o_b = bpy.data.objects.new(f"SR22_Prop_Blade_{idx}", m_b)
        o_b.location = (0.0, -3.41, hub_z)
        o_b.rotation_euler = (0.0, math.radians(ang_deg), 0.0)
        link_to_root(o_b, col)

    # C. Engine Cooling Louver Baffles inside Nostril Ducts & Chin Oil Cooler Grille
    bm_baf = bmesh.new()
    for side in (-1.0, 1.0):
        cx = side * 0.240
        cz = 1.325
        for slat in range(-2, 3):
            sz = cz + slat * 0.011
            v0 = bm_baf.verts.new((cx - 0.036, -3.19, sz - 0.002))
            v1 = bm_baf.verts.new((cx + 0.036, -3.19, sz - 0.002))
            v2 = bm_baf.verts.new((cx + 0.036, -3.15, sz + 0.004))
            v3 = bm_baf.verts.new((cx - 0.036, -3.15, sz + 0.004))
            bm_baf.faces.new((v0, v1, v2, v3))
    # Chin oil cooler vertical baffle grid
    for gx in (-0.045, -0.022, 0.0, 0.022, 0.045):
        v0 = bm_baf.verts.new((gx - 0.002, -3.02, 1.005))
        v1 = bm_baf.verts.new((gx + 0.002, -3.02, 1.005))
        v2 = bm_baf.verts.new((gx + 0.002, -2.99, 1.055))
        v3 = bm_baf.verts.new((gx - 0.002, -2.99, 1.055))
        bm_baf.faces.new((v0, v1, v2, v3))
    bmesh.ops.recalc_face_normals(bm_baf, faces=bm_baf.faces)
    m_baf = bpy.data.meshes.new("SR22_Cowling_Baffles_Mesh")
    bm_baf.to_mesh(m_baf)
    bm_baf.free()
    link_to_root(bpy.data.objects.new("SR22_Cowling_Baffles", m_baf), col)

    # D. Twin Stainless Exhaust Pipes emerging downward-aft behind nose strut exit
    for side, tag in ((1.0, "Left"), (-1.0, "Right")):
        bm_ex = bmesh.new()
        pts = [
            Vector((side * 0.120, -2.26, 0.72)),
            Vector((side * 0.128, -2.14, 0.63)),
            Vector((side * 0.135, -2.01, 0.56)),
        ]
        make_bmesh_cylinder_path(bm_ex, pts, [0.022, 0.022, 0.022], n_seg=18, cap_ends=False)
        bmesh.ops.recalc_face_normals(bm_ex, faces=bm_ex.faces)
        m_ex = bpy.data.meshes.new(f"SR22_Exhaust_{tag}_Mesh")
        bm_ex.to_mesh(m_ex)
        bm_ex.free()
        set_smooth_mesh(m_ex)
        o_ex = bpy.data.objects.new(f"SR22_Exhaust_{tag}", m_ex)
        solid = o_ex.modifiers.new("Solidify", "SOLIDIFY")
        solid.thickness = 0.003
        link_to_root(o_ex, col)


# ---------------------------------------------------------------------------
# 2. LANDING GEAR, CIRRUS SPEED-SHOE WHEEL FAIRINGS, & CANTILEVER STEPS
# ---------------------------------------------------------------------------

def build_wheel_tire(name, center, radius, width, n_radial=40, n_prof=16, col=None):
    bm = bmesh.new()
    cx, cy, cz = center
    r_rim = radius * 0.50
    r_mid = 0.5 * (radius + r_rim)
    r_tube = 0.5 * (radius - r_rim)
    half_w = 0.5 * width

    rings = []
    for ir in range(n_radial):
        ang = 2.0 * math.pi * ir / n_radial
        ca, sa = math.cos(ang), math.sin(ang)
        ring = []
        for ip in range(n_prof):
            pang = 2.0 * math.pi * ip / n_prof
            rc = r_mid + r_tube * math.cos(pang)
            wx = half_w * math.sin(pang)
            if math.cos(pang) > 0.72:
                rc += 0.0018 * math.cos(wx / half_w * math.pi * 4.0)
            ring.append(bm.verts.new((cx + wx, cy + rc * ca, cz + rc * sa)))
        rings.append(ring)

    for ir in range(n_radial):
        irn = (ir + 1) % n_radial
        for ip in range(n_prof):
            ipn = (ip + 1) % n_prof
            bm.faces.new((rings[ir][ip], rings[irn][ip], rings[irn][ipn], rings[ir][ipn]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m_tire = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(m_tire)
    bm.free()
    set_smooth_mesh(m_tire)
    o_tire = bpy.data.objects.new(name, m_tire)
    link_to_root(o_tire, col)

    bm_hub = bmesh.new()
    bmesh.ops.create_cone(
        bm_hub, cap_ends=True, cap_tris=False, segments=28,
        radius1=r_rim * 1.03, radius2=r_rim * 1.03, depth=width * 0.72,
        matrix=Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(math.pi * 0.5, 4, 'Y')
    )
    bmesh.ops.recalc_face_normals(bm_hub, faces=bm_hub.faces)
    m_hub = bpy.data.meshes.new(name + "_Hub_Mesh")
    bm_hub.to_mesh(m_hub)
    bm_hub.free()
    set_smooth_mesh(m_hub)
    o_hub = bpy.data.objects.new(name + "_Hub", m_hub)
    link_to_root(o_hub, col)
    return o_tire, o_hub


def build_cirrus_speed_shoe_fairing(name, cx, y_fwd, y_aft, z_bot, z_dome_top, half_w, col):
    """
    Authentic Cirrus 'speed-shoe' aerodynamic wheel pant:
      - Tall bulbous front dome over the wheel (t ~ 0.34)
      - Smooth concave inflection dropping down to a sleek low duckbill tail
      - Clean normalized UVMap (u along Y, v along Z) for crisp two-tone livery!
    """
    bm = bmesh.new()
    n_y = 32
    n_c = 28
    rings = []

    z_front_mid = z_bot + 0.075
    z_tail_tip = z_bot + 0.068

    for iy in range(n_y + 1):
        t = iy / float(n_y)
        y = lerp(y_fwd, y_aft, t)

        # Upper profile: bulbous dome peaking at t = 0.36, sleek concave taper to plump aft tail cone
        if t <= 0.36:
            u = t / 0.36
            z_top_l = lerp(z_front_mid, z_dome_top, math.sin(u * math.pi * 0.5) ** 0.72)
        else:
            u = (t - 0.36) / 0.64
            drop = 1.0 - (1.0 - u) ** 1.55
            z_top_l = lerp(z_dome_top, z_tail_tip, drop)

        # Lower skirt profile: horizontal along z_bot, smoothly meeting aft tip
        if t < 0.14:
            z_bot_l = lerp(z_front_mid - 0.025, z_bot, smoothstep(t / 0.14))
        elif t > 0.78:
            z_bot_l = lerp(z_bot, z_tail_tip - 0.022, smoothstep((t - 0.78) / 0.22))
        else:
            z_bot_l = z_bot

        z_top_l = max(z_bot_l + 0.020, z_top_l)
        zc = 0.5 * (z_top_l + z_bot_l)
        rz = 0.5 * (z_top_l - z_bot_l)

        # Width envelope: wide over wheel axle (t ~ 0.36), sleek taper to rounded nose & pointed tail
        if t <= 0.36:
            rx = half_w * max(0.07, math.sin((t / 0.36) * math.pi * 0.5) ** 0.65)
        else:
            u = (t - 0.36) / 0.64
            rx = half_w * max(0.06, (1.0 - u ** 1.20) ** 0.78)

        ring = []
        for ic in range(n_c):
            ang = 2.0 * math.pi * ic / n_c
            ca, sa = math.cos(ang), math.sin(ang)
            # Slightly fuller lower sidewall (superellipse p=2.4)
            p_exp = 2.3 if sa < 0 else 2.05
            rn = (abs(ca) ** p_exp + abs(sa) ** p_exp) ** (-1.0 / p_exp)
            px = cx + rx * ca * rn
            pz = zc + rz * sa * rn
            ring.append(bm.verts.new((px, y, pz)))
        rings.append(ring)

    for iy in range(n_y):
        for ic in range(n_c):
            icn = (ic + 1) % n_c
            bm.faces.new((rings[iy][ic], rings[iy][icn], rings[iy + 1][icn], rings[iy + 1][ic]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])

    # Assign normalized side-projection UVs for two-tone livery
    uv_layer = bm.loops.layers.uv.verify()
    y_span = max(1e-4, y_aft - y_fwd)
    z_span = max(1e-4, z_dome_top - z_bot)
    for f in bm.faces:
        for loop in f.loops:
            co = loop.vert.co
            u = (co.y - y_fwd) / y_span
            v = (co.z - z_bot) / z_span
            loop[uv_layer].uv = (u, v)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    set_smooth_mesh(mesh)
    obj = bpy.data.objects.new(name, mesh)
    link_to_root(obj, col)
    return obj


def build_landing_gear():
    col = get_or_create_collection("SR22_Landing_Gear")
    clear_collection(col)

    # A. Forward-Raked Nose Gear (wheel center: (0.0, -2.86, 0.190), R = 0.190 -> min_z = 0.000)
    build_wheel_tire("SR22_NoseWheel", (0.0, -2.86, 0.190), radius=0.190, width=0.110, col=col)
    build_cirrus_speed_shoe_fairing(
        "SR22_NoseFairing",
        cx=0.0, y_fwd=-3.14, y_aft=-2.44,
        z_bot=0.105, z_dome_top=0.425, half_w=0.098, col=col
    )

    # Nose Strut raked ~44 deg forward + Fork Arms + Strut Collar
    bm_ns = bmesh.new()
    strut_pts = [
        Vector((0.0, -2.32, 0.74)),
        Vector((0.0, -2.50, 0.56)),
        Vector((0.0, -2.70, 0.37)),
        Vector((0.0, -2.84, 0.25)),
    ]
    make_bmesh_cylinder_path(bm_ns, strut_pts, [0.032, 0.027, 0.024, 0.022], n_seg=18)
    for side in (-1.0, 1.0):
        make_bmesh_cylinder_path(
            bm_ns,
            [Vector((side * 0.018, -2.82, 0.28)), Vector((side * 0.070, -2.86, 0.23)), Vector((side * 0.070, -2.86, 0.190))],
            [0.013, 0.012, 0.012], n_seg=12
        )
    bmesh.ops.recalc_face_normals(bm_ns, faces=bm_ns.faces)
    m_ns = bpy.data.meshes.new("SR22_NoseStrut_Mesh")
    bm_ns.to_mesh(m_ns)
    bm_ns.free()
    set_smooth_mesh(m_ns)
    link_to_root(bpy.data.objects.new("SR22_NoseStrut", m_ns), col)

    # B. Mid-Wing Main Gear (wheel centers: (+/-1.46, -0.62, 0.220), R = 0.220 -> min_z = 0.000)
    for side, tag in ((1.0, "Left"), (-1.0, "Right")):
        mx = side * 1.46
        build_wheel_tire(f"SR22_MainWheel_{tag}", (mx, -0.62, 0.220), radius=0.220, width=0.155, col=col)
        build_cirrus_speed_shoe_fairing(
            f"SR22_MainFairing_{tag}",
            cx=mx, y_fwd=-0.96, y_aft=-0.10,
            z_bot=0.115, z_dome_top=0.485, half_w=0.125, col=col
        )

        # Inboard Brake Disc
        bm_bk = bmesh.new()
        bmesh.ops.create_cone(
            bm_bk, cap_ends=True, cap_tris=False, segments=24,
            radius1=0.112, radius2=0.112, depth=0.014,
            matrix=Matrix.Translation((mx - side * 0.068, -0.62, 0.220)) @ Matrix.Rotation(math.pi * 0.5, 4, 'Y')
        )
        m_bk = bpy.data.meshes.new(f"SR22_MainBrake_{tag}_Mesh")
        bm_bk.to_mesh(m_bk)
        bm_bk.free()
        set_smooth_mesh(m_bk)
        link_to_root(bpy.data.objects.new(f"SR22_MainBrake_{tag}", m_bk), col)

        # Swept Composite Main Gear Spring Leg with Wing-Root Strut Cuff Fairing
        bm_ms = bmesh.new()
        n_seg_leg = 16
        leg_rings = []
        for il in range(n_seg_leg + 1):
            tl = il / float(n_seg_leg)
            lx = side * lerp(1.08, 1.40, tl ** 0.88)
            ly = lerp(-0.78, -0.62, smoothstep(tl))
            lz = lerp(0.86, 0.30, tl ** 1.05)
            # Flared cuff near top (tl < 0.22) blending into wing underside
            cuff = 1.0 + 0.55 * max(0.0, 1.0 - tl / 0.22) ** 1.8
            chord_y = lerp(0.115, 0.072, tl) * cuff
            thick_x = lerp(0.032, 0.024, tl) * cuff
            ring = []
            for ic in range(20):
                ang = 2.0 * math.pi * ic / 20
                ring.append(bm_ms.verts.new((lx + thick_x * math.cos(ang), ly + chord_y * math.sin(ang), lz)))
            leg_rings.append(ring)
        for il in range(n_seg_leg):
            for ic in range(20):
                icn = (ic + 1) % 20
                bm_ms.faces.new((leg_rings[il][ic], leg_rings[il][icn], leg_rings[il + 1][icn], leg_rings[il + 1][ic]))
        bm_ms.faces.new(list(reversed(leg_rings[0])))
        bm_ms.faces.new(leg_rings[-1])

        make_bmesh_cylinder_path(
            bm_ms,
            [Vector((side * 1.38, -0.62, 0.220)), Vector((mx, -0.62, 0.220))],
            [0.024, 0.024], n_seg=14
        )
        bmesh.ops.recalc_face_normals(bm_ms, faces=bm_ms.faces)
        m_ms = bpy.data.meshes.new(f"SR22_MainStrut_{tag}_Mesh")
        bm_ms.to_mesh(m_ms)
        bm_ms.free()
        set_smooth_mesh(m_ms)
        link_to_root(bpy.data.objects.new(f"SR22_MainStrut_{tag}", m_ms), col)

        # C. Cantilever Angled White Boarding Step + Flat Step Pad
        bm_st = bmesh.new()
        step_pts = [
            Vector((side * 0.50, 0.34, 0.72)),
            Vector((side * 0.57, 0.44, 0.57)),
            Vector((side * 0.62, 0.52, 0.45)),
        ]
        make_bmesh_cylinder_path(bm_st, step_pts, [0.013, 0.012, 0.011], n_seg=12)
        bmesh.ops.create_cube(
            bm_st, size=1.0,
            matrix=Matrix.Translation((side * 0.62, 0.54, 0.448)) @ Matrix.Diagonal((0.055, 0.105, 0.016, 1.0))
        )
        bmesh.ops.recalc_face_normals(bm_st, faces=bm_st.faces)
        m_st = bpy.data.meshes.new(f"SR22_Step_{tag}_Mesh")
        bm_st.to_mesh(m_st)
        bm_st.free()
        set_smooth_mesh(m_st)
        link_to_root(bpy.data.objects.new(f"SR22_Step_{tag}", m_st), col)


# ---------------------------------------------------------------------------
# 3. FLUSH SMOKED GLAZING, FLUSH BLACK CERAMIC TRIM, & GULLWING DOOR HANDLES
# ---------------------------------------------------------------------------

def build_glazing_and_doors():
    col = get_or_create_collection("SR22_Glazing_And_Doors")
    clear_collection(col)

    master_obj = bpy.data.objects.get("SR22_Fuselage_Master")
    if master_obj is None:
        raise RuntimeError("SR22_Fuselage_Master not found! Run 01_airframe.py first.")

    # Build a -3.5 mm inset shell copy of SR22_Fuselage_Master for optical glazing intersection
    # and a +1.0 mm outset shell copy for flush black ceramic window trim bands
    def make_offset_hull_mesh(name_m, offset_m):
        bm_o = bmesh.new()
        bm_o.from_mesh(master_obj.data)
        bm_o.verts.ensure_lookup_table()
        for v in bm_o.verts:
            if -2.20 <= v.co.y <= 0.75:
                _, zt, zb, _, _, _, _ = af.fuselage_section_params(v.co.y)
                zc = 0.5 * (zt + zb)
                outw = Vector((v.co.x, 0.0, v.co.z - zc))
                if outw.length > 1e-5:
                    outw.normalize()
                    v.co += outw * offset_m
        bmesh.ops.recalc_face_normals(bm_o, faces=bm_o.faces)
        m = bpy.data.meshes.new(name_m)
        bm_o.to_mesh(m)
        bm_o.free()
        set_smooth_mesh(m)
        return m

    inset_mesh = make_offset_hull_mesh("Tmp_Glazing_Inset_Mesh", -0.0035)
    outset_mesh = make_offset_hull_mesh("Tmp_Trim_Outset_Mesh", +0.0009)

    mat_keep = bpy.data.materials.get("__TEMP_SKIN__") or bpy.data.materials.new("__TEMP_SKIN__")
    mat_cut = bpy.data.materials.get("__TEMP_WIN_CUT__") or bpy.data.materials.new("__TEMP_WIN_CUT__")

    contours_exp = af.get_window_contours_2d(expand=0.011)
    contours_trim_out = af.get_window_contours_2d(expand=0.014)
    contours_trim_in = af.get_window_contours_2d(expand=-0.002)

    def delete_cutter_faces_and_transfer(obj):
        bm_p = bmesh.new()
        bm_p.from_mesh(obj.data)
        to_del = [f for f in bm_p.faces if f.material_index == 1]
        if to_del:
            bmesh.ops.delete(bm_p, geom=to_del, context='FACES')
            loose_v = [v for v in bm_p.verts if not v.link_faces]
            if loose_v:
                bmesh.ops.delete(bm_p, geom=loose_v, context='VERTS')
        bmesh.ops.recalc_face_normals(bm_p, faces=bm_p.faces)
        bm_p.to_mesh(obj.data)
        bm_p.free()
        obj.data.materials.clear()
        set_smooth_mesh(obj.data)
        af.apply_custom_normal_transfer(obj, master_obj, vg_name="")

    def make_intersect_pane(name, poly_yz, x_min, x_max):
        cutter = af._make_extruded_x_solid("Tmp_PaneCut_" + name, poly_yz, x_min, x_max)
        cutter.data.materials.append(mat_cut)

        pane_mesh = inset_mesh.copy()
        pane_mesh.name = name + "_Mesh"
        pane_obj = bpy.data.objects.new(name, pane_mesh)
        pane_obj.data.materials.clear()
        pane_obj.data.materials.append(mat_keep)
        pane_obj.data.materials.append(mat_cut)
        for p in pane_obj.data.polygons:
            p.material_index = 0
        link_to_root(pane_obj, col)

        af._apply_boolean_and_clean(pane_obj, cutter, operation='INTERSECT')
        cut_m = cutter.data
        bpy.data.objects.remove(cutter, do_unlink=True)
        bpy.data.meshes.remove(cut_m)

        delete_cutter_faces_and_transfer(pane_obj)
        return pane_obj

    make_intersect_pane("SR22_Windshield", contours_exp["windshield"], -0.82, 0.82)
    make_intersect_pane("SR22_DoorWindow_Left", contours_exp["door"], 0.18, 0.90)
    make_intersect_pane("SR22_DoorWindow_Right", contours_exp["door"], -0.90, -0.18)
    make_intersect_pane("SR22_RearWindow_Left", contours_exp["rear"], 0.14, 0.85)
    make_intersect_pane("SR22_RearWindow_Right", contours_exp["rear"], -0.85, -0.14)

    # Flush Black Ceramic Window Border Strips (16 mm crisp flush band per aperture — zero spikes!)
    trim_specs = [
        ("WS", contours_trim_out["windshield"], contours_trim_in["windshield"], -0.82, 0.82),
        ("Door_L", contours_trim_out["door"], contours_trim_in["door"], 0.18, 0.90),
        ("Door_R", contours_trim_out["door"], contours_trim_in["door"], -0.90, -0.18),
        ("Rear_L", contours_trim_out["rear"], contours_trim_in["rear"], 0.14, 0.85),
        ("Rear_R", contours_trim_out["rear"], contours_trim_in["rear"], -0.85, -0.14),
    ]
    trim_objs = []
    for tname, poly_out, poly_in, x_lo, x_hi in trim_specs:
        c_out = af._make_extruded_x_solid("Tmp_TrimOut_" + tname, poly_out, x_lo, x_hi)
        c_in = af._make_extruded_x_solid("Tmp_TrimIn_" + tname, poly_in, x_lo, x_hi)
        c_out.data.materials.append(mat_cut)
        c_in.data.materials.append(mat_cut)

        tm_mesh = outset_mesh.copy()
        tm_mesh.name = "Tmp_Trim_" + tname + "_Mesh"
        tm_obj = bpy.data.objects.new("Tmp_Trim_" + tname, tm_mesh)
        tm_obj.data.materials.clear()
        tm_obj.data.materials.append(mat_keep)
        tm_obj.data.materials.append(mat_cut)
        for p in tm_obj.data.polygons:
            p.material_index = 0
        link_to_root(tm_obj, col)

        af._apply_boolean_and_clean(tm_obj, c_out, operation='INTERSECT')
        af._apply_boolean_and_clean(tm_obj, c_in, operation='DIFFERENCE')

        for c in (c_out, c_in):
            cm = c.data
            bpy.data.objects.remove(c, do_unlink=True)
            bpy.data.meshes.remove(cm)
        trim_objs.append(tm_obj)

    # Merge all 5 flush ceramic trim bands into SR22_Window_Trim
    bm_trim = bmesh.new()
    for tobj in trim_objs:
        bm_tmp = bmesh.new()
        bm_tmp.from_mesh(tobj.data)
        to_del = [f for f in bm_tmp.faces if f.material_index == 1]
        if to_del:
            bmesh.ops.delete(bm_tmp, geom=to_del, context='FACES')
            loose = [v for v in bm_tmp.verts if not v.link_faces]
            if loose:
                bmesh.ops.delete(bm_tmp, geom=loose, context='VERTS')
        tmp_m = bpy.data.meshes.new("Tmp_MergeTrim")
        bm_tmp.to_mesh(tmp_m)
        bm_tmp.free()
        bm_trim.from_mesh(tmp_m)
        bpy.data.meshes.remove(tmp_m)
        om = tobj.data
        bpy.data.objects.remove(tobj, do_unlink=True)
        bpy.data.meshes.remove(om)

    bmesh.ops.recalc_face_normals(bm_trim, faces=bm_trim.faces)
    m_trim = bpy.data.meshes.new("SR22_Window_Trim_Mesh")
    bm_trim.to_mesh(m_trim)
    bm_trim.free()
    set_smooth_mesh(m_trim)
    trim_obj = bpy.data.objects.new("SR22_Window_Trim", m_trim)
    link_to_root(trim_obj, col)
    af.apply_custom_normal_transfer(trim_obj, master_obj, vg_name="")

    bpy.data.meshes.remove(inset_mesh)
    bpy.data.meshes.remove(outset_mesh)

    # Flush Oval Chrome Gullwing Door Handles (below door window aft corner at Y = -0.62, Z = 1.40)
    for side, tag in ((1.0, "Left"), (-1.0, "Right")):
        bm_dh = bmesh.new()
        _, zt, zb, _, _, _, _ = af.fuselage_section_params(-0.62)
        zc = 0.5 * (zt + zb)
        phi = side * math.acos(max(-0.99, min(0.99, (1.40 - zc) / (0.5 * (zt - zb)))))
        pt = af.fuselage_point(-0.62, phi)
        bmesh.ops.create_cube(
            bm_dh, size=1.0,
            matrix=Matrix.Translation((pt.x + side * 0.002, pt.y, pt.z)) @ Matrix.Diagonal((0.008, 0.088, 0.020, 1.0))
        )
        bmesh.ops.bevel(bm_dh, geom=bm_dh.edges[:], offset=0.004, segments=2, affect='EDGES')
        bmesh.ops.recalc_face_normals(bm_dh, faces=bm_dh.faces)
        m_dh = bpy.data.meshes.new(f"SR22_DoorHandle_{tag}_Mesh")
        bm_dh.to_mesh(m_dh)
        bm_dh.free()
        set_smooth_mesh(m_dh)
        link_to_root(bpy.data.objects.new(f"SR22_DoorHandle_{tag}", m_dh), col)


# ---------------------------------------------------------------------------
# 4. SIMPLE DARK INTERIOR SHELL (NO DETAILED COCKPIT / AVIONICS)
# ---------------------------------------------------------------------------

def build_cockpit_interior():
    col = get_or_create_collection("SR22_Cockpit_Interior")
    clear_collection(col)

    # A. Watertight Dark Interior Tub + Rear Bulkhead strictly inset -5 cm inside skin
    bm_tub = bmesh.new()
    ys_in = [lerp(-1.95, 0.56, i / 18.0) for i in range(19)]
    phis_in = [-math.pi * 0.55, -math.pi * 0.72, -math.pi * 0.88, math.pi * 0.88, math.pi * 0.72, math.pi * 0.55]
    rings_in = []
    for y in ys_in:
        _, zt, zb, _, _, _, _ = af.fuselage_section_params(y)
        zc = 0.5 * (zt + zb)
        row = []
        for phi in phis_in:
            pt = af.fuselage_point(y, phi)
            inw = Vector((-pt.x, 0.0, zc - pt.z))
            if inw.length > 1e-5:
                inw.normalize()
            p_in = pt + inw * 0.055
            p_in.z = max(zb + 0.08, p_in.z)
            row.append(bm_tub.verts.new(p_in))
        rings_in.append(row)
    for iy in range(len(rings_in) - 1):
        for j in range(len(rings_in[0]) - 1):
            bm_tub.faces.new((rings_in[iy][j], rings_in[iy][j + 1], rings_in[iy + 1][j + 1], rings_in[iy + 1][j]))
    # Rear cabin bulkhead at y = 0.56 strictly inside hull
    bh_pts = []
    _, zt_bh, zb_bh, _, _, _, _ = af.fuselage_section_params(0.56)
    zc_bh = 0.5 * (zt_bh + zb_bh)
    for phi in (math.pi * 0.85, math.pi * 0.55, math.pi * 0.25, -math.pi * 0.25, -math.pi * 0.55, -math.pi * 0.85):
        pt = af.fuselage_point(0.56, phi)
        inw = Vector((-pt.x, 0.0, zc_bh - pt.z))
        if inw.length > 1e-5:
            inw.normalize()
        bh_pts.append(bm_tub.verts.new(pt + inw * 0.055))
    bm_tub.faces.new(bh_pts)
    bmesh.ops.recalc_face_normals(bm_tub, faces=bm_tub.faces)
    m_tub = bpy.data.meshes.new("SR22_Cabin_Interior_Tub_Mesh")
    bm_tub.to_mesh(m_tub)
    bm_tub.free()
    set_smooth_mesh(m_tub)
    link_to_root(bpy.data.objects.new("SR22_Cabin_Interior_Tub", m_tub), col)

    # B. Simple Matte Glareshield / Dash Silhouette (no avionics/screens)
    bm_gs = bmesh.new()
    bmesh.ops.create_cube(
        bm_gs, size=1.0,
        matrix=Matrix.Translation((0.0, -1.62, 1.44)) @ Matrix.Diagonal((0.86, 0.42, 0.16, 1.0))
    )
    bmesh.ops.bevel(bm_gs, geom=bm_gs.edges[:], offset=0.035, segments=2, affect='EDGES')
    bmesh.ops.recalc_face_normals(bm_gs, faces=bm_gs.faces)
    m_gs = bpy.data.meshes.new("SR22_Glareshield_Mesh")
    bm_gs.to_mesh(m_gs)
    bm_gs.free()
    set_smooth_mesh(m_gs)
    link_to_root(bpy.data.objects.new("SR22_Glareshield", m_gs), col)

    # C. 4 Simple Contoured Dark Seat + Headrest Silhouettes
    seat_specs = [
        ("SR22_Seat_Pilot", (-0.25, -0.92, 0.76), 1.0),
        ("SR22_Seat_Copilot", (0.25, -0.92, 0.76), 1.0),
        ("SR22_Seat_Rear_Left", (0.23, -0.18, 0.78), 0.92),
        ("SR22_Seat_Rear_Right", (-0.23, -0.18, 0.78), 0.92),
    ]
    for sname, (sx, sy, sz), sc in seat_specs:
        bm_s = bmesh.new()
        bmesh.ops.create_cube(
            bm_s, size=1.0,
            matrix=Matrix.Translation((sx, sy - 0.12 * sc, sz + 0.06)) @ Matrix.Diagonal((0.40 * sc, 0.42 * sc, 0.10, 1.0))
        )
        bmesh.ops.create_cube(
            bm_s, size=1.0,
            matrix=Matrix.Translation((sx, sy + 0.09 * sc, sz + 0.38 * sc))
            @ Matrix.Rotation(math.radians(-14.0), 4, 'X')
            @ Matrix.Diagonal((0.39 * sc, 0.09, 0.56 * sc, 1.0))
        )
        bmesh.ops.create_cube(
            bm_s, size=1.0,
            matrix=Matrix.Translation((sx, sy + 0.15 * sc, sz + 0.72 * sc))
            @ Matrix.Rotation(math.radians(-6.0), 4, 'X')
            @ Matrix.Diagonal((0.21 * sc, 0.08, 0.18 * sc, 1.0))
        )
        bmesh.ops.bevel(bm_s, geom=bm_s.edges[:], offset=0.020, segments=2, affect='EDGES')
        bmesh.ops.recalc_face_normals(bm_s, faces=bm_s.faces)
        m_s = bpy.data.meshes.new(sname + "_Mesh")
        bm_s.to_mesh(m_s)
        bm_s.free()
        set_smooth_mesh(m_s)
        link_to_root(bpy.data.objects.new(sname, m_s), col)


# ---------------------------------------------------------------------------
# 5. EXTERIOR MICRO-DETAILS, EXACT ANTENNAS, PITOT, LIGHTS & STATIC WICKS
# ---------------------------------------------------------------------------

def build_details_and_antennas():
    col = get_or_create_collection("SR22_Details_And_Antennas")
    clear_collection(col)

    # A. Subtle Wing-Walk Grip Pads on Wing Root (|x| = 0.66..1.18)
    for side, tag in ((1.0, "Left"), (-1.0, "Right")):
        bm_ww = bmesh.new()
        nx, ny = 8, 12
        grid = []
        for ix in range(nx + 1):
            x_abs = lerp(0.66, 1.18, ix / float(nx))
            y_le, y_te, z_base, mc, th, _, tw = af.wing_station_geometry(x_abs)
            chord = y_te - y_le
            pts_u = af.naca4_loop(mc, 0.40, th, n_half=26)
            row = []
            for iy in range(ny + 1):
                s = lerp(0.42, 0.72, iy / float(ny))
                best_z = max(z for sp, z in pts_u if abs(sp - s) < 0.06)
                tw_r = math.radians(tw)
                dx_c = (s - 0.25) * chord
                dz_c = best_z * chord
                wy = y_le + 0.25 * chord + dx_c * math.cos(tw_r) + dz_c * math.sin(tw_r)
                wz = z_base - dx_c * math.sin(tw_r) + dz_c * math.cos(tw_r) + 0.0022
                row.append(bm_ww.verts.new((side * x_abs, wy, wz)))
            grid.append(row)
        for ix in range(nx):
            for iy in range(ny):
                bm_ww.faces.new((grid[ix][iy], grid[ix + 1][iy], grid[ix + 1][iy + 1], grid[ix][iy + 1]))
        bmesh.ops.recalc_face_normals(bm_ww, faces=bm_ww.faces)
        m_ww = bpy.data.meshes.new(f"SR22_WingWalk_{tag}_Mesh")
        bm_ww.to_mesh(m_ww)
        bm_ww.free()
        set_smooth_mesh(m_ww)
        link_to_root(bpy.data.objects.new(f"SR22_WingWalk_{tag}", m_ww), col)

    # B. Flush Chrome Fuel Caps (|x| = 2.55)
    for side, tag in ((1.0, "Left"), (-1.0, "Right")):
        y_le, y_te, z_base, _, th, _, _ = af.wing_station_geometry(2.55)
        chord = y_te - y_le
        bm_fc = bmesh.new()
        bmesh.ops.create_cone(
            bm_fc, cap_ends=True, cap_tris=False, segments=20,
            radius1=0.035, radius2=0.033, depth=0.005,
            matrix=Matrix.Translation((side * 2.55, y_le + 0.24 * chord, z_base + th * 0.56 * chord))
            @ Matrix.Rotation(math.radians(-side * 5.5), 4, 'Y')
        )
        m_fc = bpy.data.meshes.new(f"SR22_FuelCap_{tag}_Mesh")
        bm_fc.to_mesh(m_fc)
        bm_fc.free()
        set_smooth_mesh(m_fc)
        link_to_root(bpy.data.objects.new(f"SR22_FuelCap_{tag}", m_fc), col)

    # C. Pitot Tube under Port (+X) wing at X = +3.35
    bm_pt = bmesh.new()
    y_le, y_te, z_base, _, th, _, _ = af.wing_station_geometry(3.35)
    chord = y_te - y_le
    z_wing_bot = z_base - th * 0.36 * chord
    make_bmesh_cylinder_path(
        bm_pt,
        [
            Vector((3.35, y_le + 0.28 * chord, z_wing_bot + 0.01)),
            Vector((3.35, y_le + 0.24 * chord, z_wing_bot - 0.105)),
            Vector((3.35, y_le + 0.04 * chord, z_wing_bot - 0.105)),
            Vector((3.35, y_le - 0.11 * chord, z_wing_bot - 0.105)),
        ],
        [0.009, 0.007, 0.0055, 0.0045], n_seg=12
    )
    bmesh.ops.recalc_face_normals(bm_pt, faces=bm_pt.faces)
    m_pt = bpy.data.meshes.new("SR22_Pitot_Tube_Mesh")
    bm_pt.to_mesh(m_pt)
    bm_pt.free()
    set_smooth_mesh(m_pt)
    link_to_root(bpy.data.objects.new("SR22_Pitot_Tube", m_pt), col)

    # D. Exact CATC Antennas (NO black dorsal blade, NO ELT whip!)
    # 1. White Roof GPS/XM Puck (0, -0.78, Z_roof)
    bm_gps = bmesh.new()
    pt_roof = af.fuselage_point(-0.78, 0.0)
    bmesh.ops.create_uvsphere(
        bm_gps, u_segments=20, v_segments=12, radius=1.0,
        matrix=Matrix.Translation((0.0, -0.78, pt_roof.z + 0.005)) @ Matrix.Diagonal((0.046, 0.068, 0.016, 1.0))
    )
    m_gps = bpy.data.meshes.new("SR22_GPS_Antenna_Mesh")
    bm_gps.to_mesh(m_gps)
    bm_gps.free()
    set_smooth_mesh(m_gps)
    link_to_root(bpy.data.objects.new("SR22_GPS_Antenna", m_gps), col)

    # 2. Slender Swept-Back WHITE Roof COM Rod Antenna (0, -0.18 -> +0.18)
    bm_rod = bmesh.new()
    pt_rod = af.fuselage_point(-0.18, 0.0)
    make_bmesh_cylinder_path(
        bm_rod,
        [Vector((0.0, -0.18, pt_rod.z - 0.012)), Vector((0.0, 0.18, pt_rod.z + 0.36))],
        [0.006, 0.0025], n_seg=10
    )
    bmesh.ops.recalc_face_normals(bm_rod, faces=bm_rod.faces)
    m_rod = bpy.data.meshes.new("SR22_Roof_Rod_Antenna_Mesh")
    bm_rod.to_mesh(m_rod)
    bm_rod.free()
    set_smooth_mesh(m_rod)
    link_to_root(bpy.data.objects.new("SR22_Roof_Rod_Antenna", m_rod), col)

    # 3. VOR Tail V-Dipole Whiskers on upper VStab (0, +3.72, 2.57)
    bm_vor = bmesh.new()
    for side in (-1.0, 1.0):
        make_bmesh_cylinder_path(
            bm_vor,
            [Vector((side * 0.015, 3.72, 2.57)), Vector((side * 0.24, 3.88, 2.63))],
            [0.004, 0.0018], n_seg=8
        )
    bmesh.ops.recalc_face_normals(bm_vor, faces=bm_vor.faces)
    m_vor = bpy.data.meshes.new("SR22_VOR_Whiskers_Mesh")
    bm_vor.to_mesh(m_vor)
    bm_vor.free()
    set_smooth_mesh(m_vor)
    link_to_root(bpy.data.objects.new("SR22_VOR_Whiskers", m_vor), col)

    # 4. Belly White COM2 Blade + Belly Bent Wire Marker Antenna
    bm_bb = bmesh.new()
    pt_b1 = af.fuselage_point(0.42, math.pi)
    bmesh.ops.create_cube(
        bm_bb, size=1.0,
        matrix=Matrix.Translation((0.0, 0.45, pt_b1.z - 0.08))
        @ Matrix.Rotation(math.radians(28.0), 4, 'X')
        @ Matrix.Diagonal((0.009, 0.065, 0.18, 1.0))
    )
    bmesh.ops.bevel(bm_bb, geom=bm_bb.edges[:], offset=0.002, segments=2, affect='EDGES')
    m_bb = bpy.data.meshes.new("SR22_Belly_COM2_Blade_Mesh")
    bm_bb.to_mesh(m_bb)
    bm_bb.free()
    set_smooth_mesh(m_bb)
    link_to_root(bpy.data.objects.new("SR22_Belly_COM2_Blade", m_bb), col)

    bm_bw = bmesh.new()
    pt_b2 = af.fuselage_point(0.85, math.pi)
    make_bmesh_cylinder_path(
        bm_bw,
        [
            Vector((0.0, 0.85, pt_b2.z + 0.01)),
            Vector((0.0, 0.90, pt_b2.z - 0.075)),
            Vector((0.0, 1.32, pt_b2.z - 0.065)),
        ],
        [0.004, 0.003, 0.0025], n_seg=8
    )
    bmesh.ops.recalc_face_normals(bm_bw, faces=bm_bw.faces)
    m_bw = bpy.data.meshes.new("SR22_Belly_Wire_Antenna_Mesh")
    bm_bw.to_mesh(m_bw)
    bm_bw.free()
    set_smooth_mesh(m_bw)
    link_to_root(bpy.data.objects.new("SR22_Belly_Wire_Antenna", m_bw), col)

    # E. Static Wicks
    bm_sw = bmesh.new()
    for side in (-1.0, 1.0):
        for ax in (3.45, 4.30, 5.15):
            _, y_te, z_b, _, _, _, _ = af.wing_station_geometry(ax)
            make_bmesh_cylinder_path(bm_sw, [Vector((side * ax, y_te - 0.01, z_b)), Vector((side * ax, y_te + 0.10, z_b))], [0.0022, 0.0010], n_seg=6)
        for ex in (0.65, 1.50):
            y_te = lerp(3.51, 3.46, ex / 1.88)
            make_bmesh_cylinder_path(bm_sw, [Vector((side * ex, y_te - 0.01, 1.25)), Vector((side * ex, y_te + 0.09, 1.25))], [0.0022, 0.0010], n_seg=6)
    for rz in (1.78, 2.35):
        y_te = lerp(3.85, 4.17, (rz - 1.12) / (2.56 - 1.12))
        make_bmesh_cylinder_path(bm_sw, [Vector((0.0, y_te - 0.01, rz)), Vector((0.0, y_te + 0.10, rz))], [0.0022, 0.0010], n_seg=6)
    m_sw = bpy.data.meshes.new("SR22_Static_Wicks_Mesh")
    bm_sw.to_mesh(m_sw)
    bm_sw.free()
    link_to_root(bpy.data.objects.new("SR22_Static_Wicks", m_sw), col)

    # F. Navigation, Wingtip Triple-LED, Tail Light, & Chin Landing Light
    for side, name in ((1.0, "SR22_NavLight_Port_Red"), (-1.0, "SR22_NavLight_Starboard_Green")):
        bm_nl = bmesh.new()
        bmesh.ops.create_uvsphere(
            bm_nl, u_segments=14, v_segments=10, radius=1.0,
            matrix=Matrix.Translation((side * 5.83, -0.48, 1.335)) @ Matrix.Diagonal((0.022, 0.068, 0.020, 1.0))
        )
        m_nl = bpy.data.meshes.new(name + "_Mesh")
        bm_nl.to_mesh(m_nl)
        bm_nl.free()
        set_smooth_mesh(m_nl)
        link_to_root(bpy.data.objects.new(name, m_nl), col)

        # Triple-LED wingtip landing/recognition light cluster (dark housing + 3 glowing dots)
        bm_ll = bmesh.new()
        for k in (-1, 0, 1):
            bmesh.ops.create_uvsphere(
                bm_ll, u_segments=10, v_segments=8, radius=0.012,
                matrix=Matrix.Translation((side * (5.66 + k * 0.024), -0.78 - k * 0.012, 1.29))
            )
        m_ll = bpy.data.meshes.new(f"SR22_WingtipLED_{'Left' if side > 0 else 'Right'}_Mesh")
        bm_ll.to_mesh(m_ll)
        bm_ll.free()
        set_smooth_mesh(m_ll)
        link_to_root(bpy.data.objects.new(f"SR22_WingtipLED_{'Left' if side > 0 else 'Right'}", m_ll), col)

    # Tail White Position Light tucked neatly onto VStab aft tip
    bm_tl = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm_tl, u_segments=12, v_segments=10, radius=1.0,
        matrix=Matrix.Translation((0.0, 4.19, 2.65)) @ Matrix.Diagonal((0.012, 0.016, 0.014, 1.0))
    )
    m_tl = bpy.data.meshes.new("SR22_TailLight_White_Mesh")
    bm_tl.to_mesh(m_tl)
    bm_tl.free()
    set_smooth_mesh(m_tl)
    link_to_root(bpy.data.objects.new("SR22_TailLight_White", m_tl), col)

    # Circular Chin Landing Light inside lower cowling scoop (0, -3.02, 1.028)
    bm_cl = bmesh.new()
    bmesh.ops.create_cone(
        bm_cl, cap_ends=True, cap_tris=False, segments=24,
        radius1=0.032, radius2=0.032, depth=0.012,
        matrix=Matrix.Translation((0.0, -3.04, 1.026)) @ Matrix.Rotation(math.pi * 0.5, 4, 'X')
    )
    m_cl = bpy.data.meshes.new("SR22_Chin_LandingLight_Mesh")
    bm_cl.to_mesh(m_cl)
    bm_cl.free()
    set_smooth_mesh(m_cl)
    link_to_root(bpy.data.objects.new("SR22_Chin_LandingLight", m_cl), col)


def main():
    build_propulsion()
    build_landing_gear()
    build_glazing_and_doors()
    build_cockpit_interior()
    build_details_and_antennas()

    total = 0
    for cname in ("SR22_Propulsion", "SR22_Landing_Gear", "SR22_Glazing_And_Doors", "SR22_Cockpit_Interior", "SR22_Details_And_Antennas"):
        col = get_or_create_collection(cname)
        total += len(col.objects)
        print(f"  {cname}: {len(col.objects)} objects")

    for wname in ("SR22_NoseWheel", "SR22_MainWheel_Left", "SR22_MainWheel_Right"):
        o = bpy.data.objects[wname]
        zs = [(o.matrix_world @ Vector(c)).z for c in o.bound_box]
        print(f"  {wname} min_z = {min(zs):.4f}")
    print(f"STEP3_COMPLETE: {total} objects created")


if __name__ == "__main__":
    main()
