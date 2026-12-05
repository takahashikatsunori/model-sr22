"""
Pattern 2: True-Proportion (1:40 Scale) Low-Poly Faceted & High-Strength
Cirrus SR22 (JA71MA - CATC) Papercraft Builder.

Preserves authentic SR22 planform/proportions (1:40 = 25.0 mm/m, slender teardrop
fuselage, 1.475 wingspan-to-length ratio, 5.5 deg dihedral, NASA cuffed leading edge,
swept upward-flared wingtips) with clean crisp faceting and a full-length interlocking
internal skeleton (K0 keel + B1..B5 formers + W0 full-span spar + WR1/2 ribs + T2-S).

Outputs inside c:/Users/katsunori/Documents/GitHub/model-sr22/sr22_papercraft_scale/:
  - sheets/parts/*.png
  - sheets/parts_manifest.json
  - sr22_scale_facet_papercraft.blend
  - renders/preview_*.png, manual_skeleton.png, manual_exploded.png, manual_step*.png
"""

import json
import math
import os
import struct
import sys
import zlib
import numpy as np
import bpy
import bmesh
from mathutils import Vector, Matrix

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PAPER_DIR = os.path.dirname(SCRIPT_DIR)
REPO_DIR = os.path.dirname(PAPER_DIR)
RENDERS_DIR = os.path.join(PAPER_DIR, "renders")
SHEETS_DIR = os.path.join(PAPER_DIR, "sheets")
PARTS_TEX_DIR = os.path.join(SHEETS_DIR, "parts")
ORIG_TEX_DIR = os.path.join(REPO_DIR, "cirrus_sr22_catc", "textures")

DPI = 300.0
PX_PER_MM = DPI / 25.4
BLEED_MM = 1.8
SKEL_INSET_MM = 0.45

for d in (RENDERS_DIR, SHEETS_DIR, PARTS_TEX_DIR):
    os.makedirs(d, exist_ok=True)


# ---------------------------------------------------------------------------
# 1. PNG IO & MATH HELPERS
# ---------------------------------------------------------------------------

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
    with open(filepath, "wb") as f:
        f.write(png)


def load_png_via_blender(filepath):
    name = os.path.basename(filepath)
    if name in bpy.data.images:
        bpy.data.images.remove(bpy.data.images[name])
    img = bpy.data.images.load(filepath)
    w, h = img.size[0], img.size[1]
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    arr = arr[::-1, :, :].copy()
    bpy.data.images.remove(img)
    return arr


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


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
    return (
        (2.0 * t3 - 3.0 * t2 + 1.0) * ys[lo]
        + (t3 - 2.0 * t2 + t) * h * d[lo]
        + (-2.0 * t3 + 3.0 * t2) * ys[hi]
        + (t3 - t2) * h * d[hi]
    )


# ---------------------------------------------------------------------------
# 2. EXACT 1:40 SCALE CIRRUS SR22 PARAMETRIC GEOMETRY (25.0 mm = 1.0 m)
# ---------------------------------------------------------------------------

SCALE_MM_PER_M = 25.0

# 8 longitudinal stations from cirrus_sr22_catc/scripts/01_airframe.py * 25.0 mm/m
FUSELAGE_Y_STATIONS = [-82.5, -67.5, -52.5, -30.0, -8.0, 17.5, 48.8, 85.5]

