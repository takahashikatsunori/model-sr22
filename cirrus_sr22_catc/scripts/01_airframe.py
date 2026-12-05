"""
Step 2: High-Fidelity Cirrus SR22 (JA71MA) Airframe, Smooth Boolean Windows +
Custom Normal Transfer, Sculpted Cowling Intakes, Wings, Flap Brackets,
Pure-White Wingtips, and Seamless Empennage.
Coordinate system (right-handed, 1 unit = 1 m):
  -Y = Nose (Forward), +Y = Tail (Aft)
  +Z = Up (z = 0.000 tarmac), +X = Port (Left), -X = Starboard (Right)
"""

import math
import os
import bpy
import bmesh
from mathutils import Vector, Matrix

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJ_DIR = os.path.dirname(SCRIPT_DIR)


def get_or_create_collection(name):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def clear_collection(col):
    for obj in list(col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def link_to_root(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
    root = bpy.data.objects.get("Cirrus_SR22_JA71MA_Root")
    if root is not None and obj is not root:
        obj.parent = root
    return obj


def set_smooth_mesh(mesh):
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()


def smoothstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def lerp(a, b, t):
    return a + (b - a) * t


# ---------------------------------------------------------------------------
# 1. MONOTONE CUBIC HERMITE (PCHIP) INTERPOLATOR & FUSELAGE CROSS-SECTIONS
# ---------------------------------------------------------------------------

def _pchip_slopes(xs, ys):
    n = len(xs)
    d = [0.0] * n
    if n < 2:
        return d
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    delta = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    for k in range(1, n - 1):
        if delta[k - 1] * delta[k] > 0.0:
            w1 = 2.0 * h[k] + h[k - 1]
            w2 = h[k] + 2.0 * h[k - 1]
            d[k] = (w1 + w2) / (w1 / delta[k - 1] + w2 / delta[k])
        else:
            d[k] = 0.0
    # Endpoints
    d[0] = ((2.0 * h[0] + h[1]) * delta[0] - h[0] * delta[1]) / (h[0] + h[1]) if n > 2 else delta[0]
    if d[0] * delta[0] <= 0.0:
        d[0] = 0.0
    elif abs(d[0]) > 3.0 * abs(delta[0]):
        d[0] = 3.0 * delta[0]

    dn = ((2.0 * h[-1] + h[-2]) * delta[-1] - h[-1] * delta[-2]) / (h[-1] + h[-2]) if n > 2 else delta[-1]
    if dn * delta[-1] <= 0.0:
        dn = 0.0
    elif abs(dn) > 3.0 * abs(delta[-1]):
        dn = 3.0 * delta[-1]
    d[-1] = dn
    return d


def _pchip_eval(xs, ys, d, x):
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    # Binary search interval
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    h = xs[hi] - xs[lo]
    t = (x - xs[lo]) / h
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[lo] + h10 * h * d[lo] + h01 * ys[hi] + h11 * h * d[hi]


# Calibrated to CATC SR22 (JA71MA / JA20HD / JA72MB) side profiles
# (y, rx, z_top, z_bot, p_top, p_bot, tumblehome, cheek_bulge)
FUSELAGE_STATIONS = [
    (-3.30, 0.275, 1.495, 1.110, 2.05, 2.15, 0.00, 0.045),
    (-3.22, 0.375, 1.545, 1.045, 2.10, 2.25, 0.00, 0.075),
    (-3.05, 0.468, 1.592, 0.945, 2.15, 2.35, 0.00, 0.065),
    (-2.70, 0.555, 1.622, 0.795, 2.15, 2.50, 0.00, 0.038),
    (-2.20, 0.605, 1.635, 0.685, 2.10, 2.60, 0.04, 0.010),
    (-1.90, 0.625, 1.790, 0.665, 2.00, 2.65, 0.10, 0.000),
    (-1.55, 0.652, 1.975, 0.655, 1.92, 2.65, 0.16, 0.000),
    (-1.20, 0.668, 2.075, 0.655, 1.90, 2.65, 0.19, 0.000),
    (-0.80, 0.672, 2.095, 0.658, 1.90, 2.60, 0.19, 0.000),
    (-0.35, 0.650, 2.055, 0.665, 1.92, 2.50, 0.16, 0.000),
    ( 0.15, 0.600, 1.940, 0.680, 1.95, 2.35, 0.11, 0.000),
    ( 0.70, 0.505, 1.790, 0.725, 2.00, 2.20, 0.05, 0.000),
    ( 1.30, 0.395, 1.660, 0.790, 2.02, 2.10, 0.01, 0.000),
    ( 1.95, 0.290, 1.585, 0.855, 2.02, 2.05, 0.00, 0.000),
    ( 2.55, 0.205, 1.575, 0.915, 2.02, 2.02, 0.00, 0.000),
    ( 3.10, 0.135, 1.590, 0.955, 2.00, 2.00, 0.00, 0.000),
    ( 3.42, 0.088, 1.595, 0.970, 2.00, 2.00, 0.00, 0.000),
]

_ST_YS = [s[0] for s in FUSELAGE_STATIONS]
_ST_COLS = [[s[k] for s in FUSELAGE_STATIONS] for k in range(1, 8)]
_ST_SLOPES = [_pchip_slopes(_ST_YS, col) for col in _ST_COLS]


def fuselage_section_params(y):
    """Returns (rx, z_top, z_bot, p_top, p_bot, tumblehome, cheek_bulge) at station y."""
    vals = [_pchip_eval(_ST_YS, _ST_COLS[k], _ST_SLOPES[k], y) for k in range(7)]
    return tuple(vals)


def fuselage_point(y, phi):
    """
    phi = 0 is top center (+Z), phi = +pi/2 is Port (+X),
    phi = +/-pi is bottom center (-Z), phi = -pi/2 is Starboard (-X).
    """
    rx, z_top, z_bot, p_top, p_bot, tumblehome, cheek_bulge = fuselage_section_params(y)
    zc = 0.5 * (z_top + z_bot)
    rz = 0.5 * (z_top - z_bot)
    sx = math.sin(phi)
    cz = math.cos(phi)
    p = p_top if cz >= 0.0 else p_bot
    ax = abs(sx)
    az = abs(cz)
    r_norm = (ax ** p + az ** p) ** (-1.0 / p)
    x = rx * sx * r_norm
    z = zc + rz * cz * r_norm

    # Cabin upper tumblehome (sleek tapered Cirrus roofline)
    if cz > 0.0 and tumblehome > 0.0:
        x *= 1.0 - tumblehome * (cz ** 1.4)

    # Cowling cheek fullness around nostril shoulders (phi ~ +/-0.42*pi)
    if cheek_bulge > 0.0 and ax > 1e-4:
        w = math.exp(-((abs(phi) - 0.42 * math.pi) / 0.45) ** 2)
        x += math.copysign(cheek_bulge * w, sx)

    return Vector((x, y, z))


# ---------------------------------------------------------------------------
# 2. SMOOTH 2D ROUNDED WINDOW CONTOURS & BOOLEAN CUTTERS
# ---------------------------------------------------------------------------

def rounded_poly_2d(corners, radii, segs_per_corner=10):
    """Build a smooth closed 2D polygon with exact circular corner fillets."""
    n = len(corners)
    pts = []
    for i in range(n):
        p_prev = Vector((corners[(i - 1) % n][0], corners[(i - 1) % n][1]))
        p_curr = Vector((corners[i][0], corners[i][1]))
        p_next = Vector((corners[(i + 1) % n][0], corners[(i + 1) % n][1]))
        r = radii[i]
        if r <= 1e-4:
            pts.append((p_curr.x, p_curr.y))
            continue

        d1 = p_prev - p_curr
        d2 = p_next - p_curr
        len1 = d1.length
        len2 = d2.length
        u1 = d1 / len1
        u2 = d2 / len2
        dot = max(-0.999, min(0.999, u1.dot(u2)))
        ang = math.acos(dot)
        if ang < 1e-3 or abs(math.pi - ang) < 1e-3:
            pts.append((p_curr.x, p_curr.y))
            continue

        tan_half = math.tan(ang * 0.5)
        dist = r / tan_half
        max_dist = 0.42 * min(len1, len2)
        if dist > max_dist:
            dist = max_dist
            r = dist * tan_half

        t1 = p_curr + u1 * dist
        t2 = p_curr + u2 * dist
        bis = (u1 + u2).normalized()
        center = p_curr + bis * math.hypot(dist, r)

        a1 = math.atan2(t1.y - center.y, t1.x - center.x)
        a2 = math.atan2(t2.y - center.y, t2.x - center.x)
        da = a2 - a1
        while da > math.pi:
            da -= 2.0 * math.pi
        while da < -math.pi:
            da += 2.0 * math.pi

        for k in range(segs_per_corner + 1):
            a = a1 + da * (k / float(segs_per_corner))
            pts.append((center.x + r * math.cos(a), center.y + r * math.sin(a)))
    return pts


def _offset_poly_2d(pts, offset):
    """Outward normal offset of a 2D closed polygon (CCW or CW auto-detected)."""
    n = len(pts)
    area2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    sign = 1.0 if area2 > 0 else -1.0
    out = []
    for i in range(n):
        p0 = Vector((pts[(i - 1) % n][0], pts[(i - 1) % n][1]))
        p1 = Vector((pts[i][0], pts[i][1]))
        p2 = Vector((pts[(i + 1) % n][0], pts[(i + 1) % n][1]))
        e1 = (p1 - p0)
        e2 = (p2 - p1)
        n1 = Vector((e1.y * sign, -e1.x * sign))
        n2 = Vector((e2.y * sign, -e2.x * sign))
        if n1.length > 1e-8:
            n1.normalize()
        if n2.length > 1e-8:
            n2.normalize()
        navg = n1 + n2
        if navg.length > 1e-6:
            navg.normalize()
            denom = max(0.45, navg.dot(n1))
            pt = p1 + navg * (offset / denom)
        else:
            pt = p1 + n1 * offset
        out.append((pt.x, pt.y))
    return out


def get_window_contours_2d(expand=0.0):
    """
    Return exact 2D (Y, Z) closed polygons for:
      - 'windshield': swept panoramic windshield profile
      - 'door': gullwing door trapezoidal window
      - 'rear': generous rounded D-teardrop rear quarter window
    """
    # 1. Windshield profile in (Y, Z) — top edge stays cleanly above z_top(y)
    # so only the smooth curved roof header, A-pillar, and cowling brow cut skin
    ws_corners = [
        (-2.06, 1.66),
        (-2.06, 1.82),
        (-1.62, 2.12),
        (-1.29, 2.24),
        (-1.24, 1.98),
        (-1.54, 1.495),
        (-1.80, 1.555),
    ]
    ws_radii = [0.03, 0.03, 0.04, 0.015, 0.060, 0.065, 0.06]
    ws_pts = rounded_poly_2d(ws_corners, ws_radii, segs_per_corner=9)

    # 2. Door window (swept trapezoid with gentle arched roofline)
    door_corners = [
        (-1.39, 1.495),
        (-1.12, 1.985),
        (-0.80, 1.995),
        (-0.44, 1.968),
        (-0.56, 1.495),
    ]
    door_radii = [0.055, 0.060, 0.04, 0.055, 0.055]
    door_pts = rounded_poly_2d(door_corners, door_radii, segs_per_corner=10)

    # 3. Rear quarter window (generous rounded D-teardrop following fastback)
    rear_corners = [
        (-0.40, 1.498),
        (-0.28, 1.948),
        ( 0.04, 1.892),
        ( 0.34, 1.775),
        ( 0.50, 1.655),
        ( 0.24, 1.540),
        (-0.10, 1.506),
    ]
    rear_radii = [0.050, 0.052, 0.14, 0.14, 0.068, 0.14, 0.12]
    rear_pts = rounded_poly_2d(rear_corners, rear_radii, segs_per_corner=9)

    if abs(expand) > 1e-6:
        ws_pts = _offset_poly_2d(ws_pts, expand)
        door_pts = _offset_poly_2d(door_pts, expand)
        rear_pts = _offset_poly_2d(rear_pts, expand)

    return {"windshield": ws_pts, "door": door_pts, "rear": rear_pts}


def _make_extruded_x_solid(name, poly_yz, x_min, x_max):
    bm = bmesh.new()
    v_lo = [bm.verts.new((x_min, y, z)) for y, z in poly_yz]
    v_hi = [bm.verts.new((x_max, y, z)) for y, z in poly_yz]
    n = len(poly_yz)
    for i in range(n):
        inext = (i + 1) % n
        bm.faces.new((v_lo[i], v_lo[inext], v_hi[inext], v_hi[i]))
    bm.faces.new(list(reversed(v_lo)))
    bm.faces.new(v_hi)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _make_elliptical_duct_cutter(name, cx, y0, y1, cz, rx, rz, yaw_rad=0.0, n_seg=32):
    bm = bmesh.new()
    r0, r1 = [], []
    ca, sa = math.cos(yaw_rad), math.sin(yaw_rad)
    for i in range(n_seg):
        ang = 2.0 * math.pi * i / n_seg
        lx = rx * math.cos(ang)
        lz = rz * math.sin(ang)
        r0.append(bm.verts.new((cx + lx * ca, y0 - lx * sa, cz + lz)))
        r1.append(bm.verts.new((cx + lx * ca, y1 - lx * sa, cz + lz)))
    for i in range(n_seg):
        inext = (i + 1) % n_seg
        bm.faces.new((r0[i], r0[inext], r1[inext], r1[i]))
    bm.faces.new(list(reversed(r0)))
    bm.faces.new(r1)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _make_chin_scoop_cutter():
    """Manifold rounded-rectangle cutter for lower chin landing-light/induction scoop."""
    bm = bmesh.new()
    corners = [(-0.088, 0.992), (0.088, 0.992), (0.078, 1.055), (-0.078, 1.055)]
    pts = rounded_poly_2d(corners, [0.022, 0.022, 0.020, 0.020], segs_per_corner=6)
    v0 = [bm.verts.new((x, -3.30, z)) for x, z in pts]
    v1 = [bm.verts.new((x * 0.92, -2.92, z + 0.022)) for x, z in pts]
    n = len(pts)
    for i in range(n):
        inext = (i + 1) % n
        bm.faces.new((v0[i], v0[inext], v1[inext], v1[i]))
    bm.faces.new(list(reversed(v0)))
    bm.faces.new(v1)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Tmp_ChinCut_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("Tmp_ChinCut", mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _make_exit_tunnel_cutter():
    """Smooth manifold recess under firewall for cooling exit & twin exhausts."""
    bm = bmesh.new()
    corners = [(-0.185, 0.54), (0.185, 0.54), (0.165, 0.725), (-0.165, 0.725)]
    pts = rounded_poly_2d(corners, [0.03, 0.03, 0.035, 0.035], segs_per_corner=5)
    v0 = [bm.verts.new((x, -2.42, z)) for x, z in pts]
    v1 = [bm.verts.new((x * 0.95, -2.14, z + 0.032)) for x, z in pts]
    v2 = [bm.verts.new((x * 0.85, -1.96, z - 0.015)) for x, z in pts]
    n = len(pts)
    for i in range(n):
        inext = (i + 1) % n
        bm.faces.new((v0[i], v0[inext], v1[inext], v1[i]))
        bm.faces.new((v1[i], v1[inext], v2[inext], v2[i]))
    bm.faces.new(list(reversed(v0)))
    bm.faces.new(v2)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Tmp_ExitCut_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("Tmp_ExitCut", mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _apply_boolean_and_clean(target_obj, cutter_obj, operation='DIFFERENCE'):
    mod = target_obj.modifiers.new("BoolCut", 'BOOLEAN')
    mod.operation = operation
    mod.object = cutter_obj
    solver_items = [i.identifier for i in bpy.types.BooleanModifier.bl_rna.properties["solver"].enum_items]
    for pref in ('EXACT', 'MANIFOLD', 'FLOAT'):
        if pref in solver_items:
            mod.solver = pref
            break
    if hasattr(mod, "use_self"):
        mod.use_self = False

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = target_obj.evaluated_get(depsgraph)
    new_mesh = bpy.data.meshes.new_from_object(eval_obj)
    old_mesh = target_obj.data
    target_obj.modifiers.remove(mod)
    target_obj.data = new_mesh
    bpy.data.meshes.remove(old_mesh)


def apply_custom_normal_transfer(target_obj, master_obj, vg_name="OuterSkin"):
    dt = target_obj.modifiers.new("TransferNormals", 'DATA_TRANSFER')
    dt.object = master_obj
    dt.use_loop_data = True
    dt.data_types_loops = {'CUSTOM_NORMAL'}
    dt_items = [i.identifier for i in bpy.types.DataTransferModifier.bl_rna.properties["loop_mapping"].enum_items]
    for pref in ('POLYINTERP_NEAREST', 'NEAREST_POLYNOR', 'NEAREST_NORMAL'):
        if pref in dt_items:
            dt.loop_mapping = pref
            break
    if vg_name in target_obj.vertex_groups:
        dt.vertex_group = vg_name


# ---------------------------------------------------------------------------
# 3. FUSELAGE BUILDER + WINDOW CUTOUTS + COWLING SCULPTED DETAILS
# ---------------------------------------------------------------------------

def build_fuselage():
    col = get_or_create_collection("SR22_Airframe")

    # Build dense smooth manifold base fuselage (y = -3.30..+3.42)
    ys = []
    # Front nose curve (very dense around spinner & nostril transition)
    for i in range(28):
        t = i / 28.0
        ys.append(lerp(-3.30, -2.20, t ** 1.25))
    # Windshield + Cabin (110 stations ~ 2.4 cm spacing)
    n_cab = 110
    for i in range(n_cab):
        ys.append(lerp(-2.20, 0.80, i / float(n_cab)))
    # Tailcone (48 stations out to rudder hinge at +3.42)
    n_tail = 48
    for i in range(n_tail + 1):
        ys.append(lerp(0.80, 3.42, i / float(n_tail)))

    n_y = len(ys)
    n_phi = 128
    phis = [(-math.pi + 2.0 * math.pi * j / n_phi) for j in range(n_phi)]

    bm = bmesh.new()
    grid_verts = [[None] * n_phi for _ in range(n_y)]
    for iy, y in enumerate(ys):
        for ip, phi in enumerate(phis):
            grid_verts[iy][ip] = bm.verts.new(fuselage_point(y, phi))
    bm.verts.ensure_lookup_table()

    for iy in range(n_y - 1):
        for ip in range(n_phi):
            ip_next = (ip + 1) % n_phi
            bm.faces.new((
                grid_verts[iy][ip],
                grid_verts[iy][ip_next],
                grid_verts[iy + 1][ip_next],
                grid_verts[iy + 1][ip],
            ))

    # Close tailcone cleanly at rudder hinge y = +3.42
    tail_ring = grid_verts[-1]
    tail_center = bm.verts.new(Vector((0.0, 3.43, 1.28)))
    for ip in range(n_phi):
        ip_next = (ip + 1) % n_phi
        bm.faces.new((tail_ring[ip], tail_ring[ip_next], tail_center))

    # Close nose cowling front face behind spinner (spinner r = 0.190 at y = -3.30, z = 1.30)
    nose_ring = grid_verts[0]
    inner_nose = []
    for phi in phis:
        inner_nose.append(bm.verts.new(Vector((0.186 * math.sin(phi), -3.285, 1.300 + 0.186 * math.cos(phi)))))
    for ip in range(n_phi):
        ip_next = (ip + 1) % n_phi
        bm.faces.new((inner_nose[ip], inner_nose[ip_next], nose_ring[ip_next], nose_ring[ip]))
    nose_cap = bm.verts.new(Vector((0.0, -3.27, 1.300)))
    for ip in range(n_phi):
        ip_next = (ip + 1) % n_phi
        bm.faces.new((nose_cap, inner_nose[ip_next], inner_nose[ip]))

    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Save uncut Master copy for Custom Normal Transfer & Flush Glazing
    master_mesh = bpy.data.meshes.new("SR22_Fuselage_Master_Mesh")
    bm.to_mesh(master_mesh)
    set_smooth_mesh(master_mesh)
    master_obj = bpy.data.objects.new("SR22_Fuselage_Master", master_mesh)
    link_to_root(master_obj, col)
    master_obj.hide_viewport = True
    master_obj.hide_render = True

    # Working fuselage copy for exact Boolean cutouts
    fus_mesh = bpy.data.meshes.new("SR22_Fuselage_Mesh")
    bm.to_mesh(fus_mesh)
    bm.free()
    set_smooth_mesh(fus_mesh)
    fus_obj = bpy.data.objects.new("SR22_Fuselage", fus_mesh)
    link_to_root(fus_obj, col)

    # Tag materials so Boolean EXACT marks window cut faces (idx=1) and cowling duct faces (idx=2)
    mat_skin = bpy.data.materials.get("__TEMP_SKIN__") or bpy.data.materials.new("__TEMP_SKIN__")
    mat_wcut = bpy.data.materials.get("__TEMP_WIN_CUT__") or bpy.data.materials.new("__TEMP_WIN_CUT__")
    mat_ccut = bpy.data.materials.get("__TEMP_COWL_CUT__") or bpy.data.materials.new("__TEMP_COWL_CUT__")
    fus_obj.data.materials.clear()
    fus_obj.data.materials.append(mat_skin)
    fus_obj.data.materials.append(mat_wcut)
    fus_obj.data.materials.append(mat_ccut)
    for p in fus_obj.data.polygons:
        p.material_index = 0

    # Create window cutters & cowling cavity cutters
    contours = get_window_contours_2d(expand=0.0)
    win_cutters = [
        _make_extruded_x_solid("Tmp_WinCut_WS", contours["windshield"], -0.82, 0.82),
        _make_extruded_x_solid("Tmp_WinCut_Door_L", contours["door"], 0.18, 0.90),
        _make_extruded_x_solid("Tmp_WinCut_Door_R", contours["door"], -0.90, -0.18),
        _make_extruded_x_solid("Tmp_WinCut_Rear_L", contours["rear"], 0.14, 0.85),
        _make_extruded_x_solid("Tmp_WinCut_Rear_R", contours["rear"], -0.85, -0.14),
    ]
    for wc in win_cutters:
        wc.data.materials.append(mat_wcut)

    cowl_cutters = [
        _make_elliptical_duct_cutter("Tmp_Nostril_L", 0.240, -3.45, -3.14, 1.325, 0.048, 0.042, yaw_rad=math.radians(6.0)),
        _make_elliptical_duct_cutter("Tmp_Nostril_R", -0.240, -3.45, -3.14, 1.325, 0.048, 0.042, yaw_rad=math.radians(-6.0)),
        _make_chin_scoop_cutter(),
        _make_exit_tunnel_cutter(),
    ]
    for cc in cowl_cutters:
        cc.data.materials.append(mat_ccut)

    # Cut windows + cowling openings via exact Boolean
    for cut in win_cutters + cowl_cutters:
        _apply_boolean_and_clean(fus_obj, cut, operation='DIFFERENCE')

    # Delete window cutter interior faces (material_index == 1) cleanly
    bm_post = bmesh.new()
    bm_post.from_mesh(fus_obj.data)
    bm_post.verts.ensure_lookup_table()
    bm_post.faces.ensure_lookup_table()

    to_delete = [f for f in bm_post.faces if f.material_index == 1]
    if to_delete:
        bmesh.ops.delete(bm_post, geom=to_delete, context='FACES')
        loose_v = [v for v in bm_post.verts if not v.link_faces]
        if loose_v:
            bmesh.ops.delete(bm_post, geom=loose_v, context='VERTS')

    bm_post.verts.ensure_lookup_table()
    bm_post.edges.ensure_lookup_table()
    bm_post.faces.ensure_lookup_table()

    # Mark outer skin vertices (faces with material_index == 0) for Custom Normal Transfer
    outer_vert_indices = {v.index for f in bm_post.faces if f.material_index == 0 for v in f.verts}

    # Extrude crisp window boundary loops inward by 12 mm for realistic composite wall thickness
    win_boundary_edges = [
        e for e in bm_post.edges
        if len(e.link_faces) == 1 and -2.12 < e.verts[0].co.y < 0.65 and e.verts[0].co.z > 1.44
    ]
    if win_boundary_edges:
        res = bmesh.ops.extrude_edge_only(bm_post, edges=win_boundary_edges)
        ex_verts = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
        for v in ex_verts:
            _, zt, zb, _, _, _, _ = fuselage_section_params(v.co.y)
            zc = 0.5 * (zt + zb)
            inw = Vector((-v.co.x, 0.0, zc - v.co.z))
            if inw.length > 1e-5:
                inw.normalize()
                v.co += inw * 0.012
        # Tag newly extruded sill rim faces as material_index = 0 (painted cabin frame edge)
        for g in res["geom"]:
            if isinstance(g, bmesh.types.BMFace):
                g.material_index = 0

    bmesh.ops.recalc_face_normals(bm_post, faces=bm_post.faces)
    bm_post.to_mesh(fus_obj.data)
    bm_post.free()
    set_smooth_mesh(fus_obj.data)

    # Create OuterSkin vertex group and apply live DATA_TRANSFER of smooth custom normals
    vg = fus_obj.vertex_groups.new(name="OuterSkin")
    if outer_vert_indices:
        vg.add(list(outer_vert_indices), 1.0, 'REPLACE')
    apply_custom_normal_transfer(fus_obj, master_obj, vg_name="OuterSkin")

    # Remove temporary Boolean cutters & temp materials
    for cut in win_cutters + cowl_cutters:
        mesh_c = cut.data
        bpy.data.objects.remove(cut, do_unlink=True)
        bpy.data.meshes.remove(mesh_c)

    # Build separate sculpted dark intake inserts, side cowling cooling scoops, and CAPS hatch
    build_cowling_details(col)
    return fus_obj


def build_cowling_details(col):
    # 1. Twin Nostril Cooling Intake Liners, Rolled Bezels & Louver Slats (dark)
    bm = bmesh.new()
    for side in (-1.0, 1.0):
        cx = side * 0.240
        cz = 1.325
        yaw = math.radians(side * 6.0)
        ca, sa = math.cos(yaw), math.sin(yaw)
        n_ring = 32
        outer_r, lip_r, inner_r, deep_r = [], [], [], []
        for i in range(n_ring):
            ang = 2.0 * math.pi * i / n_ring
            lx = 0.049 * math.cos(ang)
            lz = 0.043 * math.sin(ang)
            # Slightly follow nose curvature
            vy = -3.268 + 0.025 * (abs(lx) / 0.049)
            for lst, sc, dy in ((outer_r, 1.18, 0.042), (lip_r, 1.02, -0.002), (inner_r, 0.84, 0.008), (deep_r, 0.72, 0.115)):
                px = cx + (lx * sc) * ca
                py = vy + dy - (lx * sc) * sa
                pz = cz + lz * sc
                lst.append(bm.verts.new((px, py, pz)))
        for i in range(n_ring):
            inext = (i + 1) % n_ring
            bm.faces.new((outer_r[i], outer_r[inext], lip_r[inext], lip_r[i]))
            bm.faces.new((lip_r[i], lip_r[inext], inner_r[inext], inner_r[i]))
            bm.faces.new((inner_r[i], inner_r[inext], deep_r[inext], deep_r[i]))
        bm.faces.new(list(reversed(deep_r)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m_in = bpy.data.meshes.new("SR22_Cowling_Intakes_Mesh")
    bm.to_mesh(m_in)
    bm.free()
    set_smooth_mesh(m_in)
    link_to_root(bpy.data.objects.new("SR22_Cowling_Intakes", m_in), col)

    # 2. Recessed Dark Chin Scoop & Exit Tunnel Backings
    bm_sc = bmesh.new()
    # Chin scoop recessed inner sleeve + dark backplate
    corners = [(-0.084, 0.996), (0.084, 0.996), (0.074, 1.052), (-0.074, 1.052)]
    pts = rounded_poly_2d(corners, [0.020, 0.020, 0.018, 0.018], segs_per_corner=5)
    v_f = [bm_sc.verts.new((x * 0.96, -3.14, z + 0.006)) for x, z in pts]
    v_b = [bm_sc.verts.new((x * 0.86, -2.96, z + 0.020)) for x, z in pts]
    for i in range(len(pts)):
        inext = (i + 1) % len(pts)
        bm_sc.faces.new((v_f[i], v_f[inext], v_b[inext], v_b[i]))
    bm_sc.faces.new(v_b)
    bmesh.ops.recalc_face_normals(bm_sc, faces=bm_sc.faces)
    m_sc = bpy.data.meshes.new("SR22_Chin_Scoop_Liner_Mesh")
    bm_sc.to_mesh(m_sc)
    bm_sc.free()
    set_smooth_mesh(m_sc)
    link_to_root(bpy.data.objects.new("SR22_Chin_Scoop_Liner", m_sc), col)

    # 3. Twin Side Cowling Triangular NACA Cooling Scoops (Y = -2.84..-2.58, Z = 1.21..1.26)
    bm_side = bmesh.new()
    for side in (-1.0, 1.0):
        # Triangular wedge flush-recessed onto cowling cheek
        y_pts = [-2.84, -2.74, -2.60]
        half_hs = [0.006, 0.016, 0.024]
        insets = [0.001, 0.006, 0.015]
        cols_v = []
        for y, hh, ins in zip(y_pts, half_hs, insets):
            col_v = []
            for tz in (-1.0, 0.0, 1.0):
                z = 1.235 + tz * hh
                _, zt, zb, _, _, _, _ = fuselage_section_params(y)
                zc = 0.5 * (zt + zb)
                phi = side * math.acos(max(-0.99, min(0.99, (z - zc) / (0.5 * (zt - zb)))))
                p = fuselage_point(y, phi)
                # Slightly proud dark louver frame outside, recessed pocket inside
                shift = 0.0015 if abs(tz) > 0.5 else -ins
                p.x += side * shift
                col_v.append(bm_side.verts.new(p))
            cols_v.append(col_v)
        for i in range(2):
            for j in range(2):
                bm_side.faces.new((cols_v[i][j], cols_v[i + 1][j], cols_v[i + 1][j + 1], cols_v[i][j + 1]))
        # Close aft vertical intake step
        bm_side.faces.new((cols_v[2][0], cols_v[2][1], cols_v[2][2]))
    bmesh.ops.recalc_face_normals(bm_side, faces=bm_side.faces)
    m_side = bpy.data.meshes.new("SR22_Cowling_SideVents_Mesh")
    bm_side.to_mesh(m_side)
    bm_side.free()
    set_smooth_mesh(m_side)
    link_to_root(bpy.data.objects.new("SR22_Cowling_SideVents", m_side), col)

    # 4. CAPS Parachute Hatch Cover Panel conformal to upper dorsal spine (Y = +0.62..+1.16)
    bm_caps = bmesh.new()
    ny, nx = 10, 12
    caps_grid = []
    for iy in range(ny + 1):
        ty = iy / float(ny)
        y = lerp(0.62, 1.16, ty)
        row = []
        for ix in range(nx + 1):
            tx = -1.0 + 2.0 * ix / float(nx)
            phi = tx * 0.24
            pt = fuselage_point(y, phi)
            edge_dist = min(ty, 1.0 - ty, (1.0 - abs(tx)) * 0.5)
            lift = 0.0022 * min(1.0, edge_dist * 8.0)
            row.append(bm_caps.verts.new(pt + Vector((0.0, 0.0, lift))))
        caps_grid.append(row)
    for iy in range(ny):
        for ix in range(nx):
            bm_caps.faces.new((caps_grid[iy][ix], caps_grid[iy][ix + 1], caps_grid[iy + 1][ix + 1], caps_grid[iy + 1][ix]))
    bmesh.ops.recalc_face_normals(bm_caps, faces=bm_caps.faces)
    m_caps = bpy.data.meshes.new("SR22_CAPS_Hatch_Mesh")
    bm_caps.to_mesh(m_caps)
    bm_caps.free()
    set_smooth_mesh(m_caps)
    link_to_root(bpy.data.objects.new("SR22_CAPS_Hatch", m_caps), col)


# ---------------------------------------------------------------------------
# 4. AIRFOILS & MAIN WINGS, 3 FLAP BRACKETS, PURE-WHITE WINGTIPS
# ---------------------------------------------------------------------------

def naca4_loop(m_camber, p_pos, thickness, n_half=28, droop_le=0.0):
    betas = [math.pi * i / n_half for i in range(n_half + 1)]
    xs = [0.5 * (1.0 - math.cos(b)) for b in betas]
    upper, lower = [], []
    for x in xs:
        yt = 5.0 * thickness * (
            0.2969 * math.sqrt(max(0.0, x))
            - 0.1260 * x
            - 0.3516 * x ** 2
            + 0.2843 * x ** 3
            - 0.1036 * x ** 4
        )
        if m_camber > 0.0 and p_pos > 0.0:
            if x < p_pos:
                yc = (m_camber / (p_pos ** 2)) * (2.0 * p_pos * x - x ** 2)
                dyc = (2.0 * m_camber / (p_pos ** 2)) * (p_pos - x)
            else:
                yc = (m_camber / ((1.0 - p_pos) ** 2)) * ((1.0 - 2.0 * p_pos) + 2.0 * p_pos * x - x ** 2)
                dyc = (2.0 * m_camber / ((1.0 - p_pos) ** 2)) * (p_pos - x)
            theta = math.atan(dyc)
        else:
            yc = 0.0
            theta = 0.0

        if droop_le != 0.0 and x < 0.30:
            yc -= droop_le * ((1.0 - x / 0.30) ** 2.0)

        upper.append((x - yt * math.sin(theta), yc + yt * math.cos(theta)))
        lower.append((x + yt * math.sin(theta), yc - yt * math.cos(theta)))

    return list(reversed(upper[1:])) + lower


def wing_station_geometry(x_abs):
    """
    Returns (y_le, y_te, z_base, m_camber, thickness, droop, twist_deg) at span |x|.
    Dihedral = 5.5 deg starting from root |x| = 0.52 m at z = 0.78 m.
    NASA cuff step occurs cleanly at |x| = 3.15..3.21 m.
    """
    dihedral_tan = math.tan(math.radians(5.5))
    z_base = 0.78 + max(0.0, x_abs - 0.52) * dihedral_tan

    t_span = max(0.0, min(1.0, (x_abs - 0.52) / (5.38 - 0.52)))
    y_te = lerp(0.22, -0.14, t_span)
    y_le_inboard = lerp(-1.28, -0.94, t_span)
    y_le_cuff = y_le_inboard - 0.080

    if x_abs <= 3.15:
        y_le = y_le_inboard
        droop = 0.0
    elif x_abs < 3.21:
        tc = smoothstep((x_abs - 3.15) / (3.21 - 3.15))
        y_le = lerp(y_le_inboard, y_le_cuff, tc)
        droop = lerp(0.0, 0.009, tc)
    else:
        y_le = y_le_cuff
        droop = 0.009

    thickness = lerp(0.135, 0.115, t_span)
    m_camber = lerp(0.022, 0.017, t_span)
    twist_deg = lerp(1.5, -1.5, t_span)
    return y_le, y_te, z_base, m_camber, thickness, droop, twist_deg


def build_wing_half(side, col):
    tag = "Left" if side > 0 else "Right"
    x_stations = [
        0.48, 0.56, 0.68, 0.72, 1.10, 1.65, 2.25, 2.85, 3.04,
        3.08, 3.15, 3.18, 3.21, 3.35, 3.90, 4.45, 5.00, 5.32, 5.35, 5.38
    ]

    bm = bmesh.new()
    rings = []
    for x_abs in x_stations:
        y_le, y_te, z_base, mc, th, droop, twist_deg = wing_station_geometry(x_abs)
        chord = y_te - y_le
        twist_rad = math.radians(twist_deg)
        in_flap = (0.72 <= x_abs <= 3.04)
        in_ail = (3.08 <= x_abs <= 5.32)

        pts = naca4_loop(mc, 0.40, th, n_half=26, droop_le=droop)
        ring = []
        for s, zn in pts:
            if in_flap:
                s_use = min(s, 0.73)
                if s > 0.73:
                    zn *= 0.72
            elif in_ail:
                s_use = min(s, 0.76)
                if s > 0.76:
                    zn *= 0.75
            else:
                s_use = s

            dx_c = (s_use - 0.25) * chord
            dz_c = zn * chord
            dy = dx_c * math.cos(twist_rad) + dz_c * math.sin(twist_rad)
            dz = -dx_c * math.sin(twist_rad) + dz_c * math.cos(twist_rad)
            ring.append(bm.verts.new((side * x_abs, y_le + 0.25 * chord + dy, z_base + dz)))
        rings.append(ring)

    n_pts = len(rings[0])
    for i in range(len(rings) - 1):
        for j in range(n_pts):
            jn = (j + 1) % n_pts
            bm.faces.new((rings[i][j], rings[i][jn], rings[i + 1][jn], rings[i + 1][j]))
    bm.faces.new(rings[0])
    bm.faces.new(list(reversed(rings[-1])))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"SR22_Wing_{tag}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    set_smooth_mesh(mesh)
    link_to_root(bpy.data.objects.new(f"SR22_Wing_{tag}", mesh), col)

    # Slotted Flap & Aileron
    build_control_surface_wing(f"SR22_Flap_{tag}", side, 0.73, 3.03, 0.745, col, deflect_deg=1.5)
    build_control_surface_wing(f"SR22_Aileron_{tag}", side, 3.09, 5.31, 0.775, col, deflect_deg=0.0)

    # 3 Prominent Triangular White Flap Hinge Brackets + 1 Aileron Hinge Bracket
    bracket_specs = [
        (0.96, 0.080, 0.018, "FlapBracket_1"),
        (1.88, 0.075, 0.016, "FlapBracket_2"),
        (2.86, 0.070, 0.015, "FlapBracket_3"),
        (4.15, 0.045, 0.012, "AilBracket_1"),
    ]
    for fx, drop_h, half_t, btag in bracket_specs:
        build_flap_hinge_bracket(f"SR22_{btag}_{tag}", side, fx, drop_h, half_t, col)

    # Pure-White Sculpted Cirrus G3/G5 Wingtip + Karman Fillet
    build_cirrus_wingtip(side, tag, col)
    build_wing_fillet(side, tag, col)


def build_flap_hinge_bracket(name, side, x_abs, drop_h, half_t, col):
    """Triangular white underside flap/aileron hinge bracket matching reference photos."""
    y_le, y_te, z_base, _, th, _, _ = wing_station_geometry(x_abs)
    chord = y_te - y_le
    z_bot = z_base - 0.35 * th * chord
    y_fwd = y_le + 0.62 * chord
    y_tip = y_le + 0.76 * chord
    y_aft = y_le + 0.85 * chord

    bm = bmesh.new()
    # Streamlined fin lofted vertically from wing underside down to rounded bottom tip
    profiles = [
        (z_bot + 0.015, y_fwd, y_aft, half_t),
        (z_bot - 0.45 * drop_h, lerp(y_fwd, y_tip, 0.45), lerp(y_aft, y_tip, 0.35), half_t * 0.78),
        (z_bot - 0.88 * drop_h, y_tip - 0.028, y_tip + 0.024, half_t * 0.52),
        (z_bot - drop_h, y_tip - 0.014, y_tip + 0.012, half_t * 0.25),
    ]
    rings = []
    n_c = 12
    for zp, y0, y1, ht in profiles:
        yc = 0.5 * (y0 + y1)
        ry = 0.5 * (y1 - y0)
        ring = []
        for ic in range(n_c):
            ang = 2.0 * math.pi * ic / n_c
            ring.append(bm.verts.new((side * x_abs + ht * math.cos(ang), yc + ry * math.sin(ang), zp)))
        rings.append(ring)

    for i in range(len(rings) - 1):
        for j in range(n_c):
            jn = (j + 1) % n_c
            bm.faces.new((rings[i][j], rings[i][jn], rings[i + 1][jn], rings[i + 1][j]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(m)
    bm.free()
    set_smooth_mesh(m)
    link_to_root(bpy.data.objects.new(name, m), col)


def build_control_surface_wing(name, side, x_start, x_end, s_start, col, deflect_deg=0.0):
    bm = bmesh.new()
    xs = [lerp(x_start, x_end, i / 12.0) for i in range(13)]
    rings = []
    deflect_rad = math.radians(deflect_deg)
    for x_abs in xs:
        y_le, y_te, z_base, mc, th, droop, twist_deg = wing_station_geometry(x_abs)
        chord = y_te - y_le
        twist_rad = math.radians(twist_deg) + deflect_rad
        pts = naca4_loop(mc, 0.40, th, n_half=24, droop_le=droop)
        upper_pts = [(s, z) for s, z in pts[:len(pts) // 2] if s >= s_start]
        lower_pts = [(s, z) for s, z in pts[len(pts) // 2:] if s >= s_start]
        z_top = upper_pts[-1][1] if upper_pts else 0.02
        z_bot = lower_pts[0][1] if lower_pts else -0.02
        z_mid = 0.5 * (z_top + z_bot)
        z_rad = 0.5 * (z_top - z_bot)
        nose_arc = [
            (s_start - 0.014 * math.cos(math.pi * 0.5 - math.pi * k / 6.0),
             z_mid + z_rad * math.sin(math.pi * 0.5 - math.pi * k / 6.0))
            for k in range(1, 6)
        ]
        loop = upper_pts + nose_arc + lower_pts
        y_hinge = y_le + s_start * chord
        z_hinge = z_base + z_mid * chord
        ring = []
        for s, zn in loop:
            dx = (s - s_start) * chord
            dz = (zn - z_mid) * chord
            ry = dx * math.cos(twist_rad) + dz * math.sin(twist_rad)
            rz = -dx * math.sin(twist_rad) + dz * math.cos(twist_rad)
            ring.append(bm.verts.new((side * x_abs, y_hinge + ry, z_hinge + rz)))
        rings.append(ring)

    n_pts = len(rings[0])
    for i in range(len(rings) - 1):
        for j in range(n_pts):
            jn = (j + 1) % n_pts
            bm.faces.new((rings[i][j], rings[i][jn], rings[i + 1][jn], rings[i + 1][j]))
    bm.faces.new(rings[0])
    bm.faces.new(list(reversed(rings[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    set_smooth_mesh(mesh)
    link_to_root(bpy.data.objects.new(name, mesh), col)


def build_cirrus_wingtip(side, tag, col):
    """
    Pure-white sculpted Cirrus G3/G5 wingtip from |x| = 5.38 to 5.84:
    subtle ~8.5 cm upward flare and sleek swept tip with LED recognition recess.
    """
    bm = bmesh.new()
    base_y_le, base_y_te, base_z, mc, th, droop, _ = wing_station_geometry(5.38)
    base_chord = base_y_te - base_y_le
    pts_base = naca4_loop(mc, 0.40, th, n_half=24, droop_le=droop)

    n_tip = 12
    rings = []
    for it in range(n_tip + 1):
        t = it / float(n_tip)
        x_abs = lerp(5.38, 5.84, math.sin(t * math.pi * 0.5) ** 0.88)
        z_off = 0.085 * (t ** 1.65)
        chord = lerp(base_chord, 0.34, t ** 1.15)
        y_le = lerp(base_y_le, base_y_te - 0.34, t ** 1.18)
        cant = math.radians(18.0 * (t ** 1.4))
        scale_t = lerp(1.0, 0.58, t ** 1.4)
        ring = []
        for s, zn in pts_base:
            dx = s * chord
            dz = zn * chord * scale_t
            lx = -dz * math.sin(cant)
            lz = dz * math.cos(cant)
            ring.append(bm.verts.new((side * (x_abs + lx), y_le + dx, base_z + z_off + lz)))
        rings.append(ring)

    n_pts = len(rings[0])
    for i in range(n_tip):
        for j in range(n_pts):
            jn = (j + 1) % n_pts
            bm.faces.new((rings[i][j], rings[i][jn], rings[i + 1][jn], rings[i + 1][j]))
    bm.faces.new(rings[0])
    bm.faces.new(list(reversed(rings[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"SR22_Wingtip_{tag}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    set_smooth_mesh(mesh)
    link_to_root(bpy.data.objects.new(f"SR22_Wingtip_{tag}", mesh), col)


def build_wing_fillet(side, tag, col):
    bm = bmesh.new()
    n_y = 26
    n_arc = 10
    grid = []
    y_le_r, y_te_r, z_base_r, mc_r, th_r, _, twist_r = wing_station_geometry(0.62)
    chord_r = y_te_r - y_le_r
    tw_rad = math.radians(twist_r)
    for iy in range(n_y + 1):
        ty = iy / float(n_y)
        y = lerp(-1.32, 0.22, ty)
        rx, _, _, _, _, _, _ = fuselage_section_params(y)
        s = max(0.0, min(1.0, (y - y_le_r) / chord_r))
        th_z = 5.0 * th_r * chord_r * (
            0.2969 * math.sqrt(max(0.0, s)) - 0.126 * s - 0.3516 * s ** 2 + 0.2843 * s ** 3 - 0.1036 * s ** 4
        )
        dx_c = (s - 0.25) * chord_r
        z_wing = z_base_r - dx_c * math.sin(tw_rad) + th_z * math.cos(tw_rad) - 0.004

        env = math.sin(math.pi * ty) ** 0.90
        fillet_w = 0.105 * env
        fillet_h = 0.095 * env
        row = []
        for ia in range(n_arc + 1):
            ang = (ia / float(n_arc)) * math.pi * 0.5
            dx = (1.0 - math.sin(ang)) * fillet_w
            dz = (1.0 - math.cos(ang)) * fillet_h
            row.append(bm.verts.new((side * (rx * 0.88 + dx), y, z_wing + dz)))
        grid.append(row)

    for iy in range(n_y):
        for ia in range(n_arc):
            bm.faces.new((grid[iy][ia], grid[iy][ia + 1], grid[iy + 1][ia + 1], grid[iy + 1][ia]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"SR22_WingFillet_{tag}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    set_smooth_mesh(mesh)
    link_to_root(bpy.data.objects.new(f"SR22_WingFillet_{tag}", mesh), col)


# ---------------------------------------------------------------------------
# 5. SEAMLESS EMPENNAGE (HSTAB, ELEVATORS, VSTAB + DORSAL FILLET, RUDDER, TIE-DOWN)
#    (NO VENTRAL FIN!)
# ---------------------------------------------------------------------------

def build_empennage(col):
    pts_sym = naca4_loop(0.0, 0.0, 0.09, n_half=22)

    # --- A. Horizontal Stabilizer (span 3.93 m: x = -1.965..+1.965, z = 1.25 m) ---
    def hstab_params(x_abs):
        t = max(0.0, min(1.0, x_abs / 1.88))
        return lerp(2.75, 2.98, t), lerp(3.51, 3.46, t)

    bm_hs = bmesh.new()
    xs_hs = [-1.965, -1.92, -1.86, -1.50, -0.95, -0.45, -0.13, 0.0, 0.13, 0.45, 0.95, 1.50, 1.86, 1.92, 1.965]
    rings_hs = []
    for x in xs_hs:
        xa = abs(x)
        y_le, y_te = hstab_params(xa)
        if xa > 1.86:
            tt = (xa - 1.86) / (1.965 - 1.86)
            sc = math.sqrt(max(0.05, 1.0 - tt ** 2))
            ym = 0.5 * (y_le + y_te)
            chord = (y_te - y_le) * sc
            y_le = ym - 0.5 * chord
            z_scale = sc
        else:
            chord = y_te - y_le
            z_scale = 1.0

        cut_te = (0.13 <= xa <= 1.85)
        ring = []
        for s, zn in pts_sym:
            s_use = min(s, 0.65) if cut_te else s
            if cut_te and s > 0.65:
                zn *= 0.82
            ring.append(bm_hs.verts.new((x, y_le + s_use * chord, 1.25 + zn * chord * z_scale)))
        rings_hs.append(ring)

    n_pts = len(rings_hs[0])
    for i in range(len(rings_hs) - 1):
        for j in range(n_pts):
            jn = (j + 1) % n_pts
            bm_hs.faces.new((rings_hs[i][j], rings_hs[i][jn], rings_hs[i + 1][jn], rings_hs[i + 1][j]))
    bm_hs.faces.new(rings_hs[0])
    bm_hs.faces.new(list(reversed(rings_hs[-1])))
    bmesh.ops.recalc_face_normals(bm_hs, faces=bm_hs.faces)
    m_hs = bpy.data.meshes.new("SR22_HStab_Mesh")
    bm_hs.to_mesh(m_hs)
    bm_hs.free()
    set_smooth_mesh(m_hs)
    link_to_root(bpy.data.objects.new("SR22_HStab", m_hs), col)

    # --- B. Discrete Elevators (Left & Right) + Starboard Trim Tab ---
    for side, tag in ((1.0, "Left"), (-1.0, "Right")):
        bm_el = bmesh.new()
        ex_list = [lerp(0.14, 1.85, i / 10.0) for i in range(11)]
        rings_el = []
        for xa in ex_list:
            y_le, y_te = hstab_params(xa)
            chord = y_te - y_le
            upper = [(s, z) for s, z in pts_sym[:len(pts_sym) // 2] if s >= 0.665]
            lower = [(s, z) for s, z in pts_sym[len(pts_sym) // 2:] if s >= 0.665]
            z_rad = 0.5 * (upper[-1][1] - lower[0][1])
            nose = [(0.665 - 0.014 * math.cos(math.pi * 0.5 - math.pi * k / 6.0),
                     z_rad * math.sin(math.pi * 0.5 - math.pi * k / 6.0)) for k in range(1, 6)]
            loop = upper + nose + lower
            ring = []
            for s, zn in loop:
                s_use = min(s, 0.86) if (side < 0 and 0.35 <= xa <= 1.10) else s
                ring.append(bm_el.verts.new((side * xa, y_le + s_use * chord, 1.25 + zn * chord)))
            rings_el.append(ring)
        n_ep = len(rings_el[0])
        for i in range(len(rings_el) - 1):
            for j in range(n_ep):
                jn = (j + 1) % n_ep
                bm_el.faces.new((rings_el[i][j], rings_el[i][jn], rings_el[i + 1][jn], rings_el[i + 1][j]))
        bm_el.faces.new(rings_el[0])
        bm_el.faces.new(list(reversed(rings_el[-1])))
        bmesh.ops.recalc_face_normals(bm_el, faces=bm_el.faces)
        m_el = bpy.data.meshes.new(f"SR22_Elevator_{tag}_Mesh")
        bm_el.to_mesh(m_el)
        bm_el.free()
        set_smooth_mesh(m_el)
        link_to_root(bpy.data.objects.new(f"SR22_Elevator_{tag}", m_el), col)

    bm_tt = bmesh.new()
    rings_tt = []
    for x in (-1.09, -0.72, -0.36):
        y_le, y_te = hstab_params(abs(x))
        chord = y_te - y_le
        upper = [(s, z) for s, z in pts_sym[:len(pts_sym) // 2] if s >= 0.875]
        lower = [(s, z) for s, z in pts_sym[len(pts_sym) // 2:] if s >= 0.875]
        rings_tt.append([bm_tt.verts.new((x, y_le + s * chord, 1.25 + z * chord)) for s, z in (upper + lower)])
    n_tp = len(rings_tt[0])
    for i in range(len(rings_tt) - 1):
        for j in range(n_tp):
            jn = (j + 1) % n_tp
            bm_tt.faces.new((rings_tt[i][j], rings_tt[i][jn], rings_tt[i + 1][jn], rings_tt[i + 1][j]))
    bm_tt.faces.new(rings_tt[0])
    bm_tt.faces.new(list(reversed(rings_tt[-1])))
    bmesh.ops.recalc_face_normals(bm_tt, faces=bm_tt.faces)
    m_tt = bpy.data.meshes.new("SR22_Elevator_TrimTab_Mesh")
    bm_tt.to_mesh(m_tt)
    bm_tt.free()
    set_smooth_mesh(m_tt)
    link_to_root(bpy.data.objects.new("SR22_Elevator_TrimTab", m_tt), col)

    # --- C. Seamless Vertical Stabilizer + Dorsal Fillet + Top Tip Cap (Z = 1.24..2.72) ---
    def vstab_hinge_y(z):
        # Straight hinge line from (3.34, 0.97) through (3.44, 1.33) to (3.82, 2.57)
        return lerp(3.34, 3.82, (z - 0.97) / (2.57 - 0.97))

    def vstab_full_te_y(z):
        # Full virtual trailing edge (for symmetric airfoil sizing)
        return lerp(3.84, 4.20, (z - 0.97) / (2.72 - 0.97))

    def vstab_le_y(z):
        if z < 1.56:
            return lerp(2.08, 2.74, max(0.0, (z - 1.24) / (1.56 - 1.24)) ** 0.50)
        elif z <= 1.76:
            t = smoothstep((z - 1.56) / (1.76 - 1.56))
            return lerp(2.74, 2.91, t)
        elif z <= 2.53:
            t = (z - 1.76) / (2.53 - 1.76)
            return lerp(2.91, 3.46, t)
        else:
            t = max(0.0, min(1.0, (z - 2.53) / (2.72 - 2.53)))
            ang = t * math.pi * 0.5
            return lerp(3.46, 3.68, 1.0 - math.cos(ang))

    bm_vs = bmesh.new()
    zs_vs = [1.24, 1.34, 1.44, 1.56, 1.66, 1.78, 1.98, 2.22, 2.45, 2.53, 2.572, 2.578, 2.62, 2.67, 2.70, 2.72]
    rings_vs = []
    for z in zs_vs:
        y_le = vstab_le_y(z)
        y_te = vstab_full_te_y(z)
        y_hinge = vstab_hinge_y(z)
        chord_full = max(0.25, y_te - y_le)
        in_rudder_cut = (z <= 2.573)
        s_hinge = max(0.45, min(0.75, (y_hinge - y_le) / chord_full))

        # Thick root blending cleanly into tailcone width below Z = 1.60
        rx_scale = 1.0
        if z < 1.60:
            rx_scale = lerp(0.95, 1.0, smoothstep((z - 1.24) / (1.60 - 1.24)))

        # Gently round thickness right at top edge Z=2.72
        top_thin = 1.0
        if z > 2.66:
            tt = (z - 2.66) / (2.72 - 2.66)
            top_thin = lerp(1.0, 0.35, tt * tt)

        ring = []
        for s, xn in pts_sym:
            if in_rudder_cut and s > s_hinge:
                s_use = s_hinge
                xn_use = xn * 0.85
            else:
                s_use = s
                xn_use = xn
            ring.append(bm_vs.verts.new((xn_use * chord_full * rx_scale * top_thin, y_le + s_use * chord_full, z)))
        rings_vs.append(ring)

    n_vp = len(rings_vs[0])
    for i in range(len(rings_vs) - 1):
        for j in range(n_vp):
            jn = (j + 1) % n_vp
            bm_vs.faces.new((rings_vs[i][j], rings_vs[i][jn], rings_vs[i + 1][jn], rings_vs[i + 1][j]))
    bm_vs.faces.new(rings_vs[0])
    bm_vs.faces.new(list(reversed(rings_vs[-1])))
    bmesh.ops.recalc_face_normals(bm_vs, faces=bm_vs.faces)
    m_vs = bpy.data.meshes.new("SR22_VStab_Mesh")
    bm_vs.to_mesh(m_vs)
    bm_vs.free()
    set_smooth_mesh(m_vs)
    link_to_root(bpy.data.objects.new("SR22_VStab", m_vs), col)

    # --- D. Discrete Rudder with Rounded White Bottom Corner (Z = 0.97..2.568) ---
    bm_rd = bmesh.new()
    zs_rd = [0.97, 0.99, 1.04, 1.12, 1.33, 1.60, 1.90, 2.22, 2.568]
    rings_rd = []
    for z in zs_rd:
        y_le_v = vstab_le_y(z)
        y_te_v = vstab_full_te_y(z)
        chord_v = max(0.25, y_te_v - y_le_v)
        y_hinge = vstab_hinge_y(z) + 0.008
        # Trailing edge rakes 12.2 deg aft from (3.85, 1.12) to (4.17, 2.568)
        # With smooth rounded bottom corner from (3.54, 0.97) up to (3.85, 1.12)
        if z < 1.12:
            tb = max(0.0, min(1.0, (z - 0.97) / (1.12 - 0.97)))
            y_te_r = lerp(3.52, 3.85, math.sin(tb * math.pi * 0.5))
        else:
            y_te_r = lerp(3.85, 4.17, (z - 1.12) / (2.568 - 1.12))

        rud_chord = max(0.18, y_te_r - y_hinge)
        # Rudder airfoil half-thickness at hinge matches vstab (~0.045 * chord_v)
        half_thick = 0.042 * chord_v * (0.75 if z < 1.02 else 1.0)
        # Build smooth rounded-nose rudder cross-section from y_hinge to y_te_r
        ring = []
        # Upper/starboard-to-port loop (18 points)
        for k in range(18):
            ang = 2.0 * math.pi * k / 18.0
            # s_r in [0..1]: 0 at hinge, 1 at trailing edge
            if math.cos(ang) < 0:
                # Rounded leading nose
                s_r = 0.10 * (1.0 + math.cos(ang))
                x_r = half_thick * math.sin(ang)
            else:
                # Tapered aft wedge to crisp trailing edge
                frac = math.cos(ang)  # 0 at thick shoulder -> 1 at TE
                s_r = lerp(0.10, 1.0, frac)
                x_r = math.copysign(half_thick * (1.0 - 0.92 * frac), math.sin(ang)) if abs(math.sin(ang)) > 1e-5 else 0.0
            ring.append(bm_rd.verts.new((x_r, y_hinge + s_r * rud_chord, z)))
        rings_rd.append(ring)

    n_rp = len(rings_rd[0])
    for i in range(len(rings_rd) - 1):
        for j in range(n_rp):
            jn = (j + 1) % n_rp
            bm_rd.faces.new((rings_rd[i][j], rings_rd[i][jn], rings_rd[i + 1][jn], rings_rd[i + 1][j]))
    bm_rd.faces.new(rings_rd[0])
    bm_rd.faces.new(list(reversed(rings_rd[-1])))
    bmesh.ops.recalc_face_normals(bm_rd, faces=bm_rd.faces)
    m_rd = bpy.data.meshes.new("SR22_Rudder_Mesh")
    bm_rd.to_mesh(m_rd)
    bm_rd.free()
    set_smooth_mesh(m_rd)
    link_to_root(bpy.data.objects.new("SR22_Rudder", m_rd), col)

    # --- E. Fixed Red Rudder Trim Tab (Z = 1.44..1.72, protruding aft of rudder TE) ---
    bm_rt = bmesh.new()
    y_te_lo = lerp(3.85, 4.17, (1.44 - 1.12) / (2.56 - 1.12))
    y_te_hi = lerp(3.85, 4.17, (1.72 - 1.12) / (2.56 - 1.12))
    r_lo = [
        bm_rt.verts.new((-0.004, y_te_lo - 0.01, 1.44)),
        bm_rt.verts.new((-0.002, y_te_lo + 0.036, 1.44)),
        bm_rt.verts.new(( 0.002, y_te_lo + 0.036, 1.44)),
        bm_rt.verts.new(( 0.004, y_te_lo - 0.01, 1.44)),
    ]
    r_hi = [
        bm_rt.verts.new((-0.004, y_te_hi - 0.01, 1.72)),
        bm_rt.verts.new((-0.002, y_te_hi + 0.036, 1.72)),
        bm_rt.verts.new(( 0.002, y_te_hi + 0.036, 1.72)),
        bm_rt.verts.new(( 0.004, y_te_hi - 0.01, 1.72)),
    ]
    for j in range(4):
        jn = (j + 1) % 4
        bm_rt.faces.new((r_lo[j], r_lo[jn], r_hi[jn], r_hi[j]))
    bm_rt.faces.new(list(reversed(r_lo)))
    bm_rt.faces.new(r_hi)
    bmesh.ops.recalc_face_normals(bm_rt, faces=bm_rt.faces)
    m_rt = bpy.data.meshes.new("SR22_Rudder_TrimTab_Mesh")
    bm_rt.to_mesh(m_rt)
    bm_rt.free()
    set_smooth_mesh(m_rt)
    link_to_root(bpy.data.objects.new("SR22_Rudder_TrimTab", m_rt), col)

    # --- F. Tiny Tail Tie-Down Bracket under tailcone (0, +3.24, 0.94) ---
    bm_td = bmesh.new()
    bmesh.ops.create_cone(
        bm_td, cap_ends=True, cap_tris=False, segments=16,
        radius1=0.022, radius2=0.022, depth=0.010,
        matrix=Matrix.Translation((0.0, 3.24, 0.955)) @ Matrix.Rotation(math.pi * 0.5, 4, 'Y')
    )
    bmesh.ops.recalc_face_normals(bm_td, faces=bm_td.faces)
    m_td = bpy.data.meshes.new("SR22_Tail_TieDown_Mesh")
    bm_td.to_mesh(m_td)
    bm_td.free()
    set_smooth_mesh(m_td)
    link_to_root(bpy.data.objects.new("SR22_Tail_TieDown", m_td), col)


def main():
    col = get_or_create_collection("SR22_Airframe")
    clear_collection(col)

    build_fuselage()
    build_wing_half(1.0, col)   # Port (+X)
    build_wing_half(-1.0, col)  # Starboard (-X)
    build_empennage(col)

    objs = [o for o in col.objects if not o.hide_viewport]
    print(f"AIRFRAME_BUILT: {len(objs)} visible objects")
    for o in objs:
        bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
        xs = [p.x for p in bb]
        ys = [p.y for p in bb]
        zs = [p.z for p in bb]
        print(f"  {o.name}: X[{min(xs):.2f},{max(xs):.2f}] Y[{min(ys):.2f},{max(ys):.2f}] Z[{min(zs):.2f},{max(zs):.2f}] verts={len(o.data.vertices)}")


if __name__ == "__main__":
    main()