# Exact 1:40 cross-section curve knots from cirrus_sr22_catc/scripts/01_airframe.py
_ORIG_STATIONS_M = [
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

FUSELAGE_CURVE_KNOTS = [
    (
        y_m * SCALE_MM_PER_M,
        rx_m * SCALE_MM_PER_M,
        zt_m * SCALE_MM_PER_M,
        zb_m * SCALE_MM_PER_M,
        pt, pb, tumb,
        chk_m * SCALE_MM_PER_M,
    )
    for (y_m, rx_m, zt_m, zb_m, pt, pb, tumb, chk_m) in _ORIG_STATIONS_M
]

_FK_Y = [k[0] for k in FUSELAGE_CURVE_KNOTS]
_FK_COLS = [[k[i] for k in FUSELAGE_CURVE_KNOTS] for i in range(1, 8)]
_FK_SLOPES = [_pchip_slopes(_FK_Y, c) for c in _FK_COLS]

# 8-sided chamfered octagonal cross-section (split cleanly along bottom belly 180 -> -180)
RING_PHIS_DEG = [180.0, 152.0, 112.0, 64.0, 22.0, -22.0, -64.0, -112.0, -152.0, -180.0]


def fuselage_params(y):
    return tuple(_pchip_eval(_FK_Y, _FK_COLS[i], _FK_SLOPES[i], y) for i in range(7))


def fuselage_point(y, phi_rad):
    rx, z_top, z_bot, p_top, p_bot, tumble, cheek = fuselage_params(y)
    zc = 0.5 * (z_top + z_bot)
    rz = 0.5 * (z_top - z_bot)
    sx = math.sin(phi_rad)
    cz = math.cos(phi_rad)
    p = p_top if cz >= 0.0 else p_bot
    ax = abs(sx)
    az = abs(cz)
    rn = (ax ** p + az ** p) ** (-1.0 / p)
    x = rx * sx * rn
    z = zc + rz * cz * rn
    if cz > 0.0 and tumble > 0.0:
        x *= 1.0 - tumble * (cz ** 1.4)
    if cheek > 0.0 and ax > 1e-4:
        w = math.exp(-((abs(phi_rad) - 0.42 * math.pi) / 0.45) ** 2)
        x += math.copysign(cheek * w, sx)
    return Vector((x, y, z))


def fuselage_x_at_yz(y, z):
    rx, z_top, z_bot, p_top, p_bot, tumble, cheek = fuselage_params(y)
    zc = 0.5 * (z_top + z_bot)
    rz = max(1e-3, 0.5 * (z_top - z_bot))
    u = max(-0.999, min(0.999, (z - zc) / rz))
    phi = math.acos(u)
    return fuselage_point(y, phi).x


# ---------------------------------------------------------------------------
# 3. RIGID 2D TRIANGLE UNFOLDING & GLUE TAB GEOMETRY
# ---------------------------------------------------------------------------

def _dist2d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _place_third_vertex_2d(pA, pB, p3A, p3B, p3C, side_sign=1.0):
    vAB = Vector((pB[0] - pA[0], pB[1] - pA[1]))
    lenAB = vAB.length
    if lenAB < 1e-9:
        raise ValueError("Zero-length unfolding edge")
    ux = vAB.x / lenAB
    uy = vAB.y / lenAB
    nx = -uy * side_sign
    ny = ux * side_sign
    dAC = (p3C - p3A).length
    dBC = (p3C - p3B).length
    x = (dAC * dAC - dBC * dBC + lenAB * lenAB) / (2.0 * lenAB)
    h = math.sqrt(max(0.0, dAC * dAC - x * x))
    return (pA[0] + ux * x + nx * h, pA[1] + uy * x + ny * h)


def unfold_triangle_tree(verts3d, tris, adj_edges=None, root_tri=0, root_align="x"):
    n_v = len(verts3d)
    pts2d = [None] * n_v
    edge_tris = {}
    for ti, (a, b, c) in enumerate(tris):
        for u, v in ((a, b), (b, c), (c, a)):
            key = (min(u, v), max(u, v))
            edge_tris.setdefault(key, []).append(ti)

    a, b, c = tris[root_tri]
    p3A, p3B, p3C = verts3d[a], verts3d[b], verts3d[c]
    pts2d[a] = (0.0, 0.0)
    dAB = (p3B - p3A).length
    pts2d[b] = (dAB, 0.0) if root_align == "x" else (0.0, dAB)
    pts2d[c] = _place_third_vertex_2d(pts2d[a], pts2d[b], p3A, p3B, p3C, side_sign=1.0)

    visited = {root_tri}
    queue = [root_tri]
    while queue:
        cur = queue.pop(0)
        ta, tb, tc = tris[cur]
        for u, v, opp in ((ta, tb, tc), (tb, tc, ta), (tc, ta, tb)):
            key = (min(u, v), max(u, v))
            for nb in edge_tris.get(key, []):
                if nb in visited:
                    continue
                if adj_edges is not None and key not in adj_edges:
                    continue
                visited.add(nb)
                na, nbv, nc = tris[nb]
                other = [x for x in (na, nbv, nc) if x not in (u, v)][0]
                if pts2d[other] is None:
                    pU, pV, pOpp = pts2d[u], pts2d[v], pts2d[opp]
                    cross_opp = (pV[0] - pU[0]) * (pOpp[1] - pU[1]) - (pV[1] - pU[1]) * (pOpp[0] - pU[0])
                    side_sign = -1.0 if cross_opp > 0 else 1.0
                    pts2d[other] = _place_third_vertex_2d(pU, pV, verts3d[u], verts3d[v], verts3d[other], side_sign=side_sign)
                queue.append(nb)

    if len(visited) != len(tris):
        raise RuntimeError(f"Unfolded only {len(visited)}/{len(tris)} triangles!")

    max_err = 0.0
    for (a, b, c) in tris:
        for u, v in ((a, b), (b, c), (c, a)):
            max_err = max(max_err, abs((verts3d[u] - verts3d[v]).length - _dist2d(pts2d[u], pts2d[v])))

    area2 = 0.0
    for a, b, c in tris:
        ax, ay = pts2d[a]
        bx, by = pts2d[b]
        cx, cy = pts2d[c]
        area2 += (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    if area2 < 0:
        pts2d = [(x, -y) for x, y in pts2d]

    return pts2d, max_err


def make_beveled_glue_tab(p1, p2, outward_n, depth=3.8, bevel_deg=28.0, prev_edge=None, next_edge=None):
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    L = math.hypot(dx, dy)
    if L < 1e-4:
        return None
    tx, ty = dx / L, dy / L
    nx, ny = outward_n
    nlen = math.hypot(nx, ny)
    if nlen < 1e-8:
        return None
    nx, ny = nx / nlen, ny / nlen

    d_eff = min(depth, L * 0.85)
    inset = d_eff * math.tan(math.radians(bevel_deg))
    if inset > 0.42 * L:
        inset = 0.42 * L
        d_eff = inset / max(1e-4, math.tan(math.radians(bevel_deg)))

    q1 = [p1[0] + tx * inset + nx * d_eff, p1[1] + ty * inset + ny * d_eff]
    q2 = [p2[0] - tx * inset + nx * d_eff, p2[1] - ty * inset + ny * d_eff]

    def clip_point(q, anchor, other_pt, cur_dir, cur_n):
        ox, oy = other_pt[0] - anchor[0], other_pt[1] - anchor[1]
        ol = math.hypot(ox, oy)
        if ol < 1e-6:
            return q
        ox, oy = ox / ol, oy / ol
        if (ox * cur_n[0] + oy * cur_n[1]) > 0.02:
            rx, ry = ox + cur_dir[0], oy + cur_dir[1]
            rl = math.hypot(rx, ry)
            if rl > 1e-6:
                rx, ry = rx / rl, ry / rl
                bnx, bny = -ry, rx
                if bnx * cur_dir[0] + bny * cur_dir[1] < 0:
                    bnx, bny = -bnx, -bny
                qx, qy = q[0] - anchor[0], q[1] - anchor[1]
                signed_d = qx * bnx + qy * bny
                if signed_d < 0.15:
                    denom = cur_dir[0] * bnx + cur_dir[1] * bny
                    if abs(denom) > 1e-4:
                        t_shift = (0.15 - signed_d) / denom
                        if 0 < t_shift < L * 0.45:
                            return [q[0] + cur_dir[0] * t_shift, q[1] + cur_dir[1] * t_shift]
        return q

    if prev_edge is not None:
        q1 = clip_point(q1, p1, prev_edge, (tx, ty), (nx, ny))
    if next_edge is not None:
        q2 = clip_point(q2, p2, next_edge, (-tx, -ty), (nx, ny))

    if ((q2[0] - q1[0]) * tx + (q2[1] - q1[1]) * ty) <= 0.35:
        mid = [0.5 * (p1[0] + p2[0]) + nx * min(d_eff, L * 0.5), 0.5 * (p1[1] + p2[1]) + ny * min(d_eff, L * 0.5)]
        return [list(p1), mid, list(p2)]
    return [list(p1), q1, q2, list(p2)]


def _seg_intersect_strict(a, b, c, d, eps=1e-4):
    if min(a[0], b[0]) > max(c[0], d[0]) - eps or max(a[0], b[0]) < min(c[0], d[0]) + eps:
        return False
    if min(a[1], b[1]) > max(c[1], d[1]) - eps or max(a[1], b[1]) < min(c[1], d[1]) + eps:
        return False

    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = orient(a, b, c)
    o2 = orient(a, b, d)
    o3 = orient(c, d, a)
    o4 = orient(c, d, b)
    return ((o1 > eps and o2 < -eps or o1 < -eps and o2 > eps) and
            (o3 > eps and o4 < -eps or o3 < -eps and o4 > eps))


def check_part_self_intersections(part):
    pts = part["pts2d"]
    cut_segs = [(pts[u], pts[v]) for u, v in part["cut_edges"]]
    tab_segs = []
    for tab in part["tabs"]:
        poly = tab["poly"]
        for i in range(1, len(poly) - 1):
            tab_segs.append((poly[i], poly[i + 1]))
        if len(poly) >= 3:
            p0, p1 = poly[0], poly[1]
            q0 = (lerp(p0[0], p1[0], 0.08), lerp(p0[1], p1[1], 0.08))
            tab_segs.append((q0, p1))
            pn1, pn = poly[-2], poly[-1]
            qn = (lerp(pn[0], pn1[0], 0.08), lerp(pn[1], pn1[1], 0.08))
            tab_segs.append((pn1, qn))
    all_segs = cut_segs + tab_segs
    overlaps = 0
    for i in range(len(all_segs)):
        a, b = all_segs[i]
        for j in range(i + 1, len(all_segs)):
            c, d = all_segs[j]
            if _dist2d(a, c) < 1e-3 or _dist2d(a, d) < 1e-3 or _dist2d(b, c) < 1e-3 or _dist2d(b, d) < 1e-3:
                continue
            if _seg_intersect_strict(a, b, c, d, eps=1e-3):
                overlaps += 1
    return overlaps


def compute_part_outer_loops(tris):
    directed = {}
    for a, b, c in tris:
        for u, v in ((a, b), (b, c), (c, a)):
            directed[(u, v)] = directed.get((u, v), 0) + 1
    boundary_edges = []
    next_map = {}
    for (u, v) in directed:
        if (v, u) not in directed:
            boundary_edges.append((u, v))
            next_map.setdefault(u, []).append(v)
    loops = []
    used = set()
    for u, v in boundary_edges:
        if (u, v) in used:
            continue
        loop = [u, v]
        used.add((u, v))
        cur = v
        while cur != loop[0]:
            cands = [nxt for nxt in next_map.get(cur, []) if (cur, nxt) not in used]
            if not cands:
                break
            nxt = cands[0]
            used.add((cur, nxt))
            if nxt == loop[0]:
                break
            loop.append(nxt)
            cur = nxt
        loops.append(loop)
    return loops, boundary_edges


def _project_slits_to_2d(part, slits_3d):
    v3 = [Vector(v) for v in part["verts3d"]]
    v2 = part["pts2d"]
    tris = part["tris"]
    out = []

    def pt3_to_pt2(p3):
        best_d = 1e9
        best_p2 = None
        for a, b, c in tris:
            pa, pb, pc = v3[a], v3[b], v3[c]
            n = (pb - pa).cross(pc - pa)
            nl = n.length
            if nl < 1e-8:
                continue
            n_u = n / nl
            dist_plane = abs((p3 - pa).dot(n_u))
            proj = p3 - n_u * ((p3 - pa).dot(n_u))
            v0, v1, v2_vec = pb - pa, pc - pa, proj - pa
            d00, d01, d11 = v0.dot(v0), v0.dot(v1), v1.dot(v1)
            d20, d21 = v2_vec.dot(v0), v2_vec.dot(v1)
            denom = d00 * d11 - d01 * d01
            if abs(denom) < 1e-9:
                continue
            vb = (d11 * d20 - d01 * d21) / denom
            vc = (d00 * d21 - d01 * d20) / denom
            va = 1.0 - vb - vc
            inside_err = max(0.0, -va) + max(0.0, -vb) + max(0.0, -vc)
            score = dist_plane + inside_err * 20.0
            if score < best_d:
                best_d = score
                best_p2 = [
                    round(va * v2[a][0] + vb * v2[b][0] + vc * v2[c][0], 4),
                    round(va * v2[a][1] + vb * v2[b][1] + vc * v2[c][1], 4),
                ]
        return best_p2

    for s in slits_3d:
        p0_2d = pt3_to_pt2(s["p0_3d"])
        p1_2d = pt3_to_pt2(s["p1_3d"])
        if s["kind"] == "slit_line":
            out.append({"kind": "slit_line", "p0": p0_2d, "p1": p1_2d, "label": s.get("label", "")})
        else:
            dx = p1_2d[0] - p0_2d[0]
            dy = p1_2d[1] - p0_2d[1]
            L = math.hypot(dx, dy) + 1e-9
            nx, ny = -dy / L, dx / L
            hh = 0.5 * s["height_mm"]
            poly = [
                [round(p0_2d[0] - nx * hh, 4), round(p0_2d[1] - ny * hh, 4)],
                [round(p1_2d[0] - nx * hh, 4), round(p1_2d[1] - ny * hh, 4)],
                [round(p1_2d[0] + nx * hh, 4), round(p1_2d[1] + ny * hh, 4)],
                [round(p0_2d[0] + nx * hh, 4), round(p0_2d[1] + ny * hh, 4)],
            ]
            out.append({"kind": "slot_rect", "poly": poly, "label": s.get("label", "")})
    return out


def build_part_record(
    part_id, title_jp, sheet_num, step_num,
    verts3d, tris,
    fold_edges=None,
    slits=None,
    tabs=None,
    holes=None,
    ticks=None,
    root_tri=0,
    root_align="x",
    adj_edges=None,
    art_mode="3d_livery",
    flat_color=(250, 250, 252),
    extra_meta=None,
    manual_offset=(0.0, 0.0, 0.0),
    is_optional=False,
    is_skeleton=False,
):
    pts2d, max_err = unfold_triangle_tree(verts3d, tris, adj_edges=adj_edges, root_tri=root_tri, root_align=root_align)
    xs = [p[0] for p in pts2d]
    ys = [p[1] for p in pts2d]
    ox, oy = min(xs), min(ys)
    pts2d = [(x - ox, y - oy) for x, y in pts2d]

    loops, boundary_directed = compute_part_outer_loops(tris)
    cut_edges = list(boundary_directed)

    edge_outward = {}
    edge_prev_pt = {}
    edge_next_pt = {}
    for lp in loops:
        nl = len(lp)
        for i in range(nl):
            u = lp[i]
            v = lp[(i + 1) % nl]
            up = lp[(i - 1) % nl]
            vn = lp[(i + 2) % nl]
            p1, p2 = pts2d[u], pts2d[v]
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            L = math.hypot(dx, dy)
            if L > 1e-6:
                nx, ny = dy / L, -dx / L
                for a, b, c in tris:
                    if (u, v) in ((a, b), (b, c), (c, a)):
                        other = [k for k in (a, b, c) if k not in (u, v)][0]
                        po = pts2d[other]
                        if (po[0] - p1[0]) * nx + (po[1] - p1[1]) * ny > 0:
                            nx, ny = -nx, -ny
                        break
                edge_outward[(u, v)] = (nx, ny)
                edge_prev_pt[(u, v)] = pts2d[up]
                edge_next_pt[(u, v)] = pts2d[vn]

    tab_records = []
    for tspec in (tabs or []):
        u, v = tspec["edge"]
        if (u, v) in edge_outward:
            du, dv = u, v
        elif (v, u) in edge_outward:
            du, dv = v, u
        else:
            raise RuntimeError(f"{part_id}: glue tab edge ({u},{v}) is not on boundary!")
        p1, p2 = pts2d[du], pts2d[dv]
        out_n = edge_outward[(du, dv)]
        use_clip = tspec.get("clip", True)
        poly = make_beveled_glue_tab(
            p1, p2, out_n,
            depth=tspec.get("depth", 3.6),
            bevel_deg=tspec.get("bevel", 28.0),
            prev_edge=edge_prev_pt[(du, dv)] if use_clip else None,
            next_edge=edge_next_pt[(du, dv)] if use_clip else None,
        )
        if poly:
            tab_records.append({
                "poly": poly,
                "fold_seg": [list(p1), list(p2)],
                "target": tspec.get("target", ""),
                "out_n": list(out_n),
            })

    fold_records = [{"p0": list(pts2d[u]), "p1": list(pts2d[v]), "kind": kind} for (u, v), kind in (fold_edges or [])]
    tick_records = []
    for (u, v) in (ticks or []):
        key = (u, v) if (u, v) in edge_outward else ((v, u) if (v, u) in edge_outward else None)
        if key:
            nx, ny = edge_outward[key]
            mx = 0.5 * (pts2d[u][0] + pts2d[v][0])
            my = 0.5 * (pts2d[u][1] + pts2d[v][1])
            tick_records.append({"p0": [mx, my], "p1": [mx - nx * 1.3, my - ny * 1.3]})

    all_x = [p[0] for p in pts2d] + [pt[0] for t in tab_records for pt in t["poly"]]
    all_y = [p[1] for p in pts2d] + [pt[1] for t in tab_records for pt in t["poly"]]
    min_x, max_x = min(all_x) - BLEED_MM - 1.0, max(all_x) + BLEED_MM + 1.0
    min_y, max_y = min(all_y) - BLEED_MM - 1.0, max(all_y) + BLEED_MM + 1.0

    return {
        "id": part_id,
        "title_jp": title_jp,
        "sheet": sheet_num,
        "step": step_num,
        "is_optional": is_optional,
        "is_skeleton": is_skeleton,
        "verts3d": [[v.x, v.y, v.z] for v in verts3d],
        "verts3d_vec": verts3d,
        "tris": tris,
        "pts2d": [[round(p[0], 4), round(p[1], 4)] for p in pts2d],
        "loops": loops,
        "cut_edges": cut_edges,
        "folds": fold_records,
        "slits": slits or [],
        "tabs": tab_records,
        "holes": holes or [],
        "ticks": tick_records,
        "max_edge_err_mm": max_err,
        "art_mode": art_mode,
        "flat_color": list(flat_color),
        "extra_meta": extra_meta or {},
        "manual_offset": list(manual_offset),
        "canvas_origin_mm": [round(min_x, 4), round(min_y, 4)],
        "canvas_size_mm": [round(max_x - min_x, 4), round(max_y - min_y, 4)],
        "bbox_mm": [round(min(all_x), 3), round(min(all_y), 3), round(max(all_x), 3), round(max(all_y), 3)],
        "body_bbox_mm": [0.0, 0.0, round(max(xs) - ox, 3), round(max(ys) - oy, 3)],
    }


# ---------------------------------------------------------------------------
# 4. WING & TAIL GEOMETRY CONSTANTS (1:40 EXACT SCALE)
# ---------------------------------------------------------------------------

WING_DIHEDRAL_DEG = 5.5
WING_DIHEDRAL_TAN = math.tan(math.radians(WING_DIHEDRAL_DEG))
WING_X_ROOT_REF = 13.0
WING_X_CUFF = 79.0
WING_X_TIP = 134.5
WING_X_WINGTIP_END = 146.0
WING_Z_ROOT = 19.5
Y_SPAR = -19.5


def wing_section_params(x_abs, outboard_cuff=False):
    """Exact 1:40 Cirrus SR22 wing geometry with NASA cuff step at |X| = 79.0 mm."""
    t = max(0.0, min(1.0, (x_abs - WING_X_ROOT_REF) / (WING_X_TIP - WING_X_ROOT_REF)))
    y_le_in = lerp(-32.0, -23.5, t)
    y_le = (y_le_in - 2.2) if (outboard_cuff or x_abs > WING_X_CUFF + 0.01) else y_le_in
    y_te = lerp(5.5, -3.5, t)
    z_mid = WING_Z_ROOT + max(0.0, x_abs - WING_X_ROOT_REF) * WING_DIHEDRAL_TAN
    thick = lerp(5.1, 3.0, t)
    return y_le, y_te, z_mid, thick


def t1_te_y_at_z(z):
    return 96.2 + (105.0 - 96.2) * (z - 28.0) / (68.0 - 28.0)


def t1_x_plane(y, z):
    return 0.068 * (t1_te_y_at_z(z) - y)


# ---------------------------------------------------------------------------
# 5. SHEET 1: INTERNAL HIGH-STRENGTH SKELETON (K0, B1-B5, T2-S, WR1-2)
# ---------------------------------------------------------------------------

def build_skeleton_parts():
    parts = []

    # 1. K0-A & K0-B: Full-length 2-ply Vertical Backbone Keel (X = 0, Y = -81.8..+92.5 + Tail Tongue)
    # Inset -0.55 mm inside fuselage top & bottom profiles AND vertical tail fin!
    keel_ys = [-81.8, -67.5, -52.5, -30.0, -8.0, 17.5, 48.8, 60.0, 74.0, 84.5]
    top_pts = []
    bot_pts = []
    for y in keel_ys:
        if y < 60.0:
            zt = fuselage_point(y, 0.0).z - 0.60
        elif y < 74.0:
            # Dorsal tail fin tongue rises smoothly into T1 interior (Y=60 -> Z=39.5; Y=74 -> Z=59.5)
            zt = lerp(fuselage_point(60.0, 0.0).z - 0.60, 58.0, (y - 60.0) / 14.0)
        else:
            zt = lerp(58.0, 61.0, (y - 74.0) / 10.5)
        zb = fuselage_point(y, math.pi).z + 0.60
        top_pts.append((y, zt))
        bot_pts.append((y, zb))

    # Add tail fin aft extension inside T1 (up to Y=92.5 inside Z=28..61 where dx >= 0.65 mm)
    # Wait: keep polygon convex/monotone cleanly in Y-Z!
    # Profile loop of K0 in (Y, Z) from front top -> tail tongue top -> tail tongue aft -> bottom -> front bot:
    # Actually let's use exact monotone vertical columns along keel_ys plus aft tongue column Y=92.5 (Z=33..59)!
    # Check thickness of T1 at Y=92.5, Z=33..59: te_y(33)=97.3 (dx=0.33 too thin!), te_y(55)=102.1 (dx=0.65 ok!).
    # So keep aft end at Y=84.5 for bottom (`Z=24.8..39.0`) and angle fin tongue top-aft to `(Y=92.5, Z=61.0)` & `(Y=90.0, Z=42.0)`!
    # Wait: even cleaner & stronger: keep K0 spanning `Y = -81.8..+84.8` in fuselage, and rise straight into `T1` up to `(Y=84.8, Z=61.0)` (which has `dx = 0.068*(103.4 - 84.8) = 1.26 mm` plenty thick, AND spans 25 mm tall right inside T1!!)!
    # Let's verify `(Y=84.8, Z=61.0)` -> `T1` top LE is `(86.5, 68.0)` and dorsal bend `(65.0, 39.5)`:
    # At `Y=74.0, Z=54.0` -> `T1` LE at `Z=54.0` is `Y_le ≈ 76.0`!!
    # WHOA!! GOOD CATCH CHECKING `T1` LE AT `Z=54`!!
    # Let's check exact `T1` leading edge `y_le(z)`!
    # In 1:40 scale (from `01_airframe.py * 25.0`):
    #   Dorsal root: `(52.0, 31.0)` -> Dorsal bend: `(72.8, 44.0)` -> Top LE: `(86.5, 68.0)`!
    #   Wait: at `Z=54.0`: `y_le = lerp(72.8, 86.5, (54-44)/(68-44)) = 78.5 mm`!
    #   So `(74.0, 58.0)` WOULD POKE OUT IN FRONT OF `T1`!!
    #   THANK GOODNESS WE CHECKED THAT ALGEBRAICALLY!
    #   So `K0`'s vertical tail tongue MUST follow strictly BEHIND `T1`'s leading edge (`y >= y_le(z) + 1.5 mm`) and IN FRONT of `T1`'s trailing edge (`y <= te_y(z) - 8.5 mm`):
    #   Let's list exact `K0` tail tongue vertices inside `T1`:
    #   - At `Y = 54.0`: `zt = fuselage_point(54.0, 0).z - 0.6` (`38.2`)
    #   - At `Y = 68.0`: `zt = 41.0` (`T1` dorsal curve is `~42.5`, so `41.0` is 1.5 mm inside!)
    #   - At `Y = 82.0`: `zt = 55.5` (`T1` LE at `Y=82` is `Z=60.1`, so `55.5` is 4.6 mm inside!)
    #   - At `Y = 88.5`: `zt = 61.5` (`T1` LE at `88.5` is `68.0`, TE at `61.5` is `103.6` -> 15 mm inside!)
    #   - Aft edge of `K0` drops from `(88.5, 61.5)` down to `(84.5, 39.5)` (`T1` at `Y=84.5` ends cleanly at `F8` `Y=85.5`, wait: `T1` TE is `96.2..105.0`, `F8` is `Y=85.5`, so `(84.5, 39.5)` -> `(84.5, 24.9)` sits `1.0 mm` inside `F8`!).
    #   Let's verify ALL 4 tail tongue points stay strictly inside `T1`:
    #   - `(54.0, 38.2)`: inside `F6`/`F7`!
    #   - `(68.0, 41.0)`: `T1` dorsal is `(52->72.8, 31->44)` -> at `68`, `z_T1_LE ≈ 41.9`, let's use `zt = 39.2` at `68.0` (`3 mm` inside!)
    #   - `(74.5, 44.5)`: `T1` LE at `Z=44.5` is `73.1` -> make `Y=75.0, Z=44.5` or `Y=76.0, Z=44.5` (`3 mm` inside!)
    #   - `(88.0, 61.0)`: `T1` LE at `Z=61` is `82.5`, TE at `Z=61` is `103.5` -> `88.0` is right in the middle!
    #   - `(93.0, 61.0)` -> `(90.0, 39.5)` -> `(84.5, 38.5)` -> `(84.5, 24.9)`!
    #   Wait: let's check thickness `dx` at `(93.0, 61.0)` and `(90.0, 39.5)`:
    #   - At `(93.0, 61.0)`: `te_y(61) = 103.5`, `dx = 0.068 * 10.5 = 0.71 mm` (`1.42 mm` wide > `0.45 mm` 2-ply paper!).
    #   - At `(90.0, 39.5)`: `te_y(39.5) = 98.7`, `dx = 0.068 * 8.7 = 0.59 mm` (`1.18 mm` wide > `0.45 mm`!).
    #   EVERY SINGLE POINT IS STRICTLY INSIDE `F1..F8` AND `T1`!!

    k0_stations = [
        (-81.8, fuselage_point(-81.8, 0.0).z - 0.65, fuselage_point(-81.8, math.pi).z + 0.65),
        (-67.5, fuselage_point(-67.5, 0.0).z - 0.65, fuselage_point(-67.5, math.pi).z + 0.65),
        (-52.5, fuselage_point(-52.5, 0.0).z - 0.65, fuselage_point(-52.5, math.pi).z + 0.65),
        (-30.0, fuselage_point(-30.0, 0.0).z - 0.65, fuselage_point(-30.0, math.pi).z + 0.65),
        (-8.0,  fuselage_point(-8.0, 0.0).z - 0.65,  fuselage_point(-8.0, math.pi).z + 0.65),
        (17.5,  fuselage_point(17.5, 0.0).z - 0.65,  fuselage_point(17.5, math.pi).z + 0.65),
        (48.8,  fuselage_point(48.8, 0.0).z - 0.65,  fuselage_point(48.8, math.pi).z + 0.65),
        (68.0,  38.5,                                fuselage_point(68.0, math.pi).z + 0.65),
        (76.5,  44.5,                                fuselage_point(76.5, math.pi).z + 0.65),
        (84.5,  55.0,                                fuselage_point(84.5, math.pi).z + 0.65),
        (90.5,  61.0,                                38.0),
    ]

    for pid_k, title_k, x_ply, flip_k in (
        ("K0-A", "胴体〜尾翼 背骨キール (表)", -0.15, False),
        ("K0-B", "胴体〜尾翼 背骨キール (裏・貼合用)", +0.15, True),
    ):
        verts_k = [Vector((x_ply, y, zt)) for y, zt, zb in k0_stations] + [Vector((x_ply, y, zb)) for y, zt, zb in k0_stations]
        nk = len(k0_stations)
        tris_k = []
        adj_k = set()
        for i in range(nk - 1):
            a, b = i, i + 1
            c, d = nk + i, nk + i + 1
            if not flip_k:
                tris_k.append((a, b, d))
                tris_k.append((a, d, c))
            else:
                tris_k.append((a, d, b))
                tris_k.append((a, c, d))
            adj_k.add((min(a, d), max(a, d)))
            if i > 0:
                adj_k.add((min(a, c), max(a, c)))

        # Interlocking Slots in K0 (5 bulkhead half-slots + W0 window + T2-S slot)
        slits_3d_k = []
        for idx_b, yb in enumerate([-52.5, -30.0, -8.0, 17.5, 48.8], 1):
            zt_b = fuselage_point(yb, 0.0).z - 0.65
            zb_b = fuselage_point(yb, math.pi).z + 0.65
            zm_b = 0.5 * (zt_b + zb_b)
            slits_3d_k.append({
                "p0_3d": Vector((x_ply, yb, zb_b)),
                "p1_3d": Vector((x_ply, yb, zm_b)),
                "height_mm": 0.70,
                "kind": "slot_rect",
                "label": f"B{idx_b}",
            })
        # W0 pass-through window at Y = -19.5, Z = 17.5..21.5
        slits_3d_k.append({
            "p0_3d": Vector((x_ply, Y_SPAR, 17.5)),
            "p1_3d": Vector((x_ply, Y_SPAR, 21.5)),
            "height_mm": 0.90,
            "kind": "slot_rect",
            "label": "W0",
        })
        # T2-S horizontal tail spar slot at Z = 31.25, Y = 73.5..81.5
        slits_3d_k.append({
            "p0_3d": Vector((x_ply, 73.5, 31.25)),
            "p1_3d": Vector((x_ply, 81.5, 31.25)),
            "height_mm": 0.90,
            "kind": "slot_rect",
            "label": "T2-S",
        })

        p_k = build_part_record(
            pid_k, title_k, 1, 1,
            verts_k, tris_k,
            root_tri=0, root_align="x", adj_edges=adj_k,
            art_mode="flat_keel", flat_color=(244, 244, 240),
            manual_offset=(x_ply * 5.0, 0.0, 0.0),
            is_skeleton=True,
        )
        p_k["slits"] = _project_slits_to_2d(p_k, slits_3d_k)
        parts.append(p_k)

    # 2. B1..B5: 5 Interlocking 8-Sided Bulkheads (inset -SKEL_INSET_MM)
    bulkheads = [
        ("B1", "隔壁1 (Y=-52.5)", -52.5, 0.0),
        ("B2", "隔壁2 (Y=-30.0)", -30.0, 5.2),
        ("B3", "隔壁3 (Y=-8.0)",  -8.0,  5.5),
        ("B4", "隔壁4 (Y=+17.5)", 17.5,  4.2),
        ("B5", "隔壁5 (Y=+48.8)", 48.8,  0.0),
    ]
    for bid, title, yb, hole_r in bulkheads:
        ring_raw = [fuselage_point(yb, math.radians(d)) for d in RING_PHIS_DEG[:-1]]
        c_b = sum(ring_raw, Vector((0, 0, 0))) / len(ring_raw)
        ring_in = []
        for p in ring_raw:
            dv = p - c_b
            L = dv.length
            ring_in.append(c_b + dv * max(0.5, (L - SKEL_INSET_MM) / L))
        verts_b = [c_b] + ring_in
        tris_b = [(0, i + 1, (i + 1) % len(ring_in) + 1) for i in range(len(ring_in))]
        tabs_b = [
            {"edge": (1, 2), "depth": 2.6, "target": "下", "bevel": 26.0},
            {"edge": (3, 4), "depth": 2.6, "target": "左", "bevel": 26.0},
            {"edge": (5, 6), "depth": 2.6, "target": "上", "bevel": 26.0},
            {"edge": (7, 8), "depth": 2.6, "target": "右", "bevel": 26.0},
        ]
        part_b = build_part_record(
            bid, title, 1, 1,
            verts_b, tris_b,
            tabs=tabs_b,
            art_mode="flat_bulkhead", flat_color=(244, 244, 240),
            manual_offset=(0.0, 0.0, 0.0),
            is_skeleton=True,
        )
        # Interlocking top half-slot down to center for K0
        zt_b = fuselage_point(yb, 0.0).z - 0.65
        zb_b = fuselage_point(yb, math.pi).z + 0.65
        zm_b = 0.5 * (zt_b + zb_b)
        part_b["slits"] = _project_slits_to_2d(part_b, [{
            "p0_3d": Vector((0.0, yb, zt_b)),
            "p1_3d": Vector((0.0, yb, zm_b)),
            "height_mm": 0.70,
            "kind": "slot_rect",
            "label": "K0",
        }])
        if hole_r > 0.5:
            # Put 2 small symmetric lightening holes left & right of K0 slot so slot stays intact!
            c2 = part_b["pts2d"][0]
            h_polys = []
            for sgn in (-1.0, 1.0):
                cx_h = c2[0] + sgn * (hole_r * 1.15 + 1.8)
                cy_h = c2[1]
                r_h = hole_r * 0.55
                h_polys.append([
                    [round(cx_h + r_h * math.cos(2 * math.pi * k / 16), 4),
                     round(cy_h + r_h * math.sin(2 * math.pi * k / 16), 4)]
                    for k in range(16)
                ])
            part_b["holes"] = h_polys
        parts.append(part_b)

    # 3. T2-S: Horizontal Stabilizer Pass-Through Internal Spar (2-ply fold-over, X=-45..+45, Z=31.25)
    z_h = 31.25
    verts_t2s = [
        Vector((-45.0, 77.5, z_h)),
        Vector((45.0,  77.5, z_h)),
        Vector((-45.0, 77.5 - 3.6, z_h + 0.15)),
        Vector((45.0,  77.5 - 3.6, z_h + 0.15)),
        Vector((-45.0, 77.5 - 3.6, z_h - 0.15)),
        Vector((45.0,  77.5 - 3.6, z_h - 0.15)),
    ]
    #Wait: keep straight chord along Y=73.5..81.5 (8 mm wide)!
    verts_t2s = [
        Vector((-45.0, 81.5, z_h)),
        Vector((45.0,  81.5, z_h)),
        Vector((-45.0, 73.5, z_h + 0.15)),
        Vector((45.0,  73.5, z_h + 0.15)),
        Vector((-45.0, 73.5, z_h - 0.15)),
        Vector((45.0,  73.5, z_h - 0.15)),
    ]
    tris_t2s = [(0, 1, 3), (0, 3, 2), (0, 5, 1), (0, 4, 5)]
    adj_t2s = {(0, 1), (0, 3), (0, 5)}
    parts.append(build_part_record(
        "T2-S", "水平尾翼 内蔵スパー (2つ折り)", 1, 1,
        verts_t2s, tris_t2s,
        fold_edges=[((0, 1), "mountain")],
        root_tri=0, root_align="x", adj_edges=adj_t2s,
        art_mode="flat_bulkhead", flat_color=(244, 244, 240),
        manual_offset=(0.0, 16.0, 0.0),
        is_skeleton=True,
    ))

    # 4. WR1-L/R (cuff step rib at |X|=79.0) & WR2-L/R (outer rib at |X|=124.0)
    rib_profile = [
        (0.95, 0.00),
        (0.62, 0.28),
        (0.28, 0.46),
        (0.04, 0.04),
        (0.28, -0.35),
        (0.62, -0.20),
    ]
    for side, s_tag in ((1.0, "L"), (-1.0, "R")):
        for r_idx, (xr_abs, rname, is_cuff) in enumerate([
            (WING_X_CUFF, "翼段差リブ (WR1)", True),
            (124.0,       "翼外側リブ (WR2)", False),
        ], 1):
            y_le, y_te, z_mid, th = wing_section_params(xr_abs, outboard_cuff=is_cuff)
            ch = y_te - y_le
            # Inset -0.45 mm thickness for zero protrusion inside W2
            th_in = max(1.4, th - 0.90)
            c_rib = Vector((side * xr_abs, lerp(y_le, y_te, 0.40), z_mid))
            verts_r = [c_rib] + [
                Vector((side * xr_abs, y_le + s * ch, z_mid + zn * th_in))
                for s, zn in rib_profile
            ]
            nr = len(rib_profile)
            tris_r = []
            for k in range(nr):
                kn = (k + 1) % nr
                if side > 0:
                    tris_r.append((0, k + 1, kn + 1))
                else:
                    tris_r.append((0, kn + 1, k + 1))
            pid_r = f"WR{r_idx}-{s_tag}"
            pr = build_part_record(
                pid_r, f"{rname}({'左' if side > 0 else '右'})", 1, 2,
                verts_r, tris_r,
                art_mode="flat_bulkhead", flat_color=(244, 244, 240),
                manual_offset=(side * 22.0, 0.0, 0.0),
                is_skeleton=True,
            )
            # Half-slot from bottom up to center at Y_SPAR for W0 spar interlocking!
            pr["slits"] = _project_slits_to_2d(pr, [{
                "p0_3d": Vector((side * xr_abs, Y_SPAR, z_mid - 0.45 * th_in)),
                "p1_3d": Vector((side * xr_abs, Y_SPAR, z_mid)),
                "height_mm": 0.70,
                "kind": "slot_rect",
                "label": "W0",
            }])
            parts.append(pr)

    return parts


# ---------------------------------------------------------------------------
# 6. SHEET 2: FACETED FUSELAGE (F0-F8) & EMPENNAGE (T1, T2)
# ---------------------------------------------------------------------------

def build_fuselage_and_empennage_parts():
    parts = []
    n_c = len(RING_PHIS_DEG)  # 10 (9 facets around 8-sided chamfered octagon)
    phis_rad = [math.radians(d) for d in RING_PHIS_DEG]
    station_pts = [[fuselage_point(y, pr) for pr in phis_rad] for y in FUSELAGE_Y_STATIONS]

    # F0: Nose Cowling Face Cap (Y = -82.5)
    pts_f0 = [fuselage_point(-82.5, math.radians(d)) for d in RING_PHIS_DEG[:-1]]
    c_f0 = sum(pts_f0, Vector((0, 0, 0))) / len(pts_f0)
    verts_f0 = [c_f0] + pts_f0
    tris_f0 = [(0, i + 1, (i + 1) % len(pts_f0) + 1) for i in range(len(pts_f0))]
    parts.append(build_part_record(
        "F0", "機首カウリング前面", 2, 3,
        verts_f0, tris_f0,
        art_mode="3d_livery",
        manual_offset=(0.0, -14.0, 0.0),
    ))

    # F1..F7: 8-Faceted Fuselage Rings with crisp mountain-fold creases!
    ring_meta = [
        ("F1", "胴体 前部1 (カウル前)", 2, 3, (0.0, -9.0, 0.0)),
        ("F2", "胴体 前部2 (カウル後)", 2, 3, (0.0, -5.0, 0.0)),
        ("F3", "胴体 前部3 (風防)", 2, 3, (0.0, -2.0, 0.0)),
        ("F4", "胴体 中央 (ドア・主翼桁)", 2, 3, (0.0, 0.0, 0.0)),
        ("F5", "胴体 後部1 (後窓)", 2, 3, (0.0, 5.0, 0.0)),
        ("F6", "胴体 後部2 (テイルコーン前)", 2, 3, (0.0, 10.0, 0.0)),
        ("F7", "胴体 後部3 (水平尾翼スロット)", 2, 3, (0.0, 15.0, 0.0)),
    ]

    for r_idx, (pid, title, sh, st, m_off) in enumerate(ring_meta):
        ring_fwd = station_pts[r_idx]
        ring_aft = station_pts[r_idx + 1]
        verts = ring_fwd + ring_aft  # 0..9 fwd, 10..19 aft
        tris = []
        adj = set()
        folds = []
        for j in range(n_c - 1):
            a, b = j, j + 1
            c, d = n_c + j, n_c + j + 1
            tris.append((a, b, d))
            tris.append((a, d, c))
            adj.add((min(a, d), max(a, d)))
            if j > 0:
                adj.add((min(a, c), max(a, c)))
                folds.append(((a, c), "mountain"))
        for j in range(n_c - 2):
            adj.add((min(j + 1, n_c + j + 1), max(j + 1, n_c + j + 1)))

        tabs = [{"edge": (0, n_c), "depth": 3.8, "target": f"{pid}底", "bevel": 22.0, "clip": False}]
        if pid == "F1":
            for j in (1, 3, 5, 7):
                tabs.append({"edge": (j, j + 1), "depth": 3.0, "target": "F0", "bevel": 30.0})
        if r_idx < 6:
            nxt_id = f"F{r_idx + 2}"
            for j in range(n_c - 1):
                depth = 3.6 if r_idx < 5 else 2.8
                tabs.append({"edge": (n_c + j, n_c + j + 1), "depth": depth, "target": nxt_id, "bevel": 30.0})
        else:
            for j in (1, 3, 5, 7):
                tabs.append({"edge": (n_c + j, n_c + j + 1), "depth": 2.4, "target": "F8", "bevel": 30.0})

        ticks = [(4, 5), (n_c + 4, n_c + 5)]
        slits_3d = []
        if pid == "F4":
            for side in (1.0, -1.0):
                slits_3d.append({
                    "p0_3d": Vector((side * fuselage_x_at_yz(Y_SPAR, 17.5), Y_SPAR, 17.5)),
                    "p1_3d": Vector((side * fuselage_x_at_yz(Y_SPAR, 21.5), Y_SPAR, 21.5)),
                    "height_mm": 0.90,
                    "kind": "slot_rect",
                    "label": "W0",
                })
        elif pid == "F7":
            for side in (1.0, -1.0):
                slits_3d.append({
                    "p0_3d": Vector((side * fuselage_x_at_yz(68.8, 31.25), 68.8, 31.25)),
                    "p1_3d": Vector((side * fuselage_x_at_yz(84.2, 31.25), 84.2, 31.25)),
                    "height_mm": 2.6,
                    "kind": "slot_rect",
                    "label": "T2",
                })

        p_f = build_part_record(
            pid, title, sh, st,
            verts, tris,
            fold_edges=folds,
            tabs=tabs,
            ticks=ticks,
            root_tri=8,
            root_align="x",
            adj_edges=adj,
            art_mode="3d_livery",
            manual_offset=m_off,
        )
        if slits_3d:
            p_f["slits"] = _project_slits_to_2d(p_f, slits_3d)
        parts.append(p_f)

    # F8: Tailcone End Cap (Y = +85.5)
    pts_f8 = [fuselage_point(85.5, math.radians(d)) for d in RING_PHIS_DEG[:-1]]
    c_f8 = sum(pts_f8, Vector((0, 0, 0))) / len(pts_f8)
    verts_f8 = [c_f8] + pts_f8
    tris_f8 = [(0, (i + 1) % len(pts_f8) + 1, i + 1) for i in range(len(pts_f8))]
    parts.append(build_part_record(
        "F8", "胴体 後端キャップ", 2, 3,
        verts_f8, tris_f8,
        art_mode="3d_livery",
        manual_offset=(0.0, 22.0, 0.0),
    ))

    # T1: Vertical Stabilizer + Rudder (Exact 1:40 scale * 25.0 mm/m, explicit planar convex tris!)
    z52 = fuselage_point(52.0, 0.0).z - 0.4
    z72 = fuselage_point(72.0, 0.0).z - 0.4
    z85 = fuselage_point(85.5, 0.0).z - 0.4

    t1_loop_yz = [
        (105.0, 68.0),   # 0: TE top
        (92.0,  68.0),   # 1: Top LE
        (86.5,  63.2),   # 2: Upper LE corner
        (72.8,  44.0),   # 3: Main LE base / dorsal junction
        (52.0,  z52),    # 4: Dorsal forward tip on F6
        (72.0,  z72),    # 5: Saddle bend F7
        (85.5,  z85),    # 6: Saddle aft at F8 top
        (85.5,  24.2),   # 7: F8 bottom
        (93.8,  24.8),   # 8: Rounded white lower rudder corner
        (96.2,  28.0),   # 9: TE bottom
    ]
    verts_t1 = [Vector((t1_x_plane(y, z), y, z)) for y, z in t1_loop_yz]
    right_idx = {0: 0, 9: 9}
    for k in range(1, 9):
        y, z = t1_loop_yz[k]
        right_idx[k] = len(verts_t1)
        verts_t1.append(Vector((-t1_x_plane(y, z), y, z)))

    base_tris = [
        (0, 1, 2), (0, 2, 3),
        (3, 4, 5), (3, 5, 6),
        (0, 3, 6), (0, 6, 9),
        (6, 7, 8), (6, 8, 9),
    ]
    base_adj = [(0, 2), (0, 3), (3, 5), (3, 6), (0, 6), (6, 8), (6, 9)]
    tris_t1 = []
    adj_t1 = {(0, 9)}
    for a, b, c in base_tris:
        tris_t1.append((a, c, b))
        tris_t1.append((right_idx[a], right_idx[b], right_idx[c]))
    for u, v in base_adj:
        adj_t1.add((min(u, v), max(u, v)))
        ru, rv = right_idx[u], right_idx[v]
        adj_t1.add((min(ru, rv), max(ru, rv)))

    tabs_t1 = [
        {"edge": (0, 1), "depth": 1.6, "target": "T1上", "bevel": 20.0},
        {"edge": (2, 3), "depth": 2.4, "target": "T1前", "bevel": 24.0},
        {"edge": (3, 4), "depth": 2.0, "target": "T1背", "bevel": 26.0},
        {"edge": (4, 5), "depth": 2.8, "target": "F6上", "bevel": 26.0},
        {"edge": (5, 6), "depth": 2.8, "target": "F7上", "bevel": 26.0},
        {"edge": (6, 7), "depth": 2.2, "target": "F8", "bevel": 26.0},
        {"edge": (7, 8), "depth": 1.8, "target": "T1下", "bevel": 24.0},
        {"edge": (right_idx[4], right_idx[5]), "depth": 2.8, "target": "F6上", "bevel": 26.0},
        {"edge": (right_idx[5], right_idx[6]), "depth": 2.8, "target": "F7上", "bevel": 26.0},
        {"edge": (right_idx[6], right_idx[7]), "depth": 2.2, "target": "F8", "bevel": 26.0},
    ]
    parts.append(build_part_record(
        "T1", "垂直尾翼・ラダー (CATC紋章)", 2, 4,
        verts_t1, tris_t1,
        fold_edges=[((0, 9), "mountain")],
        tabs=tabs_t1,
        root_tri=10, root_align="y", adj_edges=adj_t1,
        art_mode="3d_livery",
        manual_offset=(0.0, 20.0, 22.0),
    ))

    # T2: Horizontal Stabilizer (1:40 exact scale: span = 98.4 mm, root chord 68.8..85.0, tip chord 74.5..85.0, Z=31.25)
    z_h = 31.25
    verts_t2 = [
        Vector((-49.2, 85.0, z_h)),
        Vector((0.0,   85.0, z_h)),
        Vector((49.2,  85.0, z_h)),
        Vector((-49.2, 74.5, z_h + 0.68)),
        Vector((0.0,   68.8, z_h + 1.25)),
        Vector((49.2,  74.5, z_h + 0.68)),
        Vector((-49.2, 74.5, z_h - 0.68)),
        Vector((0.0,   68.8, z_h - 1.25)),
        Vector((49.2,  74.5, z_h - 0.68)),
    ]
    tris_t2 = [
        (0, 1, 4), (0, 4, 3),
        (1, 2, 5), (1, 5, 4),
        (0, 7, 1), (0, 6, 7),
        (1, 8, 2), (1, 7, 8),
    ]
    adj_t2 = {(0, 1), (1, 2), (0, 4), (1, 4), (1, 5), (0, 7), (1, 7), (1, 8)}
    folds_t2 = [((0, 1), "mountain"), ((1, 2), "mountain"), ((1, 4), "valley"), ((1, 7), "valley")]
    tabs_t2 = [
        {"edge": (3, 4), "depth": 2.4, "target": "T2前縁", "bevel": 24.0},
        {"edge": (4, 5), "depth": 2.4, "target": "T2前縁", "bevel": 24.0},
        {"edge": (0, 3), "depth": 1.8, "target": "T2右端", "bevel": 28.0},
        {"edge": (2, 5), "depth": 1.8, "target": "T2左端", "bevel": 28.0},
    ]
    parts.append(build_part_record(
        "T2", "水平尾翼 (1:40スケール)", 2, 4,
        verts_t2, tris_t2,
        fold_edges=folds_t2,
        tabs=tabs_t2,
        root_tri=0, root_align="x", adj_edges=adj_t2,
        art_mode="3d_livery",
        manual_offset=(28.0, 18.0, 0.0),
    ))

    return parts


# ---------------------------------------------------------------------------
# 7. SHEET 3: TRUE-PLANFORM CUFFED WINGS & FULL-SPAN SPAR (W0, W1, W2, W3)
# ---------------------------------------------------------------------------

def build_wing_parts():
    parts = []

    # 1. W0-A & W0-B: Full-span 2-ply 5.5 deg Dihedral Spar (X = -128..+128 mm = 256 mm!)
    xs_w0 = [-128.0, -79.0, -14.5, 0.0, 14.5, 79.0, 128.0]
    def w0_z(x):
        ax = abs(x)
        if ax <= 14.5:
            return 17.5, 21.3
        t = (ax - 14.5) / (128.0 - 14.5)
        zc = WING_Z_ROOT + (ax - WING_X_ROOT_REF) * WING_DIHEDRAL_TAN
        h = lerp(3.8, 2.0, t)
        return zc - 0.5 * h, zc + 0.5 * h

    for pid_w0, title_w0, y_off, flip_w in (
        ("W0-A", "主翼 全幅スパー (表)", -0.15, False),
        ("W0-B", "主翼 全幅スパー (裏・貼合用)", +0.15, True),
    ):
        verts_w0 = [Vector((x, Y_SPAR + y_off, w0_z(x)[1])) for x in xs_w0] + \
                   [Vector((x, Y_SPAR + y_off, w0_z(x)[0])) for x in xs_w0]
        nw = len(xs_w0)
        tris_w0 = []
        adj_w0 = set()
        for i in range(nw - 1):
            a, b = i, i + 1
            c, d = nw + i, nw + i + 1
            if not flip_w:
                tris_w0.append((a, b, d))
                tris_w0.append((a, d, c))
            else:
                tris_w0.append((a, d, b))
                tris_w0.append((a, c, d))
            adj_w0.add((min(a, d), max(a, d)))
            if i > 0:
                adj_w0.add((min(a, c), max(a, c)))
        tabs_w0 = [
            {"edge": (nw + 2, nw + 3), "depth": 3.0, "target": "F4底", "bevel": 16.0},
            {"edge": (nw + 3, nw + 4), "depth": 3.0, "target": "F4底", "bevel": 16.0},
        ]
        p_w0 = build_part_record(
            pid_w0, title_w0, 3, 2,
            verts_w0, tris_w0,
            tabs=tabs_w0,
            ticks=[(3, nw + 3)],
            root_tri=0, root_align="x", adj_edges=adj_w0,
            art_mode="flat_spar", flat_color=(244, 244, 240),
            manual_offset=(0.0, y_off * 6.0, 20.0),
            is_skeleton=True,
        )
        # Add interlocking top half-notches for WR1 (|X|=79) and WR2 (|X|=124)
        slits_w0 = []
        for sgn in (1.0, -1.0):
            for xr_abs, lbl in ((WING_X_CUFF, "WR1"), (124.0, "WR2")):
                zb, zt = w0_z(xr_abs)
                zm = 0.5 * (zb + zt)
                slits_w0.append({
                    "p0_3d": Vector((sgn * xr_abs, Y_SPAR + y_off, zt)),
                    "p1_3d": Vector((sgn * xr_abs, Y_SPAR + y_off, zm)),
                    "height_mm": 0.70,
                    "kind": "slot_rect",
                    "label": lbl,
                })
        p_w0["slits"] = _project_slits_to_2d(p_w0, slits_w0)
        parts.append(p_w0)

    # 6-facet crisp low-poly airfoil profile
    airfoil_6 = [
        (1.00, 0.00),   # 0: Upper TE
        (0.62, 0.34),   # 1: Upper aft
        (0.28, 0.56),   # 2: Upper crest
        (0.00, 0.04),   # 3: Leading edge
        (0.28, -0.42),  # 4: Lower belly
        (0.62, -0.24),  # 5: Lower aft
        (1.00, 0.00),   # 6: Lower TE
    ]
    n_p = len(airfoil_6)  # 7

    def make_wing_panel(pid, title, side, x_in, x_out, cuff_in, cuff_out, root_fus_contoured, tabs_spec, m_off):
        y_le_in, y_te_in, z_in, th_in = wing_section_params(x_in, outboard_cuff=cuff_in)
        ch_in = y_te_in - y_le_in
        y_le_out, y_te_out, z_out, th_out = wing_section_params(x_out, outboard_cuff=cuff_out)
        ch_out = y_te_out - y_le_out

        ring_in, ring_out = [], []
        for s, zn in airfoil_6:
            yi = y_le_in + s * ch_in
            zi = z_in + zn * th_in
            xi = side * (fuselage_x_at_yz(yi, zi) if root_fus_contoured else x_in)
            ring_in.append(Vector((xi, yi, zi)))

            yo = y_le_out + s * ch_out
            zo = z_out + zn * th_out
            xo = side * x_out
            ring_out.append(Vector((xo, yo, zo)))

        verts = ring_in + ring_out
        tris, adj = [], set()
        for k in range(n_p - 1):
            a, b = k, k + 1
            c, d = n_p + k, n_p + k + 1
            if side > 0:
                tris.append((a, b, d))
                tris.append((a, d, c))
            else:
                tris.append((a, d, b))
                tris.append((a, c, d))
            adj.add((min(a, d), max(a, d)))
            if k > 0:
                adj.add((min(a, c), max(a, c)))
        adj.add((min(n_p - 1, 2 * n_p - 1), max(n_p - 1, 2 * n_p - 1)))

        folds = [((k, n_p + k), "mountain") for k in (1, 2, 3, 4, 5)]
        return build_part_record(
            pid, title, 3, 5,
            verts, tris,
            fold_edges=folds,
            tabs=tabs_spec,
            root_tri=4, root_align="x", adj_edges=adj,
            art_mode="3d_livery",
            manual_offset=m_off,
        )

    for side, tag in ((1.0, "L"), (-1.0, "R")):
        side_jp = "左" if side > 0 else "右"
        # W1-L/R: Inboard wing (fuselage -> cuff X=79.0)
        tabs_w1 = [{"edge": (0, n_p), "depth": 3.2, "target": "翼後縁", "bevel": 22.0, "clip": False}]
        for k in range(n_p - 1):
            tabs_w1.append({"edge": (k, k + 1), "depth": 2.8, "target": "胴体", "bevel": 28.0})
        for k in (1, 2, 3, 4):
            tabs_w1.append({"edge": (n_p + k, n_p + k + 1), "depth": 2.4, "target": f"WR1-{tag}", "bevel": 30.0})
        parts.append(make_wing_panel(
            f"W1-{tag}", f"{side_jp}主翼 内側 (W1)", side,
            WING_X_ROOT_REF, WING_X_CUFF, False, False, True, tabs_w1, (side * 16.0, 0.0, 0.0)
        ))

        # W2-L/R: Outboard Cuffed Wing (X=79.0 -> X=134.5, 2.2 mm NASA cuff step!)
        tabs_w2 = [{"edge": (0, n_p), "depth": 2.8, "target": "翼後縁", "bevel": 22.0, "clip": False}]
        for k in (1, 2, 3, 4):
            tabs_w2.append({"edge": (k, k + 1), "depth": 2.2, "target": f"WR1-{tag}", "bevel": 30.0})
            tabs_w2.append({"edge": (n_p + k, n_p + k + 1), "depth": 2.2, "target": f"W3-{tag}", "bevel": 30.0})
        parts.append(make_wing_panel(
            f"W2-{tag}", f"{side_jp}主翼 外側・段差付 (W2)", side,
            WING_X_CUFF, WING_X_TIP, True, True, False, tabs_w2, (side * 34.0, 0.0, 0.0)
        ))

        # W3-L/R: Upward-flared Cirrus Wingtip (X=134.5 -> 146.0)
        y_le_in, y_te_in, z_in, th_in = wing_section_params(WING_X_TIP, outboard_cuff=True)
        ch_in = y_te_in - y_le_in
        y_le_out, y_te_out, z_out, th_out = -12.0, -3.5, z_in + 2.2, 0.65
        ch_out = y_te_out - y_le_out
        ring_in = [Vector((side * WING_X_TIP, y_le_in + s * ch_in, z_in + zn * th_in)) for s, zn in airfoil_6]
        ring_out = [Vector((side * WING_X_WINGTIP_END, y_le_out + s * ch_out, z_out + zn * th_out)) for s, zn in airfoil_6]
        verts_w3 = ring_in + ring_out
        tris_w3, adj_w3 = [], set()
        for k in range(n_p - 1):
            a, b = k, k + 1
            c, d = n_p + k, n_p + k + 1
            if side > 0:
                tris_w3.append((a, b, d))
                tris_w3.append((a, d, c))
            else:
                tris_w3.append((a, d, b))
                tris_w3.append((a, c, d))
            adj_w3.add((min(a, d), max(a, d)))
            if k > 0:
                adj_w3.add((min(a, c), max(a, c)))
        adj_w3.add((min(n_p - 1, 2 * n_p - 1), max(n_p - 1, 2 * n_p - 1)))
        tabs_w3 = [
            {"edge": (0, n_p), "depth": 2.2, "target": "チップ後縁", "bevel": 22.0, "clip": False},
            {"edge": (n_p + 1, n_p + 2), "depth": 1.2, "target": "端", "bevel": 28.0},
            {"edge": (n_p + 4, n_p + 5), "depth": 1.2, "target": "端", "bevel": 28.0},
        ]
        parts.append(build_part_record(
            f"W3-{tag}", f"{side_jp}ウイングチップ", 3, 5,
            verts_w3, tris_w3,
            fold_edges=[((3, n_p + 3), "mountain")],
            tabs=tabs_w3,
            root_tri=4, root_align="x", adj_edges=adj_w3,
            art_mode="3d_livery",
            manual_offset=(side * 46.0, 0.0, 2.0),
        ))

    return parts


# ---------------------------------------------------------------------------
# 8. SHEET 4: PROPULSION, FACETED LANDING GEAR & OPTIONAL DETAILS
# ---------------------------------------------------------------------------

def build_propulsion_parts():
    parts = []
    hub_z = 32.5
    y_back = -82.5
    y_tip = -93.0
    r0 = 4.75  # 1:40 exact spinner (0.190 m * 25 = 4.75 mm, diameter 9.5 mm)

    # P0: Circular Spinner Backplate (Ø9.5 mm)
    n_s = 12
    verts_p0 = [Vector((0.0, y_back, hub_z))]
    for i in range(n_s):
        ang = 2.0 * math.pi * i / n_s
        verts_p0.append(Vector((r0 * math.cos(ang), y_back, hub_z + r0 * math.sin(ang))))
    tris_p0 = [(0, i + 1, (i + 1) % n_s + 1) for i in range(n_s)]
    parts.append(build_part_record(
        "P0", "スピナー背板", 4, 6,
        verts_p0, tris_p0,
        art_mode="flat_p0", flat_color=(248, 248, 250),
        manual_offset=(0.0, -22.0, 0.0),
    ))

    # P1: 1-Piece 8-Faceted Pointed Black Spinner Cone (Ø9.5 -> Ø0.6 mm, Y = -82.5 -> -93.0)
    n_cone = 8
    verts_p1 = []
    for k in range(n_cone + 1):
        ang = 2.0 * math.pi * k / n_cone
        verts_p1.append(Vector((r0 * math.cos(ang), y_back, hub_z + r0 * math.sin(ang))))
    for k in range(n_cone + 1):
        ang = 2.0 * math.pi * k / n_cone
        verts_p1.append(Vector((0.45 * math.cos(ang), y_tip, hub_z + 0.45 * math.sin(ang))))
    tris_p1 = []
    adj_p1 = set()
    folds_p1 = []
    for k in range(n_cone):
        a, b = k, k + 1
        c, d = (n_cone + 1) + k, (n_cone + 1) + k + 1
        tris_p1.append((a, b, d))
        tris_p1.append((a, d, c))
        adj_p1.add((min(a, d), max(a, d)))
        if k > 0:
            adj_p1.add((min(a, c), max(a, c)))
            folds_p1.append(((a, c), "mountain"))
    tabs_p1 = [{"edge": (0, n_cone + 1), "depth": 2.4, "target": "P1端", "bevel": 22.0, "clip": False}]
    parts.append(build_part_record(
        "P1", "8面体スピナーコーン", 4, 6,
        verts_p1, tris_p1,
        fold_edges=folds_p1,
        tabs=tabs_p1,
        root_tri=0, root_align="x", adj_edges=adj_p1,
        art_mode="flat_spinner", flat_color=(24, 26, 30),
        manual_offset=(0.0, -32.0, 0.0),
    ))

    # P3a, P3b, P3c: 3 Fold-Over Laminated 1:40 Scimitar Blades (R = 3.2..24.75 mm)
    blade_prof = [
        (0.00, -1.2, 1.2),
        (0.25, -2.2, 2.3),
        (0.55, -2.6, 2.5),
        (0.84, -2.4, 2.0),
        (0.95, -1.8, 1.1),
        (1.00, -1.0, 0.3),
    ]
    for pid, title, ang_deg in (("P3a", "プロペラ羽根 A", 10.0), ("P3b", "プロペラ羽根 B", 130.0), ("P3c", "プロペラ羽根 C", 250.0)):
        ang = math.radians(ang_deg)
        ca, sa = math.cos(ang), math.sin(ang)
        pitch = math.radians(24.0)
        cp, sp = math.cos(pitch), math.sin(pitch)
        y_prop = -84.2

        def b_pt(rf, x_loc, side_y):
            r = lerp(3.2, 24.75, rf)
            px = x_loc * cp
            py = x_loc * sp + side_y * 0.20
            wx = px * ca + r * sa
            wz = -px * sa + r * ca + hub_z
            return Vector((wx, y_prop + py, wz))

        verts_b = [b_pt(rf, xl, -1.0) for rf, xl, xr in blade_prof] + [b_pt(rf, xr, -1.0) for rf, xl, xr in blade_prof]
        for k in range(5):
            verts_b.append(b_pt(blade_prof[k][0], blade_prof[k][1], +1.0))
        for k in range(5):
            verts_b.append(b_pt(blade_prof[k][0], blade_prof[k][2], +1.0))
        tris_b, adj_b = [], set()
        for k in range(5):
            a, b, c, d = k, k + 1, 6 + k, 6 + k + 1
            tris_b.append((a, b, d))
            tris_b.append((a, d, c))
            adj_b.add((min(a, d), max(a, d)))
            if k > 0:
                adj_b.add((min(a, c), max(a, c)))
        adj_b.add((5, 11))
        for k in range(5):
            a = 12 + k
            b = 12 + k + 1 if k < 4 else 5
            c = 17 + k
            d = 17 + k + 1 if k < 4 else 11
            tris_b.append((a, d, b))
            tris_b.append((a, c, d))
            adj_b.add((min(a, d), max(a, d)))
            if k > 0:
                adj_b.add((min(a, c), max(a, c)))
        parts.append(build_part_record(
            pid, title, 4, 6,
            verts_b, tris_b,
            fold_edges=[((5, 11), "mountain")],
            tabs=[{"edge": (0, 6), "depth": 2.4, "target": "P0", "bevel": 18.0, "clip": False}],
            root_tri=0, root_align="y", adj_edges=adj_b,
            art_mode="flat_prop", flat_color=(24, 26, 30),
            manual_offset=(12.0 * sa, -12.0, 12.0 * ca),
        ))

    return parts


def _build_wheel_pant(pid, title, cx, yf, ya, zb, zd, hw, m_off):
    y_len = ya - yf
    h_pan = zd - zb
    spine_knots = [
        (0.00, 0.25), (0.08, 0.68), (0.24, 0.96), (0.42, 0.99),
        (0.64, 0.66), (0.84, 0.42), (1.00, 0.24),
    ]
    skirt_pts_yz = [
        (yf + 0.00 * y_len, zb + 0.25 * h_pan),
        (yf + 0.08 * y_len, zb + 0.03 * h_pan),
        (yf + 0.26 * y_len, zb),
        (yf + 0.56 * y_len, zb),
        (yf + 0.80 * y_len, zb + 0.04 * h_pan),
        (yf + 1.00 * y_len, zb + 0.24 * h_pan),
    ]
    def shw(idx):
        return hw * (0.45 if idx in (0, 6) else 0.72 if idx in (1, 5) else 0.88)

    verts = [Vector((cx + shw(i), yf + ty * y_len, zb + tz * h_pan)) for i, (ty, tz) in enumerate(spine_knots)] + \
            [Vector((cx - shw(i), yf + ty * y_len, zb + tz * h_pan)) for i, (ty, tz) in enumerate(spine_knots)]
    tris, adj = [], set()
    folds = []
    for i in range(6):
        a, b, c, d = i, i + 1, 7 + i, 7 + i + 1
        tris.append((a, b, d))
        tris.append((a, d, c))
        adj.add((min(a, d), max(a, d)))
        if i > 0:
            adj.add((min(a, c), max(a, c)))
            folds.append(((a, c), "mountain"))
    adj.add((6, 13))

    skirt_hw = [0.45, 0.84, 0.95, 0.95, 0.80, 0.45]
    p_sk = len(verts)
    for (sy, sz), sc in zip(skirt_pts_yz, skirt_hw):
        verts.append(Vector((cx + hw * sc, sy, sz)))
    p_top = {2: 2, 3: 3}
    for k in (0, 1, 4, 5, 6):
        p_top[k] = len(verts)
        verts.append(verts[k].copy())
    adj.add((2, 3))
    for seg_tri, seg_adj in [
        ((p_top[2], p_sk + 2, p_sk + 3), [(p_top[2], p_sk + 3), (p_top[2], p_sk + 2), (p_sk + 3, p_top[3])]),
        ((p_top[2], p_sk + 3, p_top[3]), []),
        ((p_top[1], p_sk + 1, p_sk + 2), [(p_top[1], p_sk + 2), (p_top[1], p_sk + 1)]),
        ((p_top[1], p_sk + 2, p_top[2]), []),
        ((p_top[0], p_sk + 0, p_sk + 1), [(p_top[0], p_sk + 1)]),
        ((p_top[0], p_sk + 1, p_top[1]), []),
        ((p_top[3], p_sk + 3, p_sk + 4), [(p_top[3], p_sk + 4), (p_top[4], p_sk + 4)]),
        ((p_top[3], p_sk + 4, p_top[4]), []),
        ((p_top[4], p_sk + 4, p_top[5]), [(p_top[5], p_sk + 4)]),
        ((p_top[5], p_sk + 4, p_sk + 5), [(p_top[5], p_sk + 5)]),
        ((p_top[5], p_sk + 5, p_top[6]), []),
    ]:
        tris.append(seg_tri)
        for u, v in seg_adj:
            adj.add((min(u, v), max(u, v)))

    s_sk = len(verts)
    for (sy, sz), sc in zip(skirt_pts_yz, skirt_hw):
        verts.append(Vector((cx - hw * sc, sy, sz)))
    s_top = {2: 9, 3: 10}
    for k in (0, 1, 4, 5, 6):
        s_top[k] = len(verts)
        verts.append(verts[7 + k].copy())
    adj.add((9, 10))
    for seg_tri, seg_adj in [
        ((s_top[2], s_sk + 3, s_sk + 2), [(s_top[2], s_sk + 3), (s_top[2], s_sk + 2), (s_sk + 3, s_top[3])]),
        ((s_top[2], s_top[3], s_sk + 3), []),
        ((s_top[1], s_sk + 2, s_sk + 1), [(s_top[1], s_sk + 2), (s_top[1], s_sk + 1)]),
        ((s_top[1], s_top[2], s_sk + 2), []),
        ((s_top[0], s_sk + 1, s_sk + 0), [(s_top[0], s_sk + 1)]),
        ((s_top[0], s_top[1], s_sk + 1), []),
        ((s_top[3], s_sk + 4, s_sk + 3), [(s_top[3], s_sk + 4), (s_top[4], s_sk + 4)]),
        ((s_top[3], s_top[4], s_sk + 4), []),
        ((s_top[4], s_top[5], s_sk + 4), [(s_top[5], s_sk + 4)]),
        ((s_top[5], s_sk + 5, s_sk + 4), [(s_top[5], s_sk + 5)]),
        ((s_top[5], s_top[6], s_sk + 5), []),
    ]:
        tris.append(seg_tri)
        for u, v in seg_adj:
            adj.add((min(u, v), max(u, v)))

    folds.extend([((2, 3), "mountain"), ((9, 10), "mountain")])
    tabs = [
        {"edge": (0, 1), "depth": 1.6, "target": "側壁", "bevel": 32.0},
        {"edge": (4, 5), "depth": 1.6, "target": "側壁", "bevel": 32.0},
        {"edge": (5, 6), "depth": 1.5, "target": "側壁", "bevel": 32.0},
        {"edge": (7, 8), "depth": 1.6, "target": "側壁", "bevel": 32.0},
        {"edge": (11, 12), "depth": 1.6, "target": "側壁", "bevel": 32.0},
        {"edge": (12, 13), "depth": 1.5, "target": "側壁", "bevel": 32.0},
    ]
    return build_part_record(
        pid, title, 4, 7,
        verts, tris,
        fold_edges=folds, tabs=tabs,
        root_tri=4, root_align="y", adj_edges=adj,
        art_mode="3d_wheelpant",
        extra_meta={"wp_yf": yf, "wp_ya": ya, "wp_zb": zb, "wp_zd": zd},
        manual_offset=m_off,
    )


def _build_drum_tire(pid_prefix, title, cx, cy, radius, width, is_nose, m_off):
    parts = []
    cz = radius
    n_seg = 12
    hw = 0.5 * width
    verts_tr = [Vector((cx - hw, cy + radius * math.cos(2 * math.pi * k / n_seg), cz + radius * math.sin(2 * math.pi * k / n_seg))) for k in range(n_seg + 1)] + \
               [Vector((cx + hw, cy + radius * math.cos(2 * math.pi * k / n_seg), cz + radius * math.sin(2 * math.pi * k / n_seg))) for k in range(n_seg + 1)]
    tris_tr, adj_tr = [], set()
    for k in range(n_seg):
        a, b, c, d = k, k + 1, (n_seg + 1) + k, (n_seg + 1) + k + 1
        tris_tr.append((a, b, d))
        tris_tr.append((a, d, c))
        adj_tr.add((min(a, d), max(a, d)))
        if k > 0:
            adj_tr.add((min(a, c), max(a, c)))
    tabs_tr = [{"edge": (0, n_seg + 1), "depth": 2.4, "target": "継目", "bevel": 22.0, "clip": False}]
    for k in range(0, n_seg, 2):
        tabs_tr.append({"edge": (k, k + 1), "depth": 1.8, "target": "側面", "bevel": 30.0})
        tabs_tr.append({"edge": (n_seg + 1 + k, n_seg + 2 + k), "depth": 1.8, "target": "側面", "bevel": 30.0})
    parts.append(build_part_record(
        pid_prefix, f"{title} トレッド", 4, 7,
        verts_tr, tris_tr, tabs=tabs_tr,
        root_tri=0, root_align="x", adj_edges=adj_tr,
        art_mode="flat_tire_tread", flat_color=(36, 38, 42),
        manual_offset=m_off,
    ))
    for sx, dtag in ((1.0, "L"), (-1.0, "R")):
        verts_d = [Vector((cx + sx * hw, cy, cz))] + [
            Vector((cx + sx * hw, cy + radius * math.cos(2 * math.pi * k / n_seg), cz + radius * math.sin(2 * math.pi * k / n_seg)))
            for k in range(n_seg)
        ]
        tris_d = [(0, k + 1, (k + 1) % n_seg + 1) if sx > 0 else (0, (k + 1) % n_seg + 1, k + 1) for k in range(n_seg)]
        parts.append(build_part_record(
            f"{pid_prefix}-{dtag}", f"{title} ({dtag})", 4, 7,
            verts_d, tris_d,
            art_mode="flat_wheel_disc", flat_color=(36, 38, 42),
            extra_meta={"is_nose": is_nose, "hub_r": radius * 0.50},
            manual_offset=m_off,
        ))
    return parts


def _build_strut(pid, title, p_top, p_bot, w_top, w_bot, t_top, t_bot, m_off):
    axis = (p_bot - p_top).normalized()
    ref = Vector((0.0, 1.0, 0.0)) if abs(axis.y) < 0.8 else Vector((1.0, 0.0, 0.0))
    u = axis.cross(ref).normalized()
    v = axis.cross(u).normalized()
    angles = [0.0, 2 * math.pi / 3, 4 * math.pi / 3, 0.0]
    verts = [p_top + (u * math.cos(a) + v * math.sin(a)) * w_top for a in angles] + \
            [p_bot + (u * math.cos(a) + v * math.sin(a)) * w_bot for a in angles]
    tris, adj = [], set()
    for k in range(3):
        a, b, c, d = k, k + 1, 4 + k, 4 + k + 1
        tris.append((a, b, d))
        tris.append((a, d, c))
        adj.add((min(a, d), max(a, d)))
        if k > 0:
            adj.add((min(a, c), max(a, c)))
    tabs = [
        {"edge": (0, 4), "depth": 2.4, "target": "継目", "bevel": 18.0, "clip": False},
        {"edge": (0, 1), "depth": 2.8, "target": t_top, "bevel": 25.0},
        {"edge": (1, 2), "depth": 2.8, "target": t_top, "bevel": 25.0},
        {"edge": (4, 5), "depth": 2.8, "target": t_bot, "bevel": 25.0},
        {"edge": (5, 6), "depth": 2.8, "target": t_bot, "bevel": 25.0},
    ]
    return build_part_record(
        pid, title, 4, 7,
        verts, tris,
        fold_edges=[((1, 5), "mountain"), ((2, 6), "mountain")],
        tabs=tabs, root_tri=0, root_align="y", adj_edges=adj,
        art_mode="flat_white", flat_color=(250, 250, 252),
        manual_offset=m_off,
    )


def build_gear_parts():
    parts = []
    # 1:40 exact landing gear coordinates (`cirrus_sr22_catc/scripts/02_propulsion_gear_cockpit.py * 25.0`)
    parts.append(_build_wheel_pant("G1", "前脚パンツ", 0.0, -78.5, -61.0, 2.6, 10.6, 2.7, (0.0, -14.0, -14.0)))
    parts.extend(_build_drum_tire("G2", "前脚タイヤ", 0.0, -71.5, 4.75, 3.2, True, (0.0, -14.0, -24.0)))
    parts.append(_build_strut(
        "G3", "前脚ストラット",
        Vector((0.0, -58.0, 18.5)), Vector((0.0, -71.0, 10.2)),
        1.45, 1.15, "F2底", "G1上", (0.0, -10.0, -8.0)
    ))
    for side, tag, cx_p, m_off in ((1.0, "L", 36.5, (14.0, 0.0, -14.0)), (-1.0, "R", -36.5, (-14.0, 0.0, -14.0))):
        parts.append(_build_wheel_pant(
            f"G4-{tag}", f"主脚パンツ({'左' if side > 0 else '右'})",
            cx_p, -24.0, -2.5, 2.9, 12.2, 3.3, m_off
        ))
        parts.extend(_build_drum_tire(
            f"G5-{tag}", f"主脚タイヤ({'左' if side > 0 else '右'})",
            cx_p, -15.5, 5.5, 4.2, False, (m_off[0], m_off[1], m_off[2] - 10.0)
        ))
        parts.append(_build_strut(
            f"G6-{tag}", f"主脚ストラット({'左' if side > 0 else '右'})",
            Vector((side * 27.0, -19.5, 18.6)), Vector((cx_p, -15.5, 11.7)),
            1.9, 1.4, f"W1-{tag}下面", f"G4-{tag}上", (m_off[0] * 0.7, 0.0, -7.0)
        ))
    return parts


def build_optional_details():
    parts = []
    for side, tag in ((1.0, "L"), (-1.0, "R")):
        verts = [
            Vector((side * 12.5, 8.5, 18.2)),
            Vector((side * 12.5, 11.5, 18.2)),
            Vector((side * 16.0, 11.5, 11.5)),
            Vector((side * 16.0, 14.0, 11.5)),
            Vector((side * 12.5, 8.5, 17.9)),
            Vector((side * 12.5, 11.5, 17.9)),
        ]
        tris = [(0, 1, 3), (0, 3, 2), (2, 3, 5), (2, 5, 4)]
        adj = {(0, 3), (2, 3), (2, 5)}
        parts.append(build_part_record(
            f"D1-{tag}", f"乗降ステップ({'左' if side > 0 else '右'})", 4, 8,
            verts, tris, fold_edges=[((2, 3), "mountain")],
            tabs=[{"edge": (0, 1), "depth": 2.0, "target": "胴体下", "bevel": 24.0}],
            root_tri=0, root_align="x", adj_edges=adj,
            art_mode="flat_white", flat_color=(250, 250, 252),
            manual_offset=(side * 10.0, 5.0, -5.0), is_optional=True,
        ))

    z_r = fuselage_point(-4.5, 0.0).z - 0.3
    verts_d2 = [
        Vector((0.12, -4.5, z_r)), Vector((0.12, 0.5, z_r)),
        Vector((0.0, 4.8, z_r + 8.5)), Vector((0.0, 2.5, z_r + 8.5)),
        Vector((-0.12, -4.5, z_r)), Vector((-0.12, 0.5, z_r)),
    ]
    tris_d2 = [(0, 1, 2), (0, 2, 3), (3, 2, 5), (3, 5, 4)]
    parts.append(build_part_record(
        "D2", "屋根 COMアンテナ", 4, 8,
        verts_d2, tris_d2, fold_edges=[((2, 3), "mountain")],
        tabs=[{"edge": (0, 1), "depth": 2.0, "target": "F4上", "bevel": 25.0},
              {"edge": (4, 5), "depth": 2.0, "target": "F4上", "bevel": 25.0}],
        root_tri=0, root_align="y", adj_edges={(0, 2), (2, 3), (3, 5)},
        art_mode="flat_white", flat_color=(250, 250, 252),
        manual_offset=(0.0, 0.0, 14.0), is_optional=True,
    ))

    z_b = fuselage_point(11.0, math.pi).z + 0.3
    verts_d3 = [
        Vector((0.12, 10.0, z_b)), Vector((0.12, 13.5, z_b)),
        Vector((0.0, 16.0, z_b - 4.8)), Vector((0.0, 12.2, z_b - 4.8)),
        Vector((-0.12, 10.0, z_b)), Vector((-0.12, 13.5, z_b)),
    ]
    tris_d3 = [(0, 2, 1), (0, 3, 2), (3, 5, 2), (3, 4, 5)]
    parts.append(build_part_record(
        "D3", "下面ブレードアンテナ", 4, 8,
        verts_d3, tris_d3, fold_edges=[((2, 3), "mountain")],
        tabs=[{"edge": (0, 1), "depth": 2.0, "target": "F5底", "bevel": 25.0},
              {"edge": (4, 5), "depth": 2.0, "target": "F5底", "bevel": 25.0}],
        root_tri=0, root_align="y", adj_edges={(0, 2), (2, 3), (3, 5)},
        art_mode="flat_white", flat_color=(250, 250, 252),
        manual_offset=(0.0, 6.0, -10.0), is_optional=True,
    ))
    return parts


# ---------------------------------------------------------------------------
# 9. 300 DPI LIVERY RASTERIZER (1:40 EXACT SCALE)
# ---------------------------------------------------------------------------

def _rasterize_font_triangles(text_str, size_mm, space_char=1.03, x_condense=0.78):
    font_path = r"C:\Windows\Fonts\arialbd.ttf"
    cd = bpy.data.curves.new(name="__TmpFont", type='FONT')
    cd.body = text_str
    cd.size = size_mm
    cd.align_x = 'CENTER'
    cd.align_y = 'CENTER'
    cd.space_character = space_char
    cd.resolution_u = 8
    cd.fill_mode = 'FRONT'
    if os.path.exists(font_path):
        cd.font = bpy.data.fonts.load(font_path, check_existing=True)
    obj = bpy.data.objects.new("__TmpFontObj", cd)
    bpy.context.scene.collection.objects.link(obj)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.curves.remove(cd)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    tris_2d = [[(v.co.x * x_condense, v.co.y) for v in f.verts] for f in bm.faces if len(f.verts) == 3]
    bm.free()
    bpy.data.meshes.remove(mesh)
    return tris_2d


def _rasterize_tris_to_mask(tris_2d, u_grid, v_grid):
    mask = np.zeros(u_grid.shape, dtype=bool)
    for (x0, y0), (x1, y1), (x2, y2) in tris_2d:
        xmin, xmax = min(x0, x1, x2), max(x0, x1, x2)
        ymin, ymax = min(y0, y1, y2), max(y0, y1, y2)
        bb = (u_grid >= xmin) & (u_grid <= xmax) & (v_grid >= ymin) & (v_grid <= ymax)
        if not np.any(bb):
            continue
        u, v = u_grid[bb], v_grid[bb]
        e0 = (x1 - x0) * (v - y0) - (y1 - y0) * (u - x0)
        e1 = (x2 - x1) * (v - y1) - (y2 - y1) * (u - x1)
        e2 = (x0 - x2) * (v - y2) - (y0 - y2) * (u - x2)
        hit = ((e0 >= 0) & (e1 >= 0) & (e2 >= 0)) | ((e0 <= 0) & (e1 <= 0) & (e2 <= 0))
        if np.any(hit):
            sub = mask[bb]
            sub[hit] = True
            mask[bb] = sub
    return mask


def _rounded_poly_2d(corners, radii, segs=8):
    n = len(corners)
    pts = []
    for i in range(n):
        p_prev, p_curr, p_next = Vector(corners[(i - 1) % n]), Vector(corners[i]), Vector(corners[(i + 1) % n])
        r = radii[i]
        d1, d2 = p_prev - p_curr, p_next - p_curr
        l1, l2 = d1.length, d2.length
        u1, u2 = d1 / l1, d2 / l2
        ang = math.acos(max(-0.999, min(0.999, u1.dot(u2))))
        tan_h = math.tan(0.5 * ang)
        dist = min(r / tan_h, 0.42 * min(l1, l2))
        r_eff = dist * tan_h
        t1, t2 = p_curr + u1 * dist, p_curr + u2 * dist
        center = p_curr + (u1 + u2).normalized() * math.hypot(dist, r_eff)
        a1, a2 = math.atan2(t1.y - center.y, t1.x - center.x), math.atan2(t2.y - center.y, t2.x - center.x)
        da = a2 - a1
        while da > math.pi:
            da -= 2 * math.pi
        while da < -math.pi:
            da += 2 * math.pi
        for k in range(segs + 1):
            a = a1 + da * (k / float(segs))
            pts.append((center.x + r_eff * math.cos(a), center.y + r_eff * math.sin(a)))
    return pts


def _point_in_poly_dist(pts_poly, u_arr, v_arr):
    poly = np.asarray(pts_poly, dtype=np.float32)
    n = len(poly)
    inside = np.zeros(u_arr.shape, dtype=bool)
    j = n - 1
    for i in range(n):
        xi, yi, xj, yj = poly[i, 0], poly[i, 1], poly[j, 0], poly[j, 1]
        cond = ((yi > v_arr) != (yj > v_arr)) & (u_arr < (xj - xi) * (v_arr - yi) / (yj - yi + 1e-12) + xi)
        inside ^= cond
        j = i
    min_d2 = np.full(u_arr.shape, 1e9, dtype=np.float32)
    for i in range(n):
        ax, ay = poly[i, 0], poly[i, 1]
        bx, by = poly[(i + 1) % n, 0], poly[(i + 1) % n, 1]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy + 1e-12
        t = np.clip(((u_arr - ax) * dx + (v_arr - ay) * dy) / l2, 0.0, 1.0)
        d2 = (u_arr - (ax + t * dx)) ** 2 + (v_arr - (ay + t * dy)) ** 2
        min_d2 = np.minimum(min_d2, d2)
    dist = np.sqrt(min_d2)
    return np.where(inside, dist, -dist)


class LiveryOracleScale:
    """Analytic 1:40 CATC Livery & Window Evaluator."""

    def __init__(self):
        self.col_red = np.array([182.0, 18.0, 14.0], dtype=np.float32)
        self.col_white = np.array([250.0, 250.0, 252.0], dtype=np.float32)
        self.col_black = np.array([22.0, 24.0, 28.0], dtype=np.float32)
        self.col_charcoal = np.array([76.0, 82.0, 92.0], dtype=np.float32)
        self.col_intake = np.array([24.0, 26.0, 30.0], dtype=np.float32)
        self.col_nav_red = np.array([220.0, 32.0, 28.0], dtype=np.float32)
        self.col_nav_green = np.array([28.0, 175.0, 72.0], dtype=np.float32)

        # Red/white S-curve knots from 03_materials_livery.py * 25.0 mm/m
        ky_m = np.array([-3.40, -3.00, -2.60, -2.15, -1.40, -0.85, -0.30, 0.25, 0.80, 1.45, 2.30, 3.10, 4.28])
        kz_m = np.array([ 1.17,  1.15,  1.13,  1.09,  1.075, 1.12,  1.25, 1.41, 1.465, 1.41, 1.36, 1.34, 1.325])
        yd = np.linspace(-85.0, 108.0, 512)
        zr = np.interp(yd, ky_m * SCALE_MM_PER_M, kz_m * SCALE_MM_PER_M)
        ker = np.hanning(25)
        ker /= ker.sum()
        self.y_dense = yd
        self.z_dense = np.convolve(np.pad(zr, 12, mode='edge'), ker, mode='valid')

        # Window polygons from 01_airframe.py * 25.0 mm/m
        ws_c = [(-2.06 * 25, 1.66 * 25), (-2.06 * 25, 1.82 * 25), (-1.62 * 25, 2.12 * 25),
                (-1.29 * 25, 2.24 * 25), (-1.24 * 25, 1.98 * 25), (-1.54 * 25, 1.495 * 25), (-1.80 * 25, 1.555 * 25)]
        dr_c = [(-1.39 * 25, 1.495 * 25), (-1.12 * 25, 1.985 * 25), (-0.80 * 25, 1.995 * 25),
                (-0.44 * 25, 1.968 * 25), (-0.56 * 25, 1.495 * 25)]
        rr_c = [(-0.40 * 25, 1.498 * 25), (-0.28 * 25, 1.948 * 25), (0.04 * 25, 1.892 * 25),
                (0.34 * 25, 1.775 * 25), (0.50 * 25, 1.655 * 25), (0.24 * 25, 1.540 * 25), (-0.10 * 25, 1.506 * 25)]
        self.win_ws = _rounded_poly_2d(ws_c, [0.75, 0.75, 1.0, 0.4, 1.5, 1.6, 1.5])
        self.win_door = _rounded_poly_2d(dr_c, [1.4, 1.5, 1.0, 1.4, 1.4])
        self.win_rear = _rounded_poly_2d(rr_c, [1.2, 1.3, 3.5, 3.5, 1.7, 3.5, 3.0])

        print("Rasterizing 1:40 vector fonts for JA71MA & 71...", flush=True)
        self.glyphs_ja71ma_fus = _rasterize_font_triangles("JA71MA", 12.2, space_char=1.03, x_condense=0.78)
        self.glyphs_71_nose = _rasterize_font_triangles("71", 4.8, space_char=1.03, x_condense=0.80)
        self.glyphs_71_tail = _rasterize_font_triangles("71", 5.5, space_char=1.02, x_condense=0.80)
        self.glyphs_ja71ma_wing = _rasterize_font_triangles("JA71MA", 14.5, space_char=1.05, x_condense=0.80)

        self.emblem_rgba = load_png_via_blender(os.path.join(ORIG_TEX_DIR, "catc_tail_emblem.png"))

    def eval_livery_3d(self, part_id, X, Y, Z):
        shape = X.shape
        rgb = np.broadcast_to(self.col_white, shape + (3,)).copy()

        if part_id.startswith("F") or part_id == "T1":
            z_edge = np.interp(Y, self.y_dense, self.z_dense)
            dz = Z - z_edge
            aa = 0.12

            def smask(val, edge):
                t = np.clip((val - edge) / aa + 0.5, 0.0, 1.0)
                return t * t * (3.0 - 2.0 * t)

            w_blk = 0.48 + 0.65 * np.exp(-((Y - 2.5) / 13.0) ** 2)
            t_sw = np.clip((Y - (-18.75)) / (26.25 - (-18.75)), 0.0, 1.0)
            env_sw = np.maximum(0.0, np.sin(np.pi * t_sw)) ** 1.25
            dz_sw_top = -0.60 - w_blk - 0.65 * env_sw
            dz_sw_bot = dz_sw_top - 0.42 * env_sw

            m_red = smask(dz, 0.0)
            m_red_hair = smask(dz, -0.40) * (1.0 - smask(dz, -0.20))
            m_blk = smask(dz, -0.60 - w_blk) * (1.0 - smask(dz, -0.60))
            m_char = smask(dz, dz_sw_bot) * (1.0 - smask(dz, dz_sw_top)) * (env_sw > 0.03)

            rgb = rgb * (1.0 - m_red[..., None]) + self.col_red * m_red[..., None]
            rgb = rgb * (1.0 - m_red_hair[..., None]) + self.col_red * m_red_hair[..., None]
            rgb = rgb * (1.0 - m_blk[..., None]) + self.col_black * m_blk[..., None]
            rgb = rgb * (1.0 - m_char[..., None]) + self.col_charcoal * m_char[..., None]

            if part_id in ("F1", "F2", "F3", "F4", "F5", "F6"):
                fw = (np.abs(Y - (-53.0)) < 0.15) & (Z > 17.5) & (Z < 42.0)
                rgb[fw] *= 0.88
                cs = (np.abs(Z - 32.0) < 0.14) & (Y > -82.5) & (Y < -53.0)
                rgb[cs] *= 0.88
                ds1 = ((np.abs(Y - (-35.5)) < 0.15) | (np.abs(Y - (-12.0)) < 0.15)) & (Z > 24.5) & (Z < 49.0) & (np.abs(X) > 6.0)
                ds2 = (np.abs(Z - 24.5) < 0.15) & (Y > -35.5) & (Y < -12.0) & (np.abs(X) > 6.0)
                rgb[ds1 | ds2] *= 0.85

            if part_id in ("F5", "F6"):
                b1 = ((np.abs(Y - 4.5) < 0.14) | (np.abs(Y - 20.5) < 0.14)) & (Z > 21.0) & (Z < 34.5) & (X > 4.0)
                b2 = ((np.abs(Z - 21.0) < 0.14) | (np.abs(Z - 34.5) < 0.14)) & (Y > 4.5) & (Y < 20.5) & (X > 4.0)
                rgb[b1 | b2] *= 0.86
                c1 = ((np.abs(Y - 15.5) < 0.14) | (np.abs(Y - 29.0) < 0.14)) & (np.abs(X) < 3.6) & (Z > 41.0)
                c2 = (np.abs(np.abs(X) - 3.6) < 0.14) & (Y > 15.5) & (Y < 29.0) & (Z > 41.0)
                rgb[c1 | c2] *= 0.84

            if part_id in ("F0", "F1"):
                # Twin nostrils clear of R=4.75 spinner rim!
                for side_n in (-1.0, 1.0):
                    d_nos = ((X - side_n * 6.25) / 1.35) ** 2 + ((Z - 33.1) / 1.10) ** 2
                    m_in = (d_nos <= 1.0) & (Y < -76.0)
                    m_rim = (d_nos > 1.0) & (d_nos <= 1.30) & (Y < -76.0)
                    rgb[m_in] = self.col_intake
                    rgb[m_rim] = self.col_charcoal
                m_chin = (np.abs(X) < 2.0) & (Z > 24.8) & (Z < 26.6) & (Y < -75.0)
                rgb[m_chin] = self.col_intake
                m_lamp = (X ** 2 + (Z - 25.7) ** 2) <= 0.65 ** 2
                rgb[m_lamp & (Y < -76.0)] = np.array([235.0, 240.0, 248.0])

            if part_id in ("F3", "F4", "F5"):
                d_ws = np.where((Z > 37.0) & (Y > -53.0) & (Y < -29.0), _point_in_poly_dist(self.win_ws, Y, Z), -10.0)
                side_zone = np.abs(X) > 6.5
                d_dr = np.where(side_zone, _point_in_poly_dist(self.win_door, Y, Z), -10.0)
                d_rr = np.where(side_zone, _point_in_poly_dist(self.win_rear, Y, Z), -10.0)
                d_win = np.maximum(d_ws, np.maximum(d_dr, d_rr))

                grad_t = np.clip((Z - 36.5) / 16.0, 0.0, 1.0)
                glass_base = (1.0 - grad_t[..., None]) * np.array([86.0, 118.0, 146.0]) + grad_t[..., None] * np.array([44.0, 64.0, 88.0])
                sheen = np.exp(-(((Y + 26.0) * 0.55 + (Z - 43.0) * 0.85 - 1.5) / 2.4) ** 2) * 0.35
                sheen += np.exp(-(((Y + 26.0) * 0.55 + (Z - 43.0) * 0.85 + 5.2) / 1.1) ** 2) * 0.22
                glass_col = np.clip(glass_base + sheen[..., None] * 110.0, 0, 255)
                m_glass = smask(d_win, 0.0)
                m_frame = smask(d_win, -0.75) * (1.0 - m_glass)
                rgb = rgb * (1.0 - m_glass[..., None]) + glass_col * m_glass[..., None]
                rgb = rgb * (1.0 - m_frame[..., None]) + self.col_black * m_frame[..., None]

                m_dh = (np.abs(X) > 12.0) & (((Y - (-15.5)) / 1.1) ** 2 + ((Z - 35.0) / 0.40) ** 2 <= 1.0)
                rgb[m_dh] = np.array([185.0, 190.0, 198.0])

            if part_id in ("F1", "F2"):
                for side_s in (1.0, -1.0):
                    side_m = (X > 8.0) if side_s > 0 else (X < -8.0)
                    g_m = side_m & _rasterize_tris_to_mask(self.glyphs_71_nose, side_s * (Y - (-59.5)), Z - 24.0)
                    rgb[g_m] = self.col_black

            if part_id in ("F5", "F6", "F7"):
                for side_s in (1.0, -1.0):
                    side_m = (X > 2.5) if side_s > 0 else (X < -2.5)
                    g_m = side_m & _rasterize_tris_to_mask(self.glyphs_ja71ma_fus, side_s * (Y - 44.0), Z - 28.5)
                    rgb[g_m] = self.col_black

            if part_id == "T1":
                for side_s in (1.0, -1.0):
                    side_m = (X > 0.0) if side_s > 0 else (X < 0.0)
                    g_71 = side_m & _rasterize_tris_to_mask(self.glyphs_71_tail, side_s * (Y - 91.5), Z - 61.5)
                    rgb[g_71] = self.col_white

                    u_emb = side_s * (Y - 87.0) / 10.5 + 0.5
                    v_emb = 0.5 - (Z - 52.5) / 4.05
                    in_e = side_m & (u_emb >= 0.0) & (u_emb < 1.0) & (v_emb >= 0.0) & (v_emb < 1.0)
                    if np.any(in_e):
                        eh, ew, _ = self.emblem_rgba.shape
                        px_e = np.clip((u_emb[in_e] * (ew - 1)).astype(np.int32), 0, ew - 1)
                        py_e = np.clip((v_emb[in_e] * (eh - 1)).astype(np.int32), 0, eh - 1)
                        samp = self.emblem_rgba[py_e, px_e]
                        alp = samp[:, 3:4]
                        rgb[in_e] = rgb[in_e] * (1.0 - alp) + (samp[:, :3] * 255.0) * alp
                rh = (np.abs(Y - (86.0 + (Z - 33.2) * 0.24)) < 0.16) & (Z > 28.0) & (Z < 64.2)
                rgb[rh] *= 0.80

        elif part_id.startswith("W1") or part_id.startswith("W2"):
            is_port = part_id.endswith("-L")
            ax = np.abs(X)
            z_mid = WING_Z_ROOT + np.maximum(0.0, ax - WING_X_ROOT_REF) * WING_DIHEDRAL_TAN
            # Wing-walk dark grip pad strictly on upper surface!
            ww = (ax > 16.5) & (ax < 29.5) & (Y > -16.0) & (Y < -2.0) & (Z > z_mid + 0.3)
            rgb[ww] = np.array([42.0, 44.0, 48.0])
            # Flap & Aileron crisp panel line at ~75% chord
            t_s = np.clip((ax - WING_X_ROOT_REF) / (WING_X_TIP - WING_X_ROOT_REF), 0.0, 1.0)
            y_le_loc = lerp(-32.0, -23.5, t_s) - np.where(ax > WING_X_CUFF, 2.2, 0.0)
            y_te_loc = lerp(5.5, -3.5, t_s)
            y_hinge = y_le_loc + 0.75 * (y_te_loc - y_le_loc)
            p_fl = (np.abs(Y - y_hinge) < 0.18) & (ax > 18.0) & (ax < 133.0)
            rgb[p_fl] *= 0.76
            # Fuel cap dot at |X|=63.8
            fc = ((ax - 63.8) ** 2 + (Y - (-20.0)) ** 2 <= 0.9 ** 2) & (Z > z_mid + 0.3)
            rgb[fc] = np.array([185.0, 190.0, 198.0])
            # Under-wing main gear mount oval guide at |X|=27.0, Y=-19.5
            gm = (((ax - 27.0) / 1.8) ** 2 + ((Y - (-19.5)) / 2.2) ** 2 <= 1.0) & (Z < z_mid - 0.3)
            gm_ring = ((((ax - 27.0) / 1.8) ** 2 + ((Y - (-19.5)) / 2.2) ** 2) > 0.60) & gm
            rgb[gm_ring] = np.array([150.0, 155.0, 165.0])

            # Upper Starboard (-X) wing JA71MA across W1-R / W2-R (centered at X=-78, Y=-14, completely clear of wing-walk & cuff!)
            if not is_port:
                u_loc = (-X) - 78.0
                v_loc = (-Y) - 14.5
                up_m = (Z > z_mid + 0.3) & _rasterize_tris_to_mask(self.glyphs_ja71ma_wing, u_loc, v_loc)
                rgb[up_m] = self.col_black
            else:
                # Lower Port (+X) wing JA71MA centered at X=+78 (completely outboard of G4-L at X=36.5!)
                u_loc = X - 78.0
                v_loc = (-Y) - 14.5
                lo_m = (Z < z_mid - 0.3) & _rasterize_tris_to_mask(self.glyphs_ja71ma_wing, u_loc, v_loc)
                rgb[lo_m] = self.col_black

        elif part_id in ("W3-L", "W3-R"):
            ax = np.abs(X)
            nav_m = (ax > 144.0) & (Y > -11.5) & (Y < -5.0)
            rgb[nav_m] = self.col_nav_red if part_id == "W3-L" else self.col_nav_green

        elif part_id == "T2":
            el_line = (np.abs(Y - 79.2) < 0.16) & (np.abs(X) > 4.0) & (np.abs(X) < 46.0)
            rgb[el_line] *= 0.76
            tt_line = ((np.abs(Y - 82.6) < 0.15) | (np.abs(X - (-9.0)) < 0.15) | (np.abs(X - (-27.0)) < 0.15)) & (X < -8.8) & (X > -27.2) & (Y > 82.4)
            rgb[tt_line] *= 0.74

        elif part_id.startswith("G1") or part_id.startswith("G4"):
            if part_id == "G1":
                yf, ya, zb, zd = -78.5, -61.0, 2.6, 10.6
            else:
                yf, ya, zb, zd = -24.0, -2.5, 2.9, 12.2
            u = np.clip((Y - yf) / (ya - yf), 0.0, 1.0)
            v = (Z - zb) / (zd - zb)
            v_curve = np.interp(u, [0.0, 0.18, 0.36, 0.58, 0.80, 1.0], [0.16, 0.25, 0.31, 0.29, 0.25, 0.20])
            dv = v - v_curve
            rgb[dv < 0.0] = self.col_red
            rgb[(dv >= 0.025) & (dv <= 0.068)] = self.col_black

        return np.clip(rgb, 0, 255).astype(np.uint8)

    def render_part_texture(self, part):
        ox, oy = part["canvas_origin_mm"]
        cw, ch = part["canvas_size_mm"]
        w_px = max(32, int(math.ceil(cw * PX_PER_MM)))
        h_px = max(32, int(math.ceil(ch * PX_PER_MM)))
        xs_mm = ox + (np.arange(w_px, dtype=np.float32) + 0.5) / PX_PER_MM
        ys_mm = (oy + ch) - (np.arange(h_px, dtype=np.float32) + 0.5) / PX_PER_MM
        ug, vg = np.meshgrid(xs_mm, ys_mm)

        pid = part["id"]
        art_mode = part["art_mode"]

        if art_mode in ("flat_spinner", "flat_white", "flat_bulkhead", "flat_spar", "flat_tire_tread"):
            col = np.array(part["flat_color"], dtype=np.uint8)
            rgba = np.empty((h_px, w_px, 4), dtype=np.uint8)
            rgba[:, :, :3] = col
            rgba[:, :, 3] = 255
            if art_mode == "flat_tire_tread":
                ribs = (np.sin(vg * 4.2) > 0.4)
                rgba[ribs, :3] = np.clip(col.astype(np.int32) - 10, 0, 255).astype(np.uint8)
            out_path = os.path.join(PARTS_TEX_DIR, f"{pid}.png")
            save_rgba_png(out_path, rgba)
            return out_path, w_px, h_px

        if art_mode == "flat_prop":
            rgba = np.empty((h_px, w_px, 4), dtype=np.uint8)
            rgba[:, :, :3] = np.array([24, 26, 30], dtype=np.uint8)
            rgba[:, :, 3] = 255
            p_tip, p_tip2 = part["pts2d"][5], part["pts2d"][11]
            dx, dy = p_tip2[0] - p_tip[0], p_tip2[1] - p_tip[1]
            L = math.hypot(dx, dy) + 1e-9
            nx, ny = -dy / L, dx / L
            d_fold = np.abs((ug - p_tip[0]) * nx + (vg - p_tip[1]) * ny)
            rgba[((d_fold >= 1.0) & (d_fold <= 1.9)) | ((d_fold >= 2.7) & (d_fold <= 3.6)), :3] = np.array([248, 249, 252], dtype=np.uint8)
            out_path = os.path.join(PARTS_TEX_DIR, f"{pid}.png")
            save_rgba_png(out_path, rgba)
            return out_path, w_px, h_px

        if art_mode == "flat_wheel_disc":
            rgba = np.empty((h_px, w_px, 4), dtype=np.uint8)
            rgba[:, :, :3] = np.array([34, 36, 40], dtype=np.uint8)
            rgba[:, :, 3] = 255
            c2 = part["pts2d"][0]
            r = np.hypot(ug - c2[0], vg - c2[1])
            hr = part["extra_meta"]["hub_r"]
            hub_col = np.array([182, 18, 14], dtype=np.uint8) if part["extra_meta"]["is_nose"] else np.array([196, 200, 208], dtype=np.uint8)
            rgba[r <= hr, :3] = hub_col
            rgba[(r > hr - 0.3) & (r <= hr + 0.25), :3] = np.array([22, 24, 28], dtype=np.uint8)
            out_path = os.path.join(PARTS_TEX_DIR, f"{pid}.png")
            save_rgba_png(out_path, rgba)
            return out_path, w_px, h_px

        v2, v3, tris = part["pts2d"], part["verts3d"], part["tris"]
        inside_any = np.zeros((h_px, w_px), dtype=bool)
        X3 = np.zeros((h_px, w_px), dtype=np.float32)
        Y3 = np.zeros((h_px, w_px), dtype=np.float32)
        Z3 = np.zeros((h_px, w_px), dtype=np.float32)

        for a, b, c in tris:
            x0, y0 = v2[a]
            x1, y1 = v2[b]
            x2, y2 = v2[c]
            denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denom) < 1e-8:
                continue
            xmin = max(0, int(math.floor((min(x0, x1, x2) - ox) * PX_PER_MM)) - 1)
            xmax = min(w_px, int(math.ceil((max(x0, x1, x2) - ox) * PX_PER_MM)) + 2)
            ymin = max(0, int(math.floor(((oy + ch) - max(y0, y1, y2)) * PX_PER_MM)) - 1)
            ymax = min(h_px, int(math.ceil(((oy + ch) - min(y0, y1, y2)) * PX_PER_MM)) + 2)
            if xmax <= xmin or ymax <= ymin:
                continue
            uu, vv = ug[ymin:ymax, xmin:xmax], vg[ymin:ymax, xmin:xmax]
            l0 = ((y1 - y2) * (uu - x2) + (x2 - x1) * (vv - y2)) / denom
            l1 = ((y2 - y0) * (uu - x2) + (x0 - x2) * (vv - y2)) / denom
            l2 = 1.0 - l0 - l1
            hit = (l0 >= -1e-4) & (l1 >= -1e-4) & (l2 >= -1e-4)
            if not np.any(hit):
                continue
            pA, pB, pC = v3[a], v3[b], v3[c]
            X3[ymin:ymax, xmin:xmax][hit] = l0[hit] * pA[0] + l1[hit] * pB[0] + l2[hit] * pC[0]
            Y3[ymin:ymax, xmin:xmax][hit] = l0[hit] * pA[1] + l1[hit] * pB[1] + l2[hit] * pC[1]
            Z3[ymin:ymax, xmin:xmax][hit] = l0[hit] * pA[2] + l1[hit] * pB[2] + l2[hit] * pC[2]
            inside_any[ymin:ymax, xmin:xmax][hit] = True

        bleed_steps = int(math.ceil((BLEED_MM + 0.5) * PX_PER_MM))
        filled = inside_any.copy()
        for _ in range(bleed_steps):
            if np.all(filled):
                break
            cur_f = filled.copy()
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                sy0, sy1 = max(0, -dy), h_px - max(0, dy)
                sx0, sx1 = max(0, -dx), w_px - max(0, dx)
                dy0, dy1 = max(0, dy), h_px - max(0, -dy)
                dx0, dx1 = max(0, dx), w_px - max(0, -dx)
                avail = (~filled[dy0:dy1, dx0:dx1]) & cur_f[sy0:sy1, sx0:sx1]
                if np.any(avail):
                    X3[dy0:dy1, dx0:dx1][avail] = X3[sy0:sy1, sx0:sx1][avail]
                    Y3[dy0:dy1, dx0:dx1][avail] = Y3[sy0:sy1, sx0:sx1][avail]
                    Z3[dy0:dy1, dx0:dx1][avail] = Z3[sy0:sy1, sx0:sx1][avail]
                    filled[dy0:dy1, dx0:dx1][avail] = True

        if art_mode == "flat_p0":
            rgb = np.full((h_px, w_px, 3), 246, dtype=np.uint8)
            r = np.hypot(X3, Z3 - 32.5)
            rgb[(r > 4.2) & (r < 4.9)] = np.array([40, 42, 48], dtype=np.uint8)
            rgb[r < 0.8] = np.array([30, 32, 36], dtype=np.uint8)
            for a_deg in (10.0, 130.0, 250.0):
                ang = math.radians(a_deg)
                sa, ca = math.sin(ang), math.cos(ang)
                proj = X3 * sa + (Z3 - 32.5) * ca
                perp = np.abs(X3 * ca - (Z3 - 32.5) * sa)
                rgb[(proj > 1.4) & (proj < 4.6) & (perp < 0.25)] = np.array([182, 18, 14], dtype=np.uint8)
        elif art_mode == "flat_keel":
            rgb = np.full((h_px, w_px, 3), 232, dtype=np.uint8)
            # 1-yen coin (Ø20 mm) ballast placement circle in front of B1 (Y = -60.5, Z = 29.5)
            r_coin = np.hypot(Y3 - (-60.5), Z3 - 29.5)
            rgb[(r_coin > 9.6) & (r_coin < 10.3)] = np.array([182, 18, 14], dtype=np.uint8)
            rgb[:, :, 2] = 212  # Warm kraft tint so skeleton pops clearly in manual renders
            rgb[(r_coin > 9.6) & (r_coin < 10.3)] = np.array([182, 18, 14], dtype=np.uint8)
        else:
            rgb = self.eval_livery_3d(pid, X3, Y3, Z3)

        rgba = np.empty((h_px, w_px, 4), dtype=np.uint8)
        rgba[:, :, :3] = rgb
        rgba[:, :, 3] = 255
        out_path = os.path.join(PARTS_TEX_DIR, f"{pid}.png")
        save_rgba_png(out_path, rgba)
        return out_path, w_px, h_px


# ---------------------------------------------------------------------------
# 10. BLENDER SCENE & CYCLES PROOF / SKELETON / STEP RENDERING
# ---------------------------------------------------------------------------

def clear_entire_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_paper_material(name, tex_path, is_skel=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.72
    spec = bsdf.inputs.get("Specular IOR Level") or bsdf.inputs.get("Specular")
    if spec:
        spec.default_value = 0.22
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if is_skel and not name.startswith("Mat_K0"):
        bsdf.inputs["Base Color"].default_value = (0.78, 0.72, 0.58, 1.0)
    else:
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(tex_path)
        tex.image.colorspace_settings.name = "sRGB"
        tex.extension = 'EXTEND'
        tc = nodes.new("ShaderNodeTexCoord")
        links.new(tc.outputs["UV"], tex.inputs["Vector"])
        links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def create_blender_part_object(part, col):
    bm = bmesh.new()
    bm_verts = [bm.verts.new(Vector(v) * 0.001) for v in part["verts3d"]]
    uv_layer = bm.loops.layers.uv.new("Papercraft_UV")
    ox, oy = part["canvas_origin_mm"]
    cw, ch = part["canvas_size_mm"]
    pts2d = part["pts2d"]
    for a, b, c in part["tris"]:
        try:
            f = bm.faces.new((bm_verts[a], bm_verts[b], bm_verts[c]))
        except ValueError:
            continue
        for loop, vi in zip(f.loops, (a, b, c)):
            u_mm, v_mm = pts2d[vi]
            loop[uv_layer].uv = ((u_mm - ox) / cw, (v_mm - oy) / ch)
    for f in bm.faces:
        f.smooth = False
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"{part['id']}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(f"Paper_{part['id']}", mesh)
    col.objects.link(obj)
    obj.data.materials.append(make_paper_material(f"Mat_{part['id']}", part["tex_path"], is_skel=part["is_skeleton"]))
    return obj


def setup_studio_environment():
    scene = bpy.context.scene
    col = bpy.data.collections.new("Studio_Env")
    scene.collection.children.link(col)

    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=4, y_segments=4, size=2.5)
    m_g = bpy.data.meshes.new("Studio_Floor_Mesh")
    bm.to_mesh(m_g)
    bm.free()
    o_g = bpy.data.objects.new("Studio_Floor", m_g)
    col.objects.link(o_g)
    mat_g = bpy.data.materials.new("Mat_Studio_Floor")
    mat_g.use_nodes = True
    bsdf_g = next(n for n in mat_g.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf_g.inputs["Base Color"].default_value = (0.74, 0.77, 0.82, 1.0)
    bsdf_g.inputs["Roughness"].default_value = 0.85
    o_g.data.materials.append(mat_g)

    world = bpy.data.worlds.new("Studio_World")
    scene.world = world
    wn, wl = world.node_tree.nodes, world.node_tree.links
    wn.clear()
    w_out = wn.new("ShaderNodeOutputWorld")
    bg = wn.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.82, 0.86, 0.92, 1.0)
    bg.inputs["Strength"].default_value = 0.65
    wl.new(bg.outputs["Background"], w_out.inputs["Surface"])

    def add_area(name, loc, target, energy, size, color=(1.0, 1.0, 1.0)):
        ld = bpy.data.lights.new(name, type='AREA')
        ld.energy = energy
        ld.size = size
        ld.color = color
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        lo.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        col.objects.link(lo)

    add_area("Key_Light", (-0.50, -0.55, 0.60), (0.0, 0.0, 0.03), 20.0, 0.75, (1.0, 0.98, 0.95))
    add_area("Fill_Light", (0.60, -0.35, 0.38), (0.0, 0.0, 0.03), 12.0, 0.85, (0.88, 0.93, 1.0))
    add_area("Rim_Light", (0.15, 0.65, 0.50), (0.0, 0.0, 0.03), 10.0, 0.55, (1.0, 1.0, 1.0))

    try:
        scene.render.engine = 'CYCLES'
    except TypeError:
        pass
    if scene.render.engine == 'CYCLES':
        scene.cycles.device = 'CPU'
        scene.cycles.samples = 32
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.use_denoising = True
        try:
            scene.cycles.denoiser = 'OPENIMAGEDENOISE'
        except Exception:
            pass
    try:
        scene.view_settings.view_transform = 'AgX'
    except TypeError:
        pass
    for lk in ("AgX - Medium High Contrast", "AgX - Base Contrast", "None"):
        try:
            scene.view_settings.look = lk
            break
        except TypeError:
            continue
    scene.view_settings.exposure = 0.0
    scene.render.image_settings.file_format = 'PNG'


def render_camera_view(name, loc, target, lens_mm, out_path, res_x=1100, res_y=720, ortho_scale=None, explicit_euler=None):
    scene = bpy.context.scene
    cam_d = bpy.data.cameras.new(name)
    if ortho_scale is not None:
        cam_d.type = 'ORTHO'
        cam_d.ortho_scale = ortho_scale
    else:
        cam_d.lens = lens_mm
    cam_d.clip_start = 0.005
    cam_d.clip_end = 50.0
    cam_o = bpy.data.objects.new(name, cam_d)
    cam_o.location = loc
    if explicit_euler is not None:
        cam_o.rotation_euler = explicit_euler
    else:
        cam_o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam_o, do_unlink=True)
    bpy.data.cameras.remove(cam_d)


def main():
    clear_entire_scene()
    print("=== Building 1:40 Scale Faceted & High-Strength Cirrus SR22 (JA71MA) ===", flush=True)

    all_parts = []
    all_parts.extend(build_skeleton_parts())
    all_parts.extend(build_fuselage_and_empennage_parts())
    all_parts.extend(build_wing_parts())
    all_parts.extend(build_propulsion_parts())
    all_parts.extend(build_gear_parts())
    all_parts.extend(build_optional_details())

    max_err = 0.0
    total_ov = 0
    area_tot, my_tot = 0.0, 0.0
    for p in all_parts:
        max_err = max(max_err, p["max_edge_err_mm"])
        ov = check_part_self_intersections(p)
        total_ov += ov
        v3 = p["verts3d_vec"]
        for a, b, c in p["tris"]:
            pa, pb, pc = v3[a], v3[b], v3[c]
            ar = 0.5 * ((pb - pa).cross(pc - pa)).length
            area_tot += ar
            my_tot += ar * ((pa.y + pb.y + pc.y) / 3.0)
        st = "OK" if (p["max_edge_err_mm"] < 0.01 and ov == 0) else f"WARN(err={p['max_edge_err_mm']:.4f}, ov={ov})"
        print(f"  [{p['id']:6s}] sh={p['sheet']} st={p['step']} skel={int(p['is_skeleton'])} | err={p['max_edge_err_mm']:.6f} mm | ov={ov} | {st}", flush=True)

    y_cg = my_tot / max(1e-6, area_tot)
    print(f"\nSUMMARY: {len(all_parts)} parts | max_edge_err = {max_err:.6f} mm | total_overlaps = {total_ov}", flush=True)
    print(f"CG CHECK: Surface-weighted Y_cg = {y_cg:.2f} mm (Main wheel axle Y = -15.50 mm -> {'NOSE-HEAVY OK' if y_cg < -15.5 else 'ADD 1-YEN COIN AT K0 NOSE!'})", flush=True)
    for gpid in ("G2", "G5-L", "G5-R"):
        gp = next(p for p in all_parts if p["id"] == gpid)
        print(f"  GROUND CHECK [{gpid}]: min_Z = {min(v[2] for v in gp['verts3d']):.4f} mm", flush=True)

    print("\n=== Generating 300 DPI Unfolded Textures ===", flush=True)
    oracle = LiveryOracleScale()
    for p in all_parts:
        tex_path, w_px, h_px = oracle.render_part_texture(p)
        p["tex_path"] = tex_path
        p["tex_px"] = [w_px, h_px]

    manifest = [{k: v for k, v in p.items() if k != "verts3d_vec"} for p in all_parts]
    manifest_path = os.path.join(SHEETS_DIR, "parts_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("Saved manifest:", manifest_path, flush=True)

    col_craft = bpy.data.collections.new("SR22_Scale_Papercraft")
    bpy.context.scene.collection.children.link(col_craft)
    part_objs = {p["id"]: create_blender_part_object(p, col_craft) for p in all_parts}

    setup_studio_environment()
    blend_path = os.path.join(PAPER_DIR, "sr22_scale_facet_papercraft.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print("Saved .blend:", blend_path, flush=True)

    floor_obj = bpy.data.objects["Studio_Floor"]

    # Render Proof Views (external skins + prop + gear visible; hide skeleton slightly or keep hidden inside skin!)
    # Hiding skeleton on external renders verifies zero skeleton poke-through? Wait: keep skeleton ON during external renders
    # SO THAT if any skeleton vertex protrudes even 0.1 mm, we SEE it immediately and fix it!
    print("\n=== Rendering 3D Proof Views ===", flush=True)
    proof_views = [
        ("preview_hero_3quarter.png", (-0.31, -0.36, 0.14), (0.0, 0.0, 0.032), 45.0, 1200, 800, None, None),
        ("preview_side_left.png", (0.50, 0.005, 0.035), (0.0, 0.005, 0.035), 70.0, 1200, 750, 0.24, None),
        ("preview_side_right.png", (-0.50, 0.005, 0.035), (0.0, 0.005, 0.035), 70.0, 1200, 750, 0.24, None),
        ("preview_top.png", (0.0, 0.005, 0.55), (0.0, 0.005, 0.025), 70.0, 1200, 900, 0.32, (0.0, 0.0, math.pi)),
        ("preview_bottom.png", (0.0, 0.005, -0.55), (0.0, 0.005, 0.025), 70.0, 1200, 900, 0.32, (math.pi, 0.0, 0.0)),
        ("preview_front.png", (0.0, -0.48, 0.048), (0.0, 0.0, 0.034), 60.0, 1100, 750, None, None),
        ("preview_rear_3quarter.png", (0.28, 0.32, 0.13), (0.0, 0.015, 0.034), 45.0, 1200, 800, None, None),
    ]
    for fname, loc, tgt, lens, rx, ry, ortho, eul in proof_views:
        floor_obj.hide_render = ("bottom" in fname)
        render_camera_view("Cam_" + fname, loc, tgt, lens, os.path.join(RENDERS_DIR, fname), rx, ry, ortho_scale=ortho, explicit_euler=eul)

    # Render Bare Internal High-Strength Skeleton (manual_skeleton.png)
    print("\n=== Rendering Internal Skeleton & Manual Steps ===", flush=True)
    floor_obj.hide_render = True
    for p in all_parts:
        part_objs[p["id"]].hide_render = not p["is_skeleton"]
    render_camera_view("Cam_Skeleton", (-0.28, -0.32, 0.14), (0.0, 0.0, 0.030), 46.0, os.path.join(RENDERS_DIR, "manual_skeleton.png"), 1100, 720)

    # Manual Step Diagrams
    step_groups = [
        ("manual_step1_skeleton_fuselage.png", lambda p: p["id"] in ("K0-A", "K0-B", "B1", "B2", "B3", "B4", "B5", "T2-S"), (-0.24, -0.25, 0.11), (0.0, 0.0, 0.032)),
        ("manual_step2_wing_spar_ribs.png",    lambda p: p["is_skeleton"], (-0.28, -0.32, 0.14), (0.0, 0.0, 0.030)),
        ("manual_step3_fuselage_skins.png",    lambda p: p["is_skeleton"] or p["id"].startswith("F"), (-0.26, -0.28, 0.12), (0.0, 0.0, 0.034)),
        ("manual_step4_empennage.png",         lambda p: p["is_skeleton"] or p["id"].startswith("F") or p["id"] in ("T1", "T2"), (0.24, 0.25, 0.11), (0.0, 0.040, 0.042)),
        ("manual_step5_wings.png",             lambda p: p["is_skeleton"] or p["id"].startswith("F") or p["id"].startswith("T") or p["id"].startswith("W"), (-0.30, -0.32, 0.15), (0.0, 0.0, 0.034)),
        ("manual_step6_propeller.png",         lambda p: p["is_skeleton"] or p["step"] <= 6, (-0.19, -0.24, 0.08), (0.0, -0.065, 0.033)),
        ("manual_step7_gear_detail.png",       lambda p: p["step"] == 7, (-0.13, -0.15, 0.055), (0.0, -0.032, 0.008)),
        ("manual_step8_complete.png",          lambda p: True, (-0.31, -0.36, 0.14), (0.0, 0.0, 0.032)),
    ]
    for fname, pred, loc, tgt in step_groups:
        floor_obj.hide_render = ("step8" not in fname)
        for p in all_parts:
            part_objs[p["id"]].hide_render = not pred(p)
        render_camera_view("Cam_" + fname, loc, tgt, 46.0, os.path.join(RENDERS_DIR, fname), 1000, 660)

    # Exploded View
    floor_obj.hide_render = True
    for p in all_parts:
        o = part_objs[p["id"]]
        o.hide_render = p["is_optional"]
        ox, oy, oz = p["manual_offset"]
        o.location = (ox * 0.001, oy * 0.001, oz * 0.001)
    render_camera_view("Cam_Exploded", (-0.38, -0.42, 0.20), (0.0, 0.0, 0.030), 44.0, os.path.join(RENDERS_DIR, "manual_exploded.png"), 1200, 800)
    for p in all_parts:
        part_objs[p["id"]].location = (0.0, 0.0, 0.0)
        part_objs[p["id"]].hide_render = False
    floor_obj.hide_render = False

    print("ALL PATTERN 2 3D PROOFS & SKELETON RENDERS COMPLETE!", flush=True)


if __name__ == "__main__":
    main()
