"""
Build Deformed (SD / Eggplane) Cirrus SR22 (JA71MA - CATC) Intermediate Papercraft.

Outputs inside c:/Users/katsunori/Documents/GitHub/model-sr22/sr22_papercraft/:
  - sheets/parts/*.png           : 300 DPI unwrapped part artwork with +1.8 mm outward bleed
  - sheets/parts_manifest.json   : Exact 2D unfolded geometry, folds, slits, tabs, bounding boxes
  - sr22_deformed_papercraft.blend
  - renders/preview_*.png        : Multi-angle 3D proof renders (Cycles)
  - renders/manual_*.png         : Step-by-step assembly manual 3D renders (Cycles)

Coordinate system (in mm; scaled by 0.001 to meters inside Blender):
  -Y = Nose (forward), +Y = Tail (aft)
  +Z = Up (Z = 0.0 mm ground plane), +X = Port (Left), -X = Starboard (Right)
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
PX_PER_MM = DPI / 25.4  # 11.8110236 px/mm
BLEED_MM = 1.8
PAPER_CLEARANCE_MM = 0.35

for d in (RENDERS_DIR, SHEETS_DIR, PARTS_TEX_DIR):
    os.makedirs(d, exist_ok=True)


# ---------------------------------------------------------------------------
# 1. PNG IO & PURE-PYTHON/NUMPY HELPERS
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
    # Flip vertically: Blender stores bottom-to-top; top-down numpy is row 0 = top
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
# 2. DEFORMED SR22 MASTER PARAMETRIC GEOMETRY (mm)
# ---------------------------------------------------------------------------

# 8 longitudinal stations (Y in mm) defining F1..F7 + end caps F0, F8
FUSELAGE_Y_STATIONS = [-70.0, -54.0, -36.0, -17.0, 4.0, 24.0, 49.0, 72.0]

# (y, rx, z_top, z_bot, p_top, p_bot, tumblehome, cheek_bulge)
FUSELAGE_CURVE_KNOTS = [
    (-70.0, 13.8, 52.2, 30.8, 2.05, 2.15, 0.00, 1.5),
    (-62.0, 17.0, 53.9, 26.8, 2.12, 2.25, 0.00, 1.9),
    (-54.0, 19.5, 55.0, 23.5, 2.15, 2.35, 0.00, 1.7),
    (-36.0, 22.3, 56.5, 19.0, 2.10, 2.55, 0.03, 0.5),
    (-26.0, 23.1, 63.8, 18.2, 2.00, 2.62, 0.09, 0.0),
    (-17.0, 23.8, 70.5, 18.0, 1.92, 2.62, 0.14, 0.0),
    (-6.0,  24.0, 72.2, 18.0, 1.90, 2.62, 0.16, 0.0),
    (4.0,   23.6, 71.5, 18.3, 1.92, 2.58, 0.15, 0.0),
    (24.0,  20.2, 63.8, 21.4, 1.96, 2.38, 0.10, 0.0),
    (37.0,  16.5, 56.8, 24.4, 2.00, 2.22, 0.05, 0.0),
    (49.0,  12.6, 51.5, 27.6, 2.02, 2.12, 0.02, 0.0),
    (72.0,   6.2, 46.5, 33.5, 2.00, 2.00, 0.00, 0.0),
]

_FK_Y = [k[0] for k in FUSELAGE_CURVE_KNOTS]
_FK_COLS = [[k[i] for k in FUSELAGE_CURVE_KNOTS] for i in range(1, 8)]
_FK_SLOPES = [_pchip_slopes(_FK_Y, c) for c in _FK_COLS]

# 12 symmetric circumferential angles in degrees (seam cleanly along bottom 180 -> -180)
RING_PHIS_DEG = [180.0, 146.0, 112.0, 82.0, 52.0, 24.0, 0.0, -24.0, -52.0, -82.0, -112.0, -146.0, -180.0]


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
    """Positive X half-width of fuselage skin at (y, z)."""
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
    """Place 2D vertex C forming triangle (A, B, C) congruent to (p3A, p3B, p3C)."""
    vAB = Vector((pB[0] - pA[0], pB[1] - pA[1]))
    lenAB = vAB.length
    if lenAB < 1e-9:
        raise ValueError("Zero-length unfolding edge")
    ux = vAB.x / lenAB
    uy = vAB.y / lenAB
    # Outward normal rotated +90 deg (CCW) or -90 deg
    nx = -uy * side_sign
    ny = ux * side_sign

    dAC = (p3C - p3A).length
    dBC = (p3C - p3B).length
    # Projection x along AB and perpendicular h
    x = (dAC * dAC - dBC * dBC + lenAB * lenAB) / (2.0 * lenAB)
    h2 = max(0.0, dAC * dAC - x * x)
    h = math.sqrt(h2)
    return (pA[0] + ux * x + nx * h, pA[1] + uy * x + ny * h)


def unfold_triangle_tree(verts3d, tris, adj_edges=None, root_tri=0, root_align="x"):
    """
    Rigidly unfold a connected manifold triangle strip/tree into 2D.
    Returns:
      pts2d_per_tri_vert: list of 2D coords per 3D vertex? No: since a strip/tree has no cycles
      or is unfolded as a spanning tree across internal shared edges, we track per-corner or
      tree-vertex mapping. In our builders, every unfolded mesh is topologically a disk (tree of faces)!
      Wait: if vertex indices in 3D are ALREADY split along seams, then the 2D mesh has the EXACT same
      vertex count as the 3D seam-split mesh!
    """
    n_v = len(verts3d)
    pts2d = [None] * n_v

    # Build edge -> list of tri indices
    edge_tris = {}
    for ti, (a, b, c) in enumerate(tris):
        for u, v in ((a, b), (b, c), (c, a)):
            key = (min(u, v), max(u, v))
            edge_tris.setdefault(key, []).append(ti)

    # Orient root triangle in 2D
    a, b, c = tris[root_tri]
    p3A, p3B, p3C = verts3d[a], verts3d[b], verts3d[c]
    pts2d[a] = (0.0, 0.0)
    dAB = (p3B - p3A).length
    pts2d[b] = (dAB, 0.0) if root_align == "x" else (0.0, dAB)
    # Check 3D winding for consistent +CCW side
    pts2d[c] = _place_third_vertex_2d(pts2d[a], pts2d[b], p3A, p3B, p3C, side_sign=1.0)

    visited = {root_tri}
    queue = [root_tri]
    while queue:
        cur = queue.pop(0)
        ta, tb, tc = tris[cur]
        tri_edges = ((ta, tb, tc), (tb, tc, ta), (tc, ta, tb))
        for u, v, opp in tri_edges:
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
                    # Place `other` on opposite side of edge (u, v) from `opp`
                    pU, pV, pOpp = pts2d[u], pts2d[v], pts2d[opp]
                    cross_opp = (pV[0] - pU[0]) * (pOpp[1] - pU[1]) - (pV[1] - pU[1]) * (pOpp[0] - pU[0])
                    side_sign = -1.0 if cross_opp > 0 else 1.0
                    pts2d[other] = _place_third_vertex_2d(pU, pV, verts3d[u], verts3d[v], verts3d[other], side_sign=side_sign)
                queue.append(nb)

    if len(visited) != len(tris):
        raise RuntimeError(f"Unfolded only {len(visited)}/{len(tris)} triangles!")

    # Measure exact isometric edge error
    max_err = 0.0
    for ti, (a, b, c) in enumerate(tris):
        for u, v in ((a, b), (b, c), (c, a)):
            d3 = (verts3d[u] - verts3d[v]).length
            d2 = _dist2d(pts2d[u], pts2d[v])
            max_err = max(max_err, abs(d3 - d2))

    # Ensure positive signed area (2D CCW consistency)
    area2 = 0.0
    for a, b, c in tris:
        ax, ay = pts2d[a]
        bx, by = pts2d[b]
        cx, cy = pts2d[c]
        area2 += (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    if area2 < 0:
        pts2d = [(x, -y) for x, y in pts2d]

    return pts2d, max_err


def make_beveled_glue_tab(p1, p2, outward_n, depth=4.5, bevel_deg=28.0, prev_edge=None, next_edge=None):
    """
    Create a 4-point trapezoidal glue tab (base p1->p2, tip q2->q1) extending along outward_n,
    with angle-bisector clipping when adjacent edges form a concave corner so adjacent tabs
    NEVER overlap.
    """
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    L = math.hypot(dx, dy)
    if L < 1e-4:
        return None
    tx, ty = dx / L, dy / L
    # Ensure outward_n actually points perpendicular outward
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

    # Clip q1 against bisector with prev_edge if corner is concave
    def clip_point(q, anchor, other_pt, cur_dir, cur_n):
        ox, oy = other_pt[0] - anchor[0], other_pt[1] - anchor[1]
        ol = math.hypot(ox, oy)
        if ol < 1e-6:
            return q
        ox, oy = ox / ol, oy / ol
        # Outward bisector direction
        vx, vy = ox + cur_dir[0], oy + cur_dir[1]
        # Check if concave relative to cur_n
        if (ox * cur_n[0] + oy * cur_n[1]) > 0.02:
            # Concave corner: project onto bisector plane
            bx = cur_n[0] - ox * (ox * cur_n[0] + oy * cur_n[1])
            # Simpler exact bisector normal pointing toward interior of edge:
            # Angle bisector ray from anchor between `ox,oy` and `cur_dir`:
            rx, ry = ox + cur_dir[0], oy + cur_dir[1]
            rl = math.hypot(rx, ry)
            if rl > 1e-6:
                rx, ry = rx / rl, ry / rl
                # Ray normal pointing away from other edge toward our tab side
                bnx, bny = -ry, rx
                if bnx * cur_dir[0] + bny * cur_dir[1] < 0:
                    bnx, bny = -bnx, -bny
                qx, qy = q[0] - anchor[0], q[1] - anchor[1]
                signed_d = qx * bnx + qy * bny
                if signed_d < 0.15:
                    # Slide q along outer edge toward anchor + cur_dir * margin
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

    # Sanity check positive area / non-crossed tip
    if ((q2[0] - q1[0]) * tx + (q2[1] - q1[1]) * ty) <= 0.4:
        mid = [0.5 * (p1[0] + p2[0]) + nx * min(d_eff, L * 0.5), 0.5 * (p1[1] + p2[1]) + ny * min(d_eff, L * 0.5)]
        return [list(p1), mid, list(p2)]
    return [list(p1), q1, q2, list(p2)]


def _seg_intersect_strict(a, b, c, d, eps=1e-4):
    """Return True if closed segments ab and cd intersect properly (not sharing endpoint)."""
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
    if (o1 > eps and o2 < -eps or o1 < -eps and o2 > eps) and (o3 > eps and o4 < -eps or o3 < -eps and o4 > eps):
        return True
    return False


def check_part_self_intersections(part):
    """Verify neither the unfolded 2D mesh boundary nor glue tabs self-intersect."""
    pts = part["pts2d"]
    cut_segs = [(pts[u], pts[v]) for u, v in part["cut_edges"]]
    tab_segs = []
    for tab in part["tabs"]:
        poly = tab["poly"]
        for i in range(1, len(poly) - 1):
            tab_segs.append((poly[i], poly[i + 1]))
        # Include tab side arms slightly inset from shared base endpoints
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


def compute_part_outer_loops(n_verts, tris):
    """Extract ordered boundary loops and interior edges of a 2D triangulated disk mesh."""
    directed = {}
    edge_count = {}
    for a, b, c in tris:
        for u, v in ((a, b), (b, c), (c, a)):
            directed[(u, v)] = directed.get((u, v), 0) + 1
            key = (min(u, v), max(u, v))
            edge_count[key] = edge_count.get(key, 0) + 1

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

    return loops, [(u, v) for u, v in boundary_edges]


def build_part_record(
    part_id, title_jp, sheet_num, step_num,
    verts3d, tris,
    fold_edges=None,
    roll_edges=None,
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
    flip_3d_normals=False,
    manual_offset=(0.0, 0.0, 0.0),
    is_optional=False,
):
    """
    Create a unified Part dictionary containing both exact 3D mesh and exact 2D unfolded geometry.
    `fold_edges`: list of ((u, v), "mountain"|"valley")
    `roll_edges`: set of (min(u,v), max(u,v)) edges that are rolled softly (ticks only, no dashed crease)
    `tabs`: list of dict(edge=(u, v), depth=4.5, target="F3", bevel=28.0, clip=True)
    `holes`: list of list of 2D/3D points (closed interior cutout loops, e.g., B1 center hole)
    `slits`: list of dict(p0_idx_or_2d, p1_idx_or_2d, width_mm, label)
    """
    pts2d, max_err = unfold_triangle_tree(verts3d, tris, adj_edges=adj_edges, root_tri=root_tri, root_align=root_align)

    # Shift 2D pts so min_x = 0, min_y = 0 (before tabs/bleed)
    xs = [p[0] for p in pts2d]
    ys = [p[1] for p in pts2d]
    ox, oy = min(xs), min(ys)
    pts2d = [(x - ox, y - oy) for x, y in pts2d]

    loops, boundary_directed = compute_part_outer_loops(len(verts3d), tris)
    cut_edges = list(boundary_directed)

    # Map directed boundary edges -> outward 2D unit normals (for CCW mesh, outward normal of (u->v) is (+dy, -dx))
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
                # Check if (+dy, -dx) actually points away from triangle interior
                # Pick third vertex of the triangle owning (u, v)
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

    # Build glue tab polygons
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
            depth=tspec.get("depth", 4.5),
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

    # Convert fold edges
    fold_records = []
    for (u, v), kind in (fold_edges or []):
        fold_records.append({"p0": list(pts2d[u]), "p1": list(pts2d[v]), "kind": kind})

    # Convert registration tick edges (short 1.2 mm ticks perpendicular to boundary/roll edges)
    tick_records = []
    for (u, v) in (ticks or []):
        if (u, v) in edge_outward:
            nx, ny = edge_outward[(u, v)]
            mx = 0.5 * (pts2d[u][0] + pts2d[v][0])
            my = 0.5 * (pts2d[u][1] + pts2d[v][1])
            tick_records.append({"p0": [mx, my], "p1": [mx - nx * 1.4, my - ny * 1.4]})
        elif (v, u) in edge_outward:
            nx, ny = edge_outward[(v, u)]
            mx = 0.5 * (pts2d[u][0] + pts2d[v][0])
            my = 0.5 * (pts2d[u][1] + pts2d[v][1])
            tick_records.append({"p0": [mx, my], "p1": [mx - nx * 1.4, my - ny * 1.4]})

    # Compute full bounding box including tabs + bleed
    all_x = [p[0] for p in pts2d] + [pt[0] for t in tab_records for pt in t["poly"]]
    all_y = [p[1] for p in pts2d] + [pt[1] for t in tab_records for pt in t["poly"]]
    min_x, max_x = min(all_x) - BLEED_MM - 1.0, max(all_x) + BLEED_MM + 1.0
    min_y, max_y = min(all_y) - BLEED_MM - 1.0, max(all_y) + BLEED_MM + 1.0

    # Shift everything so artwork canvas starts cleanly at (0, 0) in local canvas coordinates
    # Wait: keep part local coords cleanly centered on body min=(0,0), and store `canvas_offset=(min_x, min_y)`!
    part = {
        "id": part_id,
        "title_jp": title_jp,
        "sheet": sheet_num,
        "step": step_num,
        "is_optional": is_optional,
        "verts3d": [[v.x, v.y, v.z] for v in verts3d],
        "verts3d_vec": verts3d,
        "tris": tris,
        "flip_3d_normals": flip_3d_normals,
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
    return part


# ---------------------------------------------------------------------------
# 4. ALL PART BUILDERS (FUSELAGE, WINGS, TAIL, PROPULSION, GEAR, DETAILS)
# ---------------------------------------------------------------------------

def build_fuselage_parts():
    parts = []
    n_c = len(RING_PHIS_DEG)  # 13 (0 and 12 are seam at belly 180 / -180)
    phis_rad = [math.radians(d) for d in RING_PHIS_DEG]

    # Precompute 8 station rings
    station_pts = []
    for y in FUSELAGE_Y_STATIONS:
        station_pts.append([fuselage_point(y, pr) for pr in phis_rad])

    # F0: Nose Cowling Face Cap (at Y = -70.0, 12-gon fan from center)
    # Build as triangle strip / fan cleanly unfolded directly in X-Z plane!
    pts_f0_ring = [fuselage_point(-70.0, math.radians(d)) for d in RING_PHIS_DEG[:-1]]
    center_f0 = sum(pts_f0_ring, Vector((0, 0, 0))) / len(pts_f0_ring)
    verts_f0 = [center_f0] + pts_f0_ring
    # Note: looking from -Y toward +Y, phi goes 180(bot) -> +90(Port +X) -> 0(top) -> -90(Stbd -X)
    tris_f0 = []
    for i in range(len(pts_f0_ring)):
        inext = (i + 1) % len(pts_f0_ring)
        tris_f0.append((0, i + 1, inext + 1))
    # Add 4 small tabs around F0 or receive tabs from F1 (F1 has front tabs, so F0 needs NO tabs!)
    parts.append(build_part_record(
        "F0", "機首カウリング前面", 1, 1,
        verts_f0, tris_f0,
        art_mode="3d_livery",
        extra_meta={"f0_center_guide": True},
        manual_offset=(0.0, -14.0, 0.0),
    ))

    # F1..F7: Fuselage Rings
    ring_names = [
        ("F1", "胴体 前部1 (カウル前)", 1, 1, (0.0, -7.0, 0.0)),
        ("F2", "胴体 前部2 (カウル後)", 1, 1, (0.0, -3.5, 0.0)),
        ("F3", "胴体 前部3 (風防)", 1, 1, (0.0, 0.0, 0.0)),
        ("F4", "胴体 中央 (ドア・主翼桁)", 1, 1, (0.0, 0.0, 0.0)),
        ("F5", "胴体 後部1 (後窓)", 2, 3, (0.0, 5.0, 0.0)),
        ("F6", "胴体 後部2 (テイルコーン前)", 2, 3, (0.0, 10.0, 0.0)),
        ("F7", "胴体 後部3 (水平尾翼スロット)", 2, 3, (0.0, 15.0, 0.0)),
    ]

    for r_idx, (pid, title, sh, st, m_off) in enumerate(ring_names):
        ring_fwd = station_pts[r_idx]
        ring_aft = station_pts[r_idx + 1]
        verts = ring_fwd + ring_aft  # 0..12 = fwd, 13..25 = aft
        tris = []
        adj = set()
        for j in range(n_c - 1):
            a, b = j, j + 1
            c, d = n_c + j, n_c + j + 1
            # Consistent quad diagonal
            tris.append((a, b, d))
            tris.append((a, d, c))
            adj.add((min(a, d), max(a, d)))
            if j > 0:
                adj.add((min(a, c), max(a, c)))
        # Wait: ensure every triangle connects across ring
        for j in range(n_c - 2):
            adj.add((min(j + 1, n_c + j + 1), max(j + 1, n_c + j + 1)))

        tabs = []
        # 1. Belly seam tab along Port-side aft-to-fwd edge (j = 0 -> 13)
        tabs.append({"edge": (0, n_c), "depth": 5.0, "target": f"{pid}下面", "bevel": 22.0, "clip": False})

        # 2. Front tabs on F1 (to glue F0 nose cap)
        if pid == "F1":
            for j in (1, 3, 5, 7, 9, 11):
                tabs.append({"edge": (j, j + 1), "depth": 4.0, "target": "F0", "bevel": 30.0})

        # 3. Sawtooth aft tabs on F1..F6 to join next ring (skip F3->F4 seam? No, F3 joins F4!)
        if pid in ("F1", "F2", "F3", "F4", "F5", "F6"):
            nxt_id = f"F{r_idx + 2}"
            # Put tabs on every facet except seam corners if crowded, actually all 12 facets with clipping work great!
            for j in range(n_c - 1):
                depth = 4.2 if r_idx < 5 else 3.6
                tabs.append({"edge": (n_c + j, n_c + j + 1), "depth": depth, "target": nxt_id, "bevel": 30.0})
        elif pid == "F7":
            # Aft tabs for F8 tail end cap
            for j in (1, 4, 7, 10):
                tabs.append({"edge": (n_c + j, n_c + j + 1), "depth": 3.2, "target": "F8", "bevel": 30.0})

        # Add registration ticks at top-center (j=6) and mid-sides (j=3, j=9) on fwd & aft edges
        ticks = [(5, 6), (6, 7), (n_c + 5, n_c + 6), (n_c + 6, n_c + 7)]

        # Compute exact 2D slit positions for F4 (wing spar W0) and F7 (HStab T2)
        # We compute preliminary pts2d first, then map 3D slit endpoints barycentrically into 2D!
        slits_3d = []
        if pid == "F4":
            # Two 8 mm vertical slits on Port (+X) and Starboard (-X) at Y = -13.0, Z = 22.4..30.4
            for side, slabel in ((1.0, "主翼桁 W0 差込口(左)"), (-1.0, "主翼桁 W0 差込口(右)")):
                slits_3d.append({
                    "p0_3d": Vector((side * fuselage_x_at_yz(-13.0, 22.4), -13.0, 22.4)),
                    "p1_3d": Vector((side * fuselage_x_at_yz(-13.0, 30.4), -13.0, 30.4)),
                    "kind": "slit_line",
                    "label": "W0",
                })
        elif pid == "F7":
            # Two horizontal H-stab slots at Z = 40.5, Y = 50.8..70.8, height = 3.4 mm
            for side, slabel in ((1.0, "T2(左)"), (-1.0, "T2(右)")):
                slits_3d.append({
                    "p0_3d": Vector((side * fuselage_x_at_yz(50.8, 40.5), 50.8, 40.5)),
                    "p1_3d": Vector((side * fuselage_x_at_yz(70.8, 40.5), 70.8, 40.5)),
                    "height_mm": 3.4,
                    "kind": "slot_rect",
                    "label": "T2",
                })

        part = build_part_record(
            pid, title, sh, st,
            verts, tris,
            tabs=tabs,
            ticks=ticks,
            root_tri=10,
            root_align="x",
            adj_edges=adj,
            art_mode="3d_livery",
            extra_meta={"slits_3d": [[
                [s["p0_3d"].x, s["p0_3d"].y, s["p0_3d"].z],
                [s["p1_3d"].x, s["p1_3d"].y, s["p1_3d"].z],
                s["kind"],
                s.get("height_mm", 0.0),
                s.get("label", "")
            ] for s in slits_3d]},
            manual_offset=m_off,
        )

        # Project slits_3d into unfolded 2D using barycentric lookup on `part`
        if slits_3d:
            part["slits"] = _project_slits_to_2d(part, slits_3d)

        parts.append(part)

    # F8: Tailcone Aft Closure Cap (Y = +72.0)
    pts_f8_ring = [fuselage_point(72.0, math.radians(d)) for d in RING_PHIS_DEG[:-1]]
    center_f8 = sum(pts_f8_ring, Vector((0, 0, 0))) / len(pts_f8_ring)
    verts_f8 = [center_f8] + pts_f8_ring
    tris_f8 = [(0, (i + 1) % len(pts_f8_ring) + 1, i + 1) for i in range(len(pts_f8_ring))]
    parts.append(build_part_record(
        "F8", "胴体 後端キャップ", 2, 3,
        verts_f8, tris_f8,
        art_mode="3d_livery",
        manual_offset=(0.0, 21.0, 0.0),
    ))

    # Internal Bulkhead Formers B1 (y=-36), B2 (y=-17), B3 (y=+24)
    bulkheads = [
        ("B1", "胴体隔壁1 (Y=-36)", 2, 1, -36.0, 6.5, (0.0, -5.0, 0.0)),
        ("B2", "胴体隔壁2 (Y=-17)", 2, 1, -17.0, 7.5, (0.0, -2.0, 0.0)),
        ("B3", "胴体隔壁3 (Y=+24)", 2, 3, 24.0, 6.0, (0.0, 7.0, 0.0)),
    ]
    for bid, title, sh, st, y_b, hole_r, m_off in bulkheads:
        ring_raw = [fuselage_point(y_b, math.radians(d)) for d in RING_PHIS_DEG[:-1]]
        c_b = sum(ring_raw, Vector((0, 0, 0))) / len(ring_raw)
        # Inset by PAPER_CLEARANCE_MM toward center
        ring_in = []
        for p in ring_raw:
            dv = p - c_b
            L = dv.length
            ring_in.append(c_b + dv * max(0.5, (L - PAPER_CLEARANCE_MM) / L))
        verts_b = [c_b] + ring_in
        tris_b = [(0, i + 1, (i + 1) % len(ring_in) + 1) for i in range(len(ring_in))]
        # 4 rim tabs (top, port, bottom, starboard)
        tabs_b = [
            {"edge": (1, 2), "depth": 3.5, "target": "下面", "bevel": 26.0},
            {"edge": (4, 5), "depth": 3.5, "target": "左側面", "bevel": 26.0},
            {"edge": (6, 7), "depth": 3.5, "target": "上面", "bevel": 26.0},
            {"edge": (10, 11), "depth": 3.5, "target": "右側面", "bevel": 26.0},
        ]
        part_b = build_part_record(
            bid, title, sh, st,
            verts_b, tris_b,
            tabs=tabs_b,
            art_mode="flat_bulkhead",
            flat_color=(244, 244, 240),
            extra_meta={"hole_radius_mm": hole_r},
            manual_offset=m_off,
        )
        # Add circular cutout hole in 2D centered on vertex 0 (center c_b)
        c2 = part_b["pts2d"][0]
        hole_poly = [
            [round(c2[0] + hole_r * math.cos(2 * math.pi * k / 24), 4),
             round(c2[1] + hole_r * math.sin(2 * math.pi * k / 24), 4)]
            for k in range(24)
        ]
        part_b["holes"] = [hole_poly]
        parts.append(part_b)

    return parts


def _project_slits_to_2d(part, slits_3d):
    """Map 3D slit lines onto unfolded 2D triangle coordinates via closest point / barycentric coords."""
    v3 = [Vector(v) for v in part["verts3d"]]
    v2 = part["pts2d"]
    tris = part["tris"]
    out = []

    def pt3_to_pt2(p3):
        best_d = 1e9
        best_p2 = None
        for a, b, c in tris:
            pa, pb, pc = v3[a], v3[b], v3[c]
            # Project p3 onto plane of triangle (pa, pb, pc)
            n = (pb - pa).cross(pc - pa)
            nl = n.length
            if nl < 1e-8:
                continue
            n_u = n / nl
            dist_plane = abs((p3 - pa).dot(n_u))
            proj = p3 - n_u * ((p3 - pa).dot(n_u))
            # Barycentric
            v0 = pb - pa
            v1 = pc - pa
            v2_vec = proj - pa
            d00 = v0.dot(v0)
            d01 = v0.dot(v1)
            d11 = v1.dot(v1)
            d20 = v2_vec.dot(v0)
            d21 = v2_vec.dot(v1)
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
            # Slot rectangle along p0->p1 with width height_mm
            dx = p1_2d[0] - p0_2d[0]
            dy = p1_2d[1] - p0_2d[1]
            L = math.hypot(dx, dy)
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


# ---------------------------------------------------------------------------
# 4B. WINGS & DIHEDRAL SPAR (W0, W1-L/R, W2-L/R)
# ---------------------------------------------------------------------------

WING_DIHEDRAL_DEG = 5.5
WING_DIHEDRAL_TAN = math.tan(math.radians(WING_DIHEDRAL_DEG))
WING_X_ROOT_REF = 20.0
WING_X_TIP = 94.0
WING_X_WINGTIP_END = 106.0
WING_Z_ROOT = 26.5


def wing_section_params(x_abs):
    """Deformed SR22 wing geometry at span |x| in mm."""
    t = max(0.0, min(1.0, (x_abs - WING_X_ROOT_REF) / (WING_X_TIP - WING_X_ROOT_REF)))
    y_le = lerp(-27.0, -21.0, t)
    y_te = lerp(9.0, 3.0, t)
    z_mid = WING_Z_ROOT + max(0.0, x_abs - WING_X_ROOT_REF) * WING_DIHEDRAL_TAN
    thick = lerp(9.4, 6.2, t)
    return y_le, y_te, z_mid, thick


def build_wing_parts():
    parts = []

    # 1. W0-A & W0-B: Matched 2-ply laminated V-beam Dihedral Spar (X = -86..+86 mm, at Y = -13.0 mm)
    # Two identical flat rigid halves glued back-to-back for maximum strength and zero folding distortion!
    xs_w0 = [-86.0, -20.0, 0.0, 20.0, 86.0]
    def w0_z_bounds(x):
        ax = abs(x)
        if ax <= 20.0:
            return 22.8, 30.0
        t = (ax - 20.0) / (86.0 - 20.0)
        z_c = WING_Z_ROOT + (ax - WING_X_ROOT_REF) * WING_DIHEDRAL_TAN
        h = lerp(7.2, 4.6, t)
        return z_c - 0.5 * h, z_c + 0.5 * h

    y_spar = -13.0
    for pid_w0, title_w0, y_off_ply, flip_w in (
        ("W0-A", "主翼 上反角スパー (表)", -0.15, False),
        ("W0-B", "主翼 上反角スパー (裏・貼合用)", +0.15, True),
    ):
        verts_w0 = []
        for x in xs_w0:
            _, zt = w0_z_bounds(x)
            verts_w0.append(Vector((x, y_spar + y_off_ply, zt)))
        for x in xs_w0:
            zb, _ = w0_z_bounds(x)
            verts_w0.append(Vector((x, y_spar + y_off_ply, zb)))
        tris_w0 = []
        adj_w0 = set()
        for i in range(4):
            a, b = i, i + 1
            c, d = 5 + i, 5 + i + 1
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
            {"edge": (6, 7), "depth": 4.2, "target": "F4底", "bevel": 16.0},
            {"edge": (7, 8), "depth": 4.2, "target": "F4底", "bevel": 16.0},
        ]
        parts.append(build_part_record(
            pid_w0, title_w0, 3, 2,
            verts_w0, tris_w0,
            tabs=tabs_w0,
            ticks=[(2, 7)],
            root_tri=0,
            root_align="x",
            adj_edges=adj_w0,
            art_mode="flat_spar",
            flat_color=(244, 244, 240),
            manual_offset=(0.0, y_off_ply * 4.0, 22.0),
        ))

    # 2. W1-L & W1-R: 1-piece 8-segment cambered airfoil main wings
    # Profile loop starts at Upper TE (0), goes forward along Upper Camber (1, 2, 3),
    # rounds the Leading Edge (4 = nose), goes aft along Lower Camber (5, 6, 7), ends at Lower TE (8)
    airfoil_profile = [
        (1.00, 0.00),   # 0: Upper TE
        (0.68, 0.30),   # 1: Upper aft
        (0.35, 0.54),   # 2: Upper crest
        (0.10, 0.44),   # 3: Upper brow
        (0.00, 0.04),   # 4: Leading edge
        (0.10, -0.34),  # 5: Lower brow
        (0.35, -0.44),  # 6: Lower belly
        (0.68, -0.24),  # 7: Lower aft
        (1.00, 0.00),   # 8: Lower TE
    ]

    for side, pid, title, m_off in (
        (1.0, "W1-L", "左主翼 (ポート)", (26.0, 0.0, 0.0)),
        (-1.0, "W1-R", "右主翼 (スターボード)", (-26.0, 0.0, 0.0)),
    ):
        y_le_r, y_te_r, z_r, th_r = wing_section_params(WING_X_ROOT_REF)
        ch_r = y_te_r - y_le_r
        y_le_t, y_te_t, z_t, th_t = wing_section_params(WING_X_TIP)
        ch_t = y_te_t - y_le_t

        ring_root = []
        ring_tip = []
        for s, zn in airfoil_profile:
            yr = y_le_r + s * ch_r
            zr = z_r + zn * th_r
            xr = side * fuselage_x_at_yz(yr, zr)
            ring_root.append(Vector((xr, yr, zr)))

            yt = y_le_t + s * ch_t
            zt = z_t + zn * th_t
            xt = side * WING_X_TIP
            ring_tip.append(Vector((xt, yt, zt)))

        verts = ring_root + ring_tip  # 0..8 = root, 9..17 = tip
        n_p = len(airfoil_profile)  # 9
        tris = []
        adj = set()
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

        # Only crease lightly along LE (k=4 -> 13) and upper/lower brow/aft transitions?
        # Even better: keep main camber soft-rolled (ticks on edges) and ONLY score Leading Edge (4->13) + TE glue strip!
        folds = [((4, n_p + 4), "mountain")]
        ticks = [(2, n_p + 2), (6, n_p + 6)]

        tabs = [
            # Trailing edge glue flange along Upper TE (0 -> 9)
            {"edge": (0, n_p), "depth": 3.8, "target": "翼後縁", "bevel": 22.0, "clip": False},
        ]
        # Root sawtooth tabs contouring cleanly against F3/F4/F5 fuselage flanks
        for k in range(n_p - 1):
            tabs.append({"edge": (k, k + 1), "depth": 3.5, "target": "胴体側面", "bevel": 28.0})
        # Outer tip tabs (going inside W2 wingtip)
        for k in (1, 2, 5, 6):
            tabs.append({"edge": (n_p + k, n_p + k + 1), "depth": 3.0, "target": f"W2-{'L' if side > 0 else 'R'}", "bevel": 30.0})

        parts.append(build_part_record(
            pid, title, 3, 5,
            verts, tris,
            fold_edges=folds,
            tabs=tabs,
            ticks=ticks,
            root_tri=6,
            root_align="x",
            adj_edges=adj,
            art_mode="3d_livery",
            manual_offset=m_off,
        ))

    # 3. W2-L & W2-R: Upward-flared Cirrus G3/G5 Wingtips (X = 94..106 mm, exact 9-pt match to W1 tip!)
    wt_profile = airfoil_profile
    for side, pid, title, m_off in (
        (1.0, "W2-L", "左ウイングチップ (赤灯)", (38.0, 0.0, 0.0)),
        (-1.0, "W2-R", "右ウイングチップ (緑灯)", (-38.0, 0.0, 0.0)),
    ):
        y_le_in, y_te_in, z_in, th_in = wing_section_params(WING_X_TIP)
        ch_in = y_te_in - y_le_in
        y_le_out, y_te_out, z_out, th_out = -11.0, 2.5, z_in + 4.0, 0.75
        ch_out = y_te_out - y_le_out

        ring_in = [Vector((side * WING_X_TIP, y_le_in + s * ch_in, z_in + zn * th_in)) for s, zn in wt_profile]
        ring_out = [Vector((side * WING_X_WINGTIP_END, y_le_out + s * ch_out, z_out + zn * th_out)) for s, zn in wt_profile]
        verts = ring_in + ring_out
        n_w = len(wt_profile)  # 9
        tris = []
        adj = set()
        for k in range(n_w - 1):
            a, b = k, k + 1
            c, d = n_w + k, n_w + k + 1
            if side > 0:
                tris.append((a, b, d))
                tris.append((a, d, c))
            else:
                tris.append((a, d, b))
                tris.append((a, c, d))
            adj.add((min(a, d), max(a, d)))
            if k > 0:
                adj.add((min(a, c), max(a, c)))
        adj.add((min(n_w - 1, 2 * n_w - 1), max(n_w - 1, 2 * n_w - 1)))

        tabs = [
            {"edge": (0, n_w), "depth": 3.0, "target": "チップ後縁", "bevel": 22.0, "clip": False},
            {"edge": (n_w + 1, n_w + 2), "depth": 1.4, "target": "チップ端", "bevel": 28.0},
            {"edge": (n_w + 6, n_w + 7), "depth": 1.4, "target": "チップ端", "bevel": 28.0},
        ]
        parts.append(build_part_record(
            pid, title, 3, 5,
            verts, tris,
            fold_edges=[((4, n_w + 4), "mountain")],
            tabs=tabs,
            root_tri=6,
            root_align="x",
            adj_edges=adj,
            art_mode="3d_livery",
            manual_offset=m_off,
        ))

    return parts


# ---------------------------------------------------------------------------
# 4C. EMPENNAGE (T1 VERTICAL STABILIZER, T2 HORIZONTAL STABILIZER)
# ---------------------------------------------------------------------------

def build_empennage_parts():
    parts = []

    # 1. T1: Vertical Stabilizer + Rudder folded symmetrically along razor-sharp STRAIGHT TRAILING EDGE!
    # Profile vertices (Y, Z) along silhouette, ordered from TE bottom -> curved rudder corner -> fuselage saddle -> dorsal fillet -> fin LE -> top tip -> TE top:
    # Let's check: top tip edge is Y=76..88 at Z=92 (flat top), TE goes straight from (80, 41) to (88, 92)!
    # Wait: let's define the rudder lower corner nicely:
    # Saddle on fuselage:
    #   0: (30.0, fuselage_point(30.0, 0).z - 0.5)  -> dorsal start on F6
    #   1: (49.0, fuselage_point(49.0, 0).z - 0.5)  -> dorsal bend at F6/F7
    #   2: (55.0, 52.0) -> main fin LE base
    #   3: (74.5, 90.0) -> fin LE upper curve
    #   4: (78.5, 92.0) -> top LE corner
    #   5: (88.0, 92.0) -> top TE corner (TE top!)
    #   6: (80.0, 41.0) -> rudder TE bottom shoulder (straight line 5->6!)
    #   7: (77.0, 35.5) -> rounded lower rudder corner
    #   8: (72.0, 34.5) -> bottom at F8 tailcone
    #   9: (72.0, 46.5) -> top of F8 at tailcone
    # Actually, tracing the outer silhouette cleanly without crossing F7/F8:
    #   Port half (+X) and Starboard half (-X) share the exact TE line:
    #     TE_top = (0, 88.0, 92.0)
    #     TE_bot = (0, 80.5, 42.0)
    #   WAIT: look at the lower rudder overhang below Z=42.0: (80.5, 42.0) -> (78.5, 36.5) -> (72.0, 35.0) -> (72.0, 46.5)!
    #   Notice (72.0, 46.5) meets F7/F8 top ridge! And (72.0, 35.0) meets F8 bottom!
    #   So if TE_bot is at (80.5, 42.0), the segment (80.5, 42.0)->(78.5, 36.5)->(72.0, 35.0) wraps smoothly around the rounded rudder bottom corner, with X-thickness tapering cleanly to 0 at TE_top..TE_bot and along the bottom corner!
    #   Wait: let's keep the entire straight TE from (79.5, 36.5) to (88.0, 92.0) on the fold line?
    #   Check (79.5, 36.5) to (88.0, 92.0): that's a single straight line! And from (79.5, 36.5) to (72.0, 35.0) is just the tiny rounded white bottom heel (`7.5 mm` long) going forward to F8 (`Y=72`)!
    #   Even better: let's compute exact `z_top(y)` at `30, 49, 72` so T1 hugs F6/F7 seamlessly!
    z30 = fuselage_point(30.0, 0.0).z - 0.5
    z49 = fuselage_point(49.0, 0.0).z - 0.5
    z72 = fuselage_point(72.0, 0.0).z - 0.5

    # Silhouette points: (y, z, half_x_thickness)
    # Order around perimeter:
    # P0: TE_top (88.0, 92.0, 0.0)
    # P1: Top_fwd (76.5, 92.0, 1.1)
    # P2: Fin_LE_top (73.5, 89.0, 1.3)
    # P3: Dorsal_bend (53.5, 53.0, 2.2)
    # P4: Dorsal_fwd (30.0, z30, 1.2)
    # P5: Saddle_mid (49.0, z49, 2.0)
    # P6: Saddle_aft (72.0, z72, 1.8)
    # P7: F8_bot (72.0, 35.0, 1.2)
    # P8: Rudder_heel (78.5, 36.2, 0.4)
    # P9: TE_bot (79.5, 40.0, 0.0)
    # Wait: let's check if P4->P5->P6->P7->P8->P9 encloses the interior cleanly without self-overlap!
    # Notice P6 (72, 46.5) is ABOVE P7 (72, 35.0), and P4(30,60)->P5(49,51)->P6(72,46.5) is the fuselage top!
    # Wait: T1 sits ON TOP of F6/F7 (from P4 to P6), and overhangs BEHIND F8 (from P6 down to P7, then P8->P9)!
    # So the bottom edge of T1 is: P4(30, z30) -> P5(49, z49) -> P6(72, z72) -> P7(72, 35.0) -> P8(78.5, 36.2) -> P9(79.6, 40.5)!
    # Wait: at P6 (72, 46.5), going down to P7 (72, 35.0), that vertical edge sits directly against F8!
    # Let's check thickness along P0..P9: if we use a clean 3D triangulated fan/strip from an interior point? Wait: P4->P5->P6->P7 is slightly concave at P6, wait: does a simple convex-triangulated polygon unfold rigidly onto a plane?
    # YES! ANY planar-like or gently curved surface? Wait: if Left half has varying `half_x(y, z)` (3D camber), its triangles aren't coplanar, so unfolding across triangles can introduce tiny Gaussian curvature distortion IF `half_x` varies non-linearly across 2D!
    # AHA! THAT IS A CRITICAL MATHEMATICAL CHECK!
    # If Left wall is a **ruled/planar tilted sheet** (zero Gaussian curvature — e.g., `x = side * (x_hinge_line_taper)` or strictly flat tilted panel sloping linearly from `x = 0` at TE to `x = side * 2.1 mm` at LE/root), then **Gaussian curvature is ZERO**, so ALL triangles lie on ONE plane and unfold with **`0.0000 mm` edge distortion** AND fold together as a crisp 3D wedge!
    # Let's check that! If `x_left(y, z) = +max(0.0, (y_te(z) - y) * 0.068)` (linear function of `y` and `z`!):
    # Every point on Left wall satisfies the exact plane equation `x = a*y + b*z + c`!
    # Wait: at TE `(88, 92) -> (79.5, 40)`: `y_te(z) = 79.5 + (88.0 - 79.5)*(z - 40.0)/(92.0 - 40.0)` -> `x = 0` right along the straight TE line!
    # At Fin LE `(53.5, 53.0)`: `y_te(53) ≈ 81.6`, so `dx = (81.6 - 53.5) * 0.065 = 1.83 mm` (`3.66 mm` thick)!
    # At Top LE `(76.5, 92.0)`: `y_te(92) = 88.0`, so `dx = (88.0 - 76.5) * 0.065 = 0.75 mm` (`1.5 mm` thick)!
    # At Saddle `(49.0, 51.0)`: `dx = (81.3 - 49.0) * 0.065 = 2.10 mm` (`4.2 mm` thick)!
    # At F8 bottom `(72.0, 35.0)`: `y_te(35) ≈ 78.7`, so `dx = (78.7 - 72.0) * 0.065 = 0.44 mm`!
    # At Rudder heel `(78.5, 36.2)`: `x = 0.0` (keep heel flush/glued shut cleanly)!
    # Look at the properties of `x_left(y, z) = 0.065 * (y_te(z) - y)` clamped nicely:
    # 1. It is an EXACT 3D plane! Zero Gaussian curvature -> **0.000000 mm** unfolding distortion!
    # 2. The Left plane and Right plane meet at `x = 0` along the ENTIRE straight Trailing Edge `P9 -> P0`!
    # 3. At the LE (`P1..P4`) and Top (`P0..P1`), we attach a slim `2 * x_left` wide **flat LE / Top wrap strip** on Left side so the front and top edges close into a true 3D hollow wedge with zero exposed cut gap!
    # 4. Along the Saddle (`P4->P5->P6->P7`), we add contoured saddle glue tabs that glue straight onto `F6`, `F7`, and `F8`!

    def te_y_at_z(z):
        return 79.5 + (88.0 - 79.5) * (z - 40.0) / (92.0 - 40.0)

    def t1_x_plane(y, z):
        # Strictly planar linear equation (zero Gaussian curvature -> 0.0000 mm unfolding error!)
        return 0.065 * (te_y_at_z(z) - y)

    # Perimeter 2D points (y, z) for T1 side wall:
    t1_loop_yz = [
        (88.0, 92.0),   # 0: TE top
        (76.5, 92.0),   # 1: Top LE
        (73.5, 89.2),   # 2: Upper LE corner
        (53.5, 53.0),   # 3: Main LE base / dorsal junction
        (30.0, z30),    # 4: Dorsal forward tip on F6
        (49.0, z49),    # 5: Saddle bend F6/F7
        (72.0, z72),    # 6: Saddle aft at F8 top
        (72.0, 35.2),   # 7: F8 bottom
        (78.2, 36.2),   # 8: Rounded white lower rudder corner
        (79.5, 40.0),   # 9: TE bottom
    ]

    # Left (+X, idx 0..9), Right (-X, idx 10..17) sharing ONLY straight trailing edge 0 and 9!
    verts_t1 = [Vector((t1_x_plane(y, z), y, z)) for y, z in t1_loop_yz]
    right_idx_map = {0: 0, 9: 9}
    for k in range(1, 9):
        y, z = t1_loop_yz[k]
        right_idx_map[k] = len(verts_t1)
        verts_t1.append(Vector((-t1_x_plane(y, z), y, z)))

    # Explicit non-overlapping convex triangulation of the T1 silhouette (0..9)
    base_tris = [
        (0, 1, 2),
        (0, 2, 3),
        (3, 4, 5),
        (3, 5, 6),
        (0, 3, 6),
        (0, 6, 9),
        (6, 7, 8),
        (6, 8, 9),
    ]
    base_adj = [(0, 2), (0, 3), (3, 5), (3, 6), (0, 6), (6, 8), (6, 9)]

    tris_t1 = []
    adj_t1 = {(0, 9)}
    for a, b, c in base_tris:
        tris_t1.append((a, c, b))
        tris_t1.append((right_idx_map[a], right_idx_map[b], right_idx_map[c]))
    for u, v in base_adj:
        adj_t1.add((min(u, v), max(u, v)))
        ru, rv = right_idx_map[u], right_idx_map[v]
        adj_t1.add((min(ru, rv), max(ru, rv)))

    folds_t1 = [((0, 9), "mountain")]

    # Add slim flat spine tabs on Left (to glue to Right LE/top/heel) + saddle tabs on Left & Right (to glue onto F6/F7/F8)
    tabs_t1 = [
        {"edge": (0, 1), "depth": 1.8, "target": "T1上端", "bevel": 20.0},
        {"edge": (2, 3), "depth": 3.2, "target": "T1前縁", "bevel": 24.0},
        {"edge": (3, 4), "depth": 2.6, "target": "T1背鰭", "bevel": 26.0},
        {"edge": (4, 5), "depth": 3.5, "target": "F6上", "bevel": 26.0},
        {"edge": (5, 6), "depth": 3.5, "target": "F7上", "bevel": 26.0},
        {"edge": (6, 7), "depth": 2.8, "target": "F8", "bevel": 26.0},
        {"edge": (7, 8), "depth": 2.2, "target": "T1下部", "bevel": 24.0},
        {"edge": (right_idx_map[4], right_idx_map[5]), "depth": 3.5, "target": "F6上", "bevel": 26.0},
        {"edge": (right_idx_map[5], right_idx_map[6]), "depth": 3.5, "target": "F7上", "bevel": 26.0},
        {"edge": (right_idx_map[6], right_idx_map[7]), "depth": 2.8, "target": "F8", "bevel": 26.0},
    ]

    parts.append(build_part_record(
        "T1", "垂直尾翼・ラダー (CATC紋章)", 2, 4,
        verts_t1, tris_t1,
        fold_edges=folds_t1,
        tabs=tabs_t1,
        root_tri=10,
        root_align="y",
        adj_edges=adj_t1,
        art_mode="3d_livery",
        manual_offset=(0.0, 18.0, 20.0),
    ))

    # 2. T2: Horizontal Stabilizer (1-piece pass-through folded plank at Z = 40.5, X = -43..+43)
    # Straight Trailing Edge at Y = 70.5 mm (shared fold line!)
    # Leading edge tapers from Y = 51.0 at X=0 to Y = 57.5 at X=±43
    # Thickness = 3.2 mm at X=0 tapering to 1.8 mm at X=±43 (exact planar linear top & bottom!)
    # Wait: for zero Gaussian curvature on BOTH halves, each half has 2 flat planar wing panels (Port and Stbd) meeting at X=0!
    z_h = 40.5
    def t2_le_y(x):
        return lerp(51.0, 57.5, abs(x) / 43.0)
    def t2_half_z(x):
        return lerp(1.5, 0.85, abs(x) / 43.0)

    # Shared TE line: 0=(-43, 70.5, z_h), 1=(0, 70.5, z_h), 2=(+43, 70.5, z_h)
    # Top LE line: 3=(-43, 57.5, z_h+0.85), 4=(0, 51.0, z_h+1.5), 5=(+43, 57.5, z_h+0.85)
    # Bot LE line: 6=(-43, 57.5, z_h-0.85), 7=(0, 51.0, z_h-1.5), 8=(+43, 57.5, z_h-0.85)
    verts_t2 = [
        Vector((-43.0, 70.5, z_h)),
        Vector((0.0, 70.5, z_h)),
        Vector((43.0, 70.5, z_h)),
        Vector((-43.0, 57.5, z_h + 0.85)),
        Vector((0.0, 51.0, z_h + 1.5)),
        Vector((43.0, 57.5, z_h + 0.85)),
        Vector((-43.0, 57.5, z_h - 0.85)),
        Vector((0.0, 51.0, z_h - 1.5)),
        Vector((43.0, 57.5, z_h - 0.85)),
    ]
    tris_t2 = [
        # Top half (normals +Z)
        (0, 1, 4), (0, 4, 3),
        (1, 2, 5), (1, 5, 4),
        # Bottom half (normals -Z)
        (0, 7, 1), (0, 6, 7),
        (1, 8, 2), (1, 7, 8),
    ]
    adj_t2 = {(0, 1), (1, 2), (0, 4), (1, 4), (1, 5), (0, 7), (1, 7), (1, 8)}
    folds_t2 = [((0, 1), "mountain"), ((1, 2), "mountain"), ((1, 4), "valley"), ((1, 7), "valley")]
    tabs_t2 = [
        {"edge": (3, 4), "depth": 3.0, "target": "T2前縁", "bevel": 24.0},
        {"edge": (4, 5), "depth": 3.0, "target": "T2前縁", "bevel": 24.0},
        {"edge": (0, 3), "depth": 2.2, "target": "T2右端", "bevel": 28.0},
        {"edge": (2, 5), "depth": 2.2, "target": "T2左端", "bevel": 28.0},
    ]
    parts.append(build_part_record(
        "T2", "水平尾翼 (胴体貫通式)", 2, 4,
        verts_t2, tris_t2,
        fold_edges=folds_t2,
        tabs=tabs_t2,
        root_tri=0,
        root_align="x",
        adj_edges=adj_t2,
        art_mode="3d_livery",
        manual_offset=(28.0, 15.0, 0.0),
    ))

    return parts


# ---------------------------------------------------------------------------
# 4D. PROPULSION (P0, P1, P2, P3a, P3b, P3c)
# ---------------------------------------------------------------------------

def build_propulsion_parts():
    parts = []
    hub_z = 41.5
    y_back = -70.0
    y_mid = -79.0
    y_tip = -89.0
    r0 = 9.4
    r1 = 6.2

    # P0: Circular Spinner Backplate (Ø21 mm at Y = -70.0)
    n_s = 16
    verts_p0 = [Vector((0.0, y_back, hub_z))]
    for i in range(n_s):
        ang = 2.0 * math.pi * i / n_s
        verts_p0.append(Vector((r0 * math.cos(ang), y_back, hub_z + r0 * math.sin(ang))))
    tris_p0 = [(0, i + 1, (i + 1) % n_s + 1) for i in range(n_s)]
    parts.append(build_part_record(
        "P0", "スピナー背板 (プロペラ位置ガイド)", 4, 6,
        verts_p0, tris_p0,
        art_mode="flat_p0",
        flat_color=(248, 248, 250),
        extra_meta={"angles_deg": [10.0, 130.0, 250.0], "radius_mm": r0},
        manual_offset=(0.0, -24.0, 0.0),
    ))

    # P1: Ogive Spinner Base Frustum (R = 10.5 -> 6.8, Y = -70 -> -79)
    n_cone = 16
    verts_p1 = []
    for k in range(n_cone + 1):
        ang = 2.0 * math.pi * k / n_cone
        verts_p1.append(Vector((r0 * math.cos(ang), y_back, hub_z + r0 * math.sin(ang))))
    for k in range(n_cone + 1):
        ang = 2.0 * math.pi * k / n_cone
        verts_p1.append(Vector((r1 * math.cos(ang), y_mid, hub_z + r1 * math.sin(ang))))
    tris_p1 = []
    adj_p1 = set()
    for k in range(n_cone):
        a, b = k, k + 1
        c, d = (n_cone + 1) + k, (n_cone + 1) + k + 1
        tris_p1.append((a, b, d))
        tris_p1.append((a, d, c))
        adj_p1.add((min(a, d), max(a, d)))
        if k > 0:
            adj_p1.add((min(a, c), max(a, c)))
    adj_p1.add((min(n_cone, 2 * n_cone + 1), max(n_cone, 2 * n_cone + 1)))
    tabs_p1 = [{"edge": (0, n_cone + 1), "depth": 3.5, "target": "P1端", "bevel": 20.0, "clip": False}]
    for k in (1, 4, 7, 10, 13):
        tabs_p1.append({"edge": (n_cone + 1 + k, n_cone + 2 + k), "depth": 3.0, "target": "P2", "bevel": 30.0})
    parts.append(build_part_record(
        "P1", "スピナー基部 (円錐台)", 4, 6,
        verts_p1, tris_p1,
        tabs=tabs_p1,
        ticks=[(0, 1), (8, 9)],
        root_tri=0,
        root_align="x",
        adj_edges=adj_p1,
        art_mode="flat_spinner",
        flat_color=(24, 26, 30),
        manual_offset=(0.0, -33.0, 0.0),
    ))

    # P2: Ogive Spinner Nose Cone (R = 6.8 -> 0.5, Y = -79 -> -89)
    verts_p2 = []
    for k in range(n_cone + 1):
        ang = 2.0 * math.pi * k / n_cone
        verts_p2.append(Vector((r1 * math.cos(ang), y_mid, hub_z + r1 * math.sin(ang))))
    for k in range(n_cone + 1):
        ang = 2.0 * math.pi * k / n_cone
        verts_p2.append(Vector((0.6 * math.cos(ang), y_tip, hub_z + 0.6 * math.sin(ang))))
    tris_p2 = []
    adj_p2 = set()
    for k in range(n_cone):
        a, b = k, k + 1
        c, d = (n_cone + 1) + k, (n_cone + 1) + k + 1
        tris_p2.append((a, b, d))
        tris_p2.append((a, d, c))
        adj_p2.add((min(a, d), max(a, d)))
        if k > 0:
            adj_p2.add((min(a, c), max(a, c)))
    tabs_p2 = [{"edge": (0, n_cone + 1), "depth": 3.0, "target": "P2端", "bevel": 22.0, "clip": False}]
    parts.append(build_part_record(
        "P2", "スピナー先端コーン", 4, 6,
        verts_p2, tris_p2,
        tabs=tabs_p2,
        root_tri=0,
        root_align="x",
        adj_edges=adj_p2,
        art_mode="flat_spinner",
        flat_color=(24, 26, 30),
        manual_offset=(0.0, -42.0, 0.0),
    ))

    # P3a, P3b, P3c: 3 Fold-Over Laminated Scimitar Blades (R = 5..28 mm from hub, parked at 10, 130, 250 deg)
    # Build as 2 flat halves folded along the straight trailing/leading edge axis (tip edge)!
    # Blade local coords before rotation: radial u in [6.5, 28.0] mm along +Z, width v across X:
    # Scimitar profile (u_frac, x_le, x_te):
    blade_profile = [
        (0.00, -1.8, 1.8),    # Root at spinner exit (r=6.5 mm)
        (0.25, -3.5, 3.6),
        (0.55, -4.4, 4.1),
        (0.82, -4.2, 3.2),
        (0.95, -3.0, 1.8),
        (1.00, -1.6, 0.4),    # Tip
    ]
    # To unfold 2-sided laminated blade with ZERO overlap, fold across the straight outer tip edge (last segment u=1.0)
    # OR fold along the straight blade axis (actually a straight edge at the tip or root)!
    # Wait: folding along the TIP edge means the blade folds head-to-toe (`28 mm` -> `56 mm` long strip, narrow `8.5 mm` wide)!
    # Let's check: folding along the straight TIP edge (`x=-1.6..+0.4` at `r=28`) gives a single narrow `52 mm × 9 mm` strip!
    # Both sides get crisp jet-black + TWO WHITE TIP STRIPES near the fold!
    # Wait: let's add a `4 mm` folded root glue tab at the bottom of one half so it glues cleanly onto `P0`!
    blade_angles = [("P3a", "プロペラ羽根 A", 10.0), ("P3b", "プロペラ羽根 B", 130.0), ("P3c", "プロペラ羽根 C", 250.0)]
    for idx_b, (pid, title, ang_deg) in enumerate(blade_angles):
        ang = math.radians(ang_deg)
        ca, sa = math.cos(ang), math.sin(ang)
        # Pitch rotation around blade radial axis
        pitch = math.radians(24.0)
        cp, sp = math.cos(pitch), math.sin(pitch)
        y_prop = -73.0

        def b_pt(r_frac, x_local, side_y):
            r = lerp(6.0, 28.0, r_frac)
            # Pitch turns x_local into (X, Y)
            px = x_local * cp
            py = x_local * sp + side_y * 0.25
            # Rotate by parked angle around Y axis (matching Blender blade rotation `(0, rad(ang_deg), 0)`)
            wx = px * ca + r * sa
            wz = -px * sa + r * ca + hub_z
            return Vector((wx, y_prop + py, wz))

        # Front face (side_y=-1) indices 0..11, Back face (side_y=+1) sharing tip edge (5, 11)!
        # Front LE: 0..5 (r=0..1), Front TE: 6..11 (r=0..1) -> tip edge is (5, 11)
        # Back LE: 12..16 (r=0..0.95), 5(shared); Back TE: 17..21 (r=0..0.95), 11(shared)
        verts_b = []
        for rf, xl, xr in blade_profile:
            verts_b.append(b_pt(rf, xl, -1.0))  # 0..5
        for rf, xl, xr in blade_profile:
            verts_b.append(b_pt(rf, xr, -1.0))  # 6..11
        # Back face sharing 5 and 11
        for k in range(5):
            rf, xl, xr = blade_profile[k]
            verts_b.append(b_pt(rf, xl, +1.0))  # 12..16
        for k in range(5):
            rf, xl, xr = blade_profile[k]
            verts_b.append(b_pt(rf, xr, +1.0))  # 17..21

        tris_b = []
        adj_b = set()
        for k in range(5):
            a, b = k, k + 1
            c, d = 6 + k, 6 + k + 1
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

        tabs_b = [{"edge": (0, 6), "depth": 3.5, "target": "P0背板", "bevel": 18.0, "clip": False}]
        m_off = (14.0 * sa, -12.0, 14.0 * ca)
        parts.append(build_part_record(
            pid, title, 4, 6,
            verts_b, tris_b,
            fold_edges=[((5, 11), "mountain")],
            tabs=tabs_b,
            root_tri=0,
            root_align="y",
            adj_edges=adj_b,
            art_mode="flat_prop",
            flat_color=(24, 26, 30),
            extra_meta={"blade_len_mm": 22.0},
            manual_offset=m_off,
        ))

    return parts


# ---------------------------------------------------------------------------
# 4E. LANDING GEAR & SPEED-SHOE WHEEL PANTS (G1-G6)
# ---------------------------------------------------------------------------

def _build_wheel_pant_part(pid, title, cx, y_fwd, y_aft, z_bot, z_dome, half_w, m_off):
    """
    1-piece Cirrus Speed-Shoe Wheel Pant:
      - Center spine strip curving over bulbous front dome and down to duckbill tail (6 segments)
      - Port & Starboard sidewalls attached cleanly to the tallest dome crest panel (0 overlap!)
    """
    # 7 profile stations along spine from front skirt up over dome to rear duckbill tip:
    # (t_y in [0..1], z_norm_top in [0..1])
    y_len = y_aft - y_fwd
    h_pan = z_dome - z_bot
    spine_knots = [
        (0.00, 0.25),   # 0: front nose tip
        (0.08, 0.68),   # 1: front dome rise
        (0.24, 0.96),   # 2: dome crest front
        (0.42, 0.99),   # 3: dome crest aft (flattest panel -> attach sidewalls here!)
        (0.64, 0.66),   # 4: concave drop
        (0.84, 0.42),   # 5: duckbill upper slope
        (1.00, 0.24),   # 6: duckbill rear tip
    ]
    # Also bottom skirt points on sidewalls (open underside slot for tire):
    skirt_pts_yz = [
        (y_fwd + 0.00 * y_len, z_bot + 0.25 * h_pan),  # matches 0
        (y_fwd + 0.08 * y_len, z_bot + 0.03 * h_pan),
        (y_fwd + 0.26 * y_len, z_bot),
        (y_fwd + 0.56 * y_len, z_bot),
        (y_fwd + 0.80 * y_len, z_bot + 0.04 * h_pan),
        (y_fwd + 1.00 * y_len, z_bot + 0.24 * h_pan),  # matches 6
    ]

    # Build Spine Strip: Left edge (0..6), Right edge (7..13) with slight width taper at nose/tail
    verts = []
    def spine_hw(idx):
        return half_w * (0.45 if idx in (0, 6) else 0.72 if idx in (1, 5) else 0.88)

    for idx, (ty, tz) in enumerate(spine_knots):
        verts.append(Vector((cx + spine_hw(idx), y_fwd + ty * y_len, z_bot + tz * h_pan)))
    for idx, (ty, tz) in enumerate(spine_knots):
        verts.append(Vector((cx - spine_hw(idx), y_fwd + ty * y_len, z_bot + tz * h_pan)))

    tris = []
    adj = set()
    for i in range(6):
        a, b = i, i + 1
        c, d = 7 + i, 7 + i + 1
        tris.append((a, b, d))
        tris.append((a, d, c))
        adj.add((min(a, d), max(a, d)))
        if i > 0:
            adj.add((min(a, c), max(a, c)))
    adj.add((6, 13))

    # Port (+X) Sidewall attached ONLY across dome crest edge (2, 3)!
    # Outer skirt verts for Port: 14..19 (matching skirt_pts_yz at x = cx + half_w)
    # Plus Port sidewall top vertices matching spine 0,1,4,5,6 at exact sidewall flare (keep 2, 3 shared!)
    port_skirt_start = len(verts)  # 14..19
    skirt_hw_scales = [0.45, 0.84, 0.95, 0.95, 0.80, 0.45]
    for (sy, sz), sw_sc in zip(skirt_pts_yz, skirt_hw_scales):
        verts.append(Vector((cx + half_w * sw_sc, sy, sz)))
    # Top verts for Port wall (copies of 0, 1, 4, 5, 6 so sidewall folds cleanly around spine!)
    p_top = {}
    for k in (0, 1, 4, 5, 6):
        p_top[k] = len(verts)
        verts.append(verts[k].copy())
    p_top[2] = 2
    p_top[3] = 3

    # Triangulate Port sidewall cleanly (crest panel 2->3 connects down to skirt 16->17, etc.)
    # Skirt mapping:
    #   s0(14) <-> t0
    #   s1(15) <-> t1
    #   s2(16) <-> t2
    #   s3(17) <-> t3, t4
    #   s4(18) <-> t5
    #   s5(19) <-> t6
    p_quads = [
        (p_top[2], p_top[3], port_skirt_start + 3, port_skirt_start + 2),  # Crest quad (root of sidewall!)
        (p_top[1], p_top[2], port_skirt_start + 2, port_skirt_start + 1),
        (p_top[0], p_top[1], port_skirt_start + 1, port_skirt_start + 0),
        (p_top[3], p_top[4], port_skirt_start + 4, port_skirt_start + 3),
        (p_top[4], p_top[5], port_skirt_start + 4, port_skirt_start + 4),  # tri!
        (p_top[5], p_top[6], port_skirt_start + 5, port_skirt_start + 4),
    ]
    # Add Port sidewall tris cleanly
    # Attach via edge (2, 3) ONLY
    adj.add((2, 3))
    # Crest quad
    tris.append((p_top[2], port_skirt_start + 2, port_skirt_start + 3))
    tris.append((p_top[2], port_skirt_start + 3, p_top[3]))
    adj.add((min(p_top[2], port_skirt_start + 3), max(p_top[2], port_skirt_start + 3)))
    adj.add((min(p_top[2], port_skirt_start + 2), max(p_top[2], port_skirt_start + 2)))
    adj.add((min(p_top[3], port_skirt_start + 3), max(p_top[3], port_skirt_start + 3)))
    # Front of crest
    tris.append((p_top[1], port_skirt_start + 1, port_skirt_start + 2))
    tris.append((p_top[1], port_skirt_start + 2, p_top[2]))
    adj.add((min(p_top[1], port_skirt_start + 2), max(p_top[1], port_skirt_start + 2)))
    adj.add((min(p_top[1], port_skirt_start + 1), max(p_top[1], port_skirt_start + 1)))
    tris.append((p_top[0], port_skirt_start + 0, port_skirt_start + 1))
    tris.append((p_top[0], port_skirt_start + 1, p_top[1]))
    adj.add((min(p_top[0], port_skirt_start + 1), max(p_top[0], port_skirt_start + 1)))
    # Aft of crest
    tris.append((p_top[3], port_skirt_start + 3, port_skirt_start + 4))
    tris.append((p_top[3], port_skirt_start + 4, p_top[4]))
    adj.add((min(p_top[3], port_skirt_start + 4), max(p_top[3], port_skirt_start + 4)))
    adj.add((min(p_top[4], port_skirt_start + 4), max(p_top[4], port_skirt_start + 4)))
    tris.append((p_top[4], port_skirt_start + 4, p_top[5]))
    adj.add((min(p_top[5], port_skirt_start + 4), max(p_top[5], port_skirt_start + 4)))
    tris.append((p_top[5], port_skirt_start + 4, port_skirt_start + 5))
    tris.append((p_top[5], port_skirt_start + 5, p_top[6]))
    adj.add((min(p_top[5], port_skirt_start + 5), max(p_top[5], port_skirt_start + 5)))

    # Starboard (-X) Sidewall attached ONLY across dome crest edge (9, 10)!
    stbd_skirt_start = len(verts)
    for (sy, sz), sw_sc in zip(skirt_pts_yz, skirt_hw_scales):
        verts.append(Vector((cx - half_w * sw_sc, sy, sz)))
    s_top = {}
    for k in (0, 1, 4, 5, 6):
        s_top[k] = len(verts)
        verts.append(verts[7 + k].copy())
    s_top[2] = 7 + 2
    s_top[3] = 7 + 3

    adj.add((9, 10))
    # Mirror winding for Starboard (-X)
    tris.append((s_top[2], stbd_skirt_start + 3, stbd_skirt_start + 2))
    tris.append((s_top[2], s_top[3], stbd_skirt_start + 3))
    adj.add((min(s_top[2], stbd_skirt_start + 3), max(s_top[2], stbd_skirt_start + 3)))
    adj.add((min(s_top[2], stbd_skirt_start + 2), max(s_top[2], stbd_skirt_start + 2)))
    adj.add((min(s_top[3], stbd_skirt_start + 3), max(s_top[3], stbd_skirt_start + 3)))

    tris.append((s_top[1], stbd_skirt_start + 2, stbd_skirt_start + 1))
    tris.append((s_top[1], s_top[2], stbd_skirt_start + 2))
    adj.add((min(s_top[1], stbd_skirt_start + 2), max(s_top[1], stbd_skirt_start + 2)))
    adj.add((min(s_top[1], stbd_skirt_start + 1), max(s_top[1], stbd_skirt_start + 1)))
    tris.append((s_top[0], stbd_skirt_start + 1, stbd_skirt_start + 0))
    tris.append((s_top[0], s_top[1], stbd_skirt_start + 1))
    adj.add((min(s_top[0], stbd_skirt_start + 1), max(s_top[0], stbd_skirt_start + 1)))

    tris.append((s_top[3], stbd_skirt_start + 4, stbd_skirt_start + 3))
    tris.append((s_top[3], s_top[4], stbd_skirt_start + 4))
    adj.add((min(s_top[3], stbd_skirt_start + 4), max(s_top[3], stbd_skirt_start + 4)))
    adj.add((min(s_top[4], stbd_skirt_start + 4), max(s_top[4], stbd_skirt_start + 4)))
    tris.append((s_top[4], s_top[5], stbd_skirt_start + 4))
    adj.add((min(s_top[5], stbd_skirt_start + 4), max(s_top[5], stbd_skirt_start + 4)))
    tris.append((s_top[5], stbd_skirt_start + 5, stbd_skirt_start + 4))
    tris.append((s_top[5], s_top[6], stbd_skirt_start + 5))
    adj.add((min(s_top[5], stbd_skirt_start + 5), max(s_top[5], stbd_skirt_start + 5)))

    folds = [((2, 3), "mountain"), ((9, 10), "mountain")]
    # Glue tabs along front & aft spine edges (skip (1,2),(3,4),(8,9),(10,11) adjacent to sidewall hinge!)
    tabs = [
        {"edge": (0, 1), "depth": 2.0, "target": "側壁", "bevel": 32.0},
        {"edge": (4, 5), "depth": 2.0, "target": "側壁", "bevel": 32.0},
        {"edge": (5, 6), "depth": 1.8, "target": "側壁", "bevel": 32.0},
        {"edge": (7, 8), "depth": 2.0, "target": "側壁", "bevel": 32.0},
        {"edge": (11, 12), "depth": 2.0, "target": "側壁", "bevel": 32.0},
        {"edge": (12, 13), "depth": 1.8, "target": "側壁", "bevel": 32.0},
    ]

    return build_part_record(
        pid, title, 4, 7,
        verts, tris,
        fold_edges=folds,
        tabs=tabs,
        root_tri=4,
        root_align="y",
        adj_edges=adj,
        art_mode="3d_wheelpant",
        extra_meta={"wp_cx": cx, "wp_yf": y_fwd, "wp_ya": y_aft, "wp_zb": z_bot, "wp_zd": z_dome},
        manual_offset=m_off,
    )


def _build_drum_tire_parts(pid_prefix, title, cx, cy, radius, width, is_nose, m_off):
    """Build 1 rolled drum tread strip + 2 circular hub discs touching Z = 0.000."""
    parts = []
    cz = radius  # Touches Z = 0.000 exactly!
    n_seg = 16
    hw = 0.5 * width
    # 1. Tread strip (pid_prefix): 16-segment cylinder unwrapped flat
    verts_tr = []
    for k in range(n_seg + 1):
        ang = 2.0 * math.pi * k / n_seg
        verts_tr.append(Vector((cx - hw, cy + radius * math.cos(ang), cz + radius * math.sin(ang))))
    for k in range(n_seg + 1):
        ang = 2.0 * math.pi * k / n_seg
        verts_tr.append(Vector((cx + hw, cy + radius * math.cos(ang), cz + radius * math.sin(ang))))
    tris_tr = []
    adj_tr = set()
    for k in range(n_seg):
        a, b = k, k + 1
        c, d = (n_seg + 1) + k, (n_seg + 1) + k + 1
        tris_tr.append((a, b, d))
        tris_tr.append((a, d, c))
        adj_tr.add((min(a, d), max(a, d)))
        if k > 0:
            adj_tr.add((min(a, c), max(a, c)))
    tabs_tr = [{"edge": (0, n_seg + 1), "depth": 3.0, "target": "輪継目", "bevel": 22.0, "clip": False}]
    for k in range(0, n_seg, 2):
        tabs_tr.append({"edge": (k, k + 1), "depth": 2.2, "target": "側面", "bevel": 30.0})
        tabs_tr.append({"edge": (n_seg + 1 + k, n_seg + 2 + k), "depth": 2.2, "target": "側面", "bevel": 30.0})
    parts.append(build_part_record(
        pid_prefix, f"{title} トレッド", 4, 7,
        verts_tr, tris_tr,
        tabs=tabs_tr,
        root_tri=0,
        root_align="x",
        adj_edges=adj_tr,
        art_mode="flat_tire_tread",
        flat_color=(36, 38, 42),
        manual_offset=m_off,
    ))

    # 2. Left & Right Wheel Discs (pid_prefix + "-D1", "-D2" -> shown together cleanly)
    for d_idx, (sx, dtag) in enumerate(((1.0, "L"), (-1.0, "R")), 1):
        verts_d = [Vector((cx + sx * hw, cy, cz))]
        for k in range(n_seg):
            ang = 2.0 * math.pi * k / n_seg
            verts_d.append(Vector((cx + sx * hw, cy + radius * math.cos(ang), cz + radius * math.sin(ang))))
        tris_d = []
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            if sx > 0:
                tris_d.append((0, k + 1, kn + 1))
            else:
                tris_d.append((0, kn + 1, k + 1))
        parts.append(build_part_record(
            f"{pid_prefix}-{dtag}", f"{title} 側面({dtag})", 4, 7,
            verts_d, tris_d,
            art_mode="flat_wheel_disc",
            flat_color=(36, 38, 42),
            extra_meta={"is_nose": is_nose, "radius": radius, "hub_r": radius * 0.50},
            manual_offset=m_off,
        ))
    return parts


def _build_triangular_strut(pid, title, p_top, p_bot, w_top, w_bot, target_top, target_bot, m_off):
    """Rigid 3-sided triangular-prism landing gear strut with mounting tabs at both ends."""
    axis = (p_bot - p_top).normalized()
    ref = Vector((0.0, 1.0, 0.0)) if abs(axis.y) < 0.8 else Vector((1.0, 0.0, 0.0))
    u = axis.cross(ref).normalized()
    v = axis.cross(u).normalized()
    # 3 vertices at top (0, 1, 2, 3=0) and bottom (4, 5, 6, 7=4)
    angles = [0.0, 2 * math.pi / 3, 4 * math.pi / 3, 0.0]
    verts = []
    for ang in angles:
        verts.append(p_top + (u * math.cos(ang) + v * math.sin(ang)) * w_top)
    for ang in angles:
        verts.append(p_bot + (u * math.cos(ang) + v * math.sin(ang)) * w_bot)
    tris = []
    adj = set()
    for k in range(3):
        a, b = k, k + 1
        c, d = 4 + k, 4 + k + 1
        tris.append((a, b, d))
        tris.append((a, d, c))
        adj.add((min(a, d), max(a, d)))
        if k > 0:
            adj.add((min(a, c), max(a, c)))
    folds = [((1, 5), "mountain"), ((2, 6), "mountain")]
    tabs = [
        {"edge": (0, 4), "depth": 3.0, "target": "支柱継目", "bevel": 18.0, "clip": False},
        {"edge": (0, 1), "depth": 3.5, "target": target_top, "bevel": 25.0},
        {"edge": (1, 2), "depth": 3.5, "target": target_top, "bevel": 25.0},
        {"edge": (4, 5), "depth": 3.5, "target": target_bot, "bevel": 25.0},
        {"edge": (5, 6), "depth": 3.5, "target": target_bot, "bevel": 25.0},
    ]
    return build_part_record(
        pid, title, 4, 7,
        verts, tris,
        fold_edges=folds,
        tabs=tabs,
        root_tri=0,
        root_align="y",
        adj_edges=adj,
        art_mode="flat_white",
        flat_color=(250, 250, 252),
        manual_offset=m_off,
    )


def build_gear_parts():
    parts = []
    # Nose Gear
    parts.append(_build_wheel_pant_part("G1", "前脚ホイールパンツ", 0.0, -68.0, -43.0, 3.2, 13.5, 4.2, (0.0, -14.0, -14.0)))
    parts.extend(_build_drum_tire_parts("G2", "前脚タイヤ", 0.0, -58.0, 5.5, 4.4, True, (0.0, -14.0, -24.0)))
    parts.append(_build_triangular_strut(
        "G3", "前脚ストラット",
        Vector((0.0, -44.0, 21.8)), Vector((0.0, -56.5, 13.0)),
        2.1, 1.7, "F2底", "G1上", (0.0, -10.0, -8.0)
    ))

    # Main Gear Left (+X) & Right (-X)
    for side, tag, cx_p, m_off in (
        (1.0, "L", 44.0, (16.0, 0.0, -14.0)),
        (-1.0, "R", -44.0, (-16.0, 0.0, -14.0)),
    ):
        parts.append(_build_wheel_pant_part(
            f"G4-{tag}", f"主脚ホイールパンツ({'左' if side > 0 else '右'})",
            cx_p, -22.0, 8.0, 3.6, 15.5, 5.0, m_off
        ))
        parts.extend(_build_drum_tire_parts(
            f"G5-{tag}", f"主脚タイヤ({'左' if side > 0 else '右'})",
            cx_p, -8.0, 6.5, 5.4, False, (m_off[0], m_off[1], m_off[2] - 10.0)
        ))
        parts.append(_build_triangular_strut(
            f"G6-{tag}", f"主脚ストラット({'左' if side > 0 else '右'})",
            Vector((side * 32.0, -11.0, 23.6)), Vector((cx_p, -9.5, 14.8)),
            2.6, 2.0, f"W1-{tag}下面", f"G4-{tag}上", (m_off[0] * 0.7, 0.0, -7.0)
        ))
    return parts


# ---------------------------------------------------------------------------
# 4F. OPTIONAL DETAILS (D1-L/R, D2, D3)
# ---------------------------------------------------------------------------

def build_optional_details():
    parts = []
    # D1-L / D1-R: 2-ply fold-over boarding step
    for side, tag in ((1.0, "L"), (-1.0, "R")):
        verts = [
            Vector((side * 22.0, 10.0, 20.5)),
            Vector((side * 22.0, 14.0, 20.5)),
            Vector((side * 27.5, 13.0, 13.0)),
            Vector((side * 27.5, 16.5, 13.0)),
            Vector((side * 22.0, 10.0, 20.2)),
            Vector((side * 22.0, 14.0, 20.2)),
        ]
        tris = [(0, 1, 3), (0, 3, 2), (2, 3, 5), (2, 5, 4)]
        adj = {(0, 3), (2, 3), (2, 5)}
        tabs = [{"edge": (0, 1), "depth": 2.5, "target": "胴体下", "bevel": 24.0}]
        parts.append(build_part_record(
            f"D1-{tag}", f"乗降ステップ({'左' if side > 0 else '右'}) [任意]", 4, 8,
            verts, tris,
            fold_edges=[((2, 3), "mountain")],
            tabs=tabs,
            root_tri=0, root_align="x", adj_edges=adj,
            art_mode="flat_white", flat_color=(250, 250, 252),
            manual_offset=(side * 12.0, 6.0, -6.0), is_optional=True
        ))

    # D2: Roof COM/GPS Antenna (2-ply swept white fin on F4/F5 roof)
    z_r = fuselage_point(0.0, 0.0).z - 0.5
    verts_d2 = [
        Vector((0.15, -3.0, z_r)),
        Vector((0.15, 2.5, z_r)),
        Vector((0.0, 8.5, z_r + 10.5)),
        Vector((0.0, 6.0, z_r + 10.5)),
        Vector((-0.15, -3.0, z_r)),
        Vector((-0.15, 2.5, z_r)),
    ]
    tris_d2 = [(0, 1, 2), (0, 2, 3), (3, 2, 5), (3, 5, 4)]
    adj_d2 = {(0, 2), (2, 3), (3, 5)}
    parts.append(build_part_record(
        "D2", "屋根 COMアンテナ [任意]", 4, 8,
        verts_d2, tris_d2,
        fold_edges=[((2, 3), "mountain")],
        tabs=[{"edge": (0, 1), "depth": 2.4, "target": "F4上", "bevel": 25.0},
              {"edge": (4, 5), "depth": 2.4, "target": "F4上", "bevel": 25.0}],
        root_tri=0, root_align="y", adj_edges=adj_d2,
        art_mode="flat_white", flat_color=(250, 250, 252),
        manual_offset=(0.0, 0.0, 16.0), is_optional=True
    ))

    # D3: Belly COM2 Blade Antenna (2-ply under F5)
    z_b = fuselage_point(14.0, math.pi).z + 0.5
    verts_d3 = [
        Vector((0.15, 11.0, z_b)),
        Vector((0.15, 16.0, z_b)),
        Vector((0.0, 19.0, z_b - 6.5)),
        Vector((0.0, 14.5, z_b - 6.5)),
        Vector((-0.15, 11.0, z_b)),
        Vector((-0.15, 16.0, z_b)),
    ]
    tris_d3 = [(0, 2, 1), (0, 3, 2), (3, 5, 2), (3, 4, 5)]
    adj_d3 = {(0, 2), (2, 3), (3, 5)}
    parts.append(build_part_record(
        "D3", "胴体下面ブレードアンテナ [任意]", 4, 8,
        verts_d3, tris_d3,
        fold_edges=[((2, 3), "mountain")],
        tabs=[{"edge": (0, 1), "depth": 2.4, "target": "F5底", "bevel": 25.0},
              {"edge": (4, 5), "depth": 2.4, "target": "F5底", "bevel": 25.0}],
        root_tri=0, root_align="y", adj_edges=adj_d3,
        art_mode="flat_white", flat_color=(250, 250, 252),
        manual_offset=(0.0, 8.0, -12.0), is_optional=True
    ))

    return parts


# ---------------------------------------------------------------------------
# 5. 300 DPI LIVERY, WINDOWS, RASTERIZED VECTOR TEXT & CATC EMBLEM
# ---------------------------------------------------------------------------

def _rasterize_font_triangles(text_str, size_mm, space_char=1.03, x_condense=0.78):
    """Use Blender FONT object to extract exact triangulated glyph 2D coords centered at (0,0)."""
    font_path = r"C:\Windows\Fonts\arialbd.ttf"
    cd = bpy.data.curves.new(name="__TmpFontCurve", type='FONT')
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
    eval_obj = obj.evaluated_get(depsgraph)
    mesh = bpy.data.meshes.new_from_object(eval_obj)
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.curves.remove(cd)

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    tris_2d = []
    for f in bm.faces:
        if len(f.verts) == 3:
            pts = [(v.co.x * x_condense, v.co.y) for v in f.verts]
            tris_2d.append(pts)
    bm.free()
    bpy.data.meshes.remove(mesh)
    return tris_2d


def _rasterize_tris_to_mask(tris_2d, u_grid, v_grid):
    """Vectorized rasterizer of 2D triangles onto arbitrary 2D coordinate grids (H, W)."""
    mask = np.zeros(u_grid.shape, dtype=bool)
    for (x0, y0), (x1, y1), (x2, y2) in tris_2d:
        xmin, xmax = min(x0, x1, x2), max(x0, x1, x2)
        ymin, ymax = min(y0, y1, y2), max(y0, y1, y2)
        bb = (u_grid >= xmin) & (u_grid <= xmax) & (v_grid >= ymin) & (v_grid <= ymax)
        if not np.any(bb):
            continue
        u = u_grid[bb]
        v = v_grid[bb]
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
        p_prev = Vector(corners[(i - 1) % n])
        p_curr = Vector(corners[i])
        p_next = Vector(corners[(i + 1) % n])
        r = radii[i]
        d1 = p_prev - p_curr
        d2 = p_next - p_curr
        l1, l2 = d1.length, d2.length
        u1, u2 = d1 / l1, d2 / l2
        ang = math.acos(max(-0.999, min(0.999, u1.dot(u2))))
        tan_h = math.tan(0.5 * ang)
        dist = min(r / tan_h, 0.42 * min(l1, l2))
        r_eff = dist * tan_h
        t1 = p_curr + u1 * dist
        t2 = p_curr + u2 * dist
        center = p_curr + (u1 + u2).normalized() * math.hypot(dist, r_eff)
        a1 = math.atan2(t1.y - center.y, t1.x - center.x)
        a2 = math.atan2(t2.y - center.y, t2.x - center.x)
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
    """Exact signed distance to a closed 2D polygon (+ inside, - outside) on arrays."""
    poly = np.asarray(pts_poly, dtype=np.float32)
    n = len(poly)
    # Ray casting parity for inside/outside
    inside = np.zeros(u_arr.shape, dtype=bool)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i, 0], poly[i, 1]
        xj, yj = poly[j, 0], poly[j, 1]
        cond = ((yi > v_arr) != (yj > v_arr)) & (
            u_arr < (xj - xi) * (v_arr - yi) / (yj - yi + 1e-12) + xi
        )
        inside ^= cond
        j = i

    # Minimum Euclidean distance to polygon edges
    min_d2 = np.full(u_arr.shape, 1e9, dtype=np.float32)
    for i in range(n):
        ax, ay = poly[i, 0], poly[i, 1]
        bx, by = poly[(i + 1) % n, 0], poly[(i + 1) % n, 1]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy + 1e-12
        t = np.clip(((u_arr - ax) * dx + (v_arr - ay) * dy) / l2, 0.0, 1.0)
        px = ax + t * dx
        py = ay + t * dy
        d2 = (u_arr - px) ** 2 + (v_arr - py) ** 2
        min_d2 = np.minimum(min_d2, d2)
    dist = np.sqrt(min_d2)
    return np.where(inside, dist, -dist)


class LiveryOracle:
    """Analytic 3D -> RGB evaluator for the deformed Cirrus SR22 (JA71MA - CATC)."""

    def __init__(self):
        # Print-vivid CATC palette (deep vermilion red stays rich under sunlight/AgX and print)
        self.col_red = np.array([182.0, 18.0, 14.0], dtype=np.float32)
        self.col_white = np.array([250.0, 250.0, 252.0], dtype=np.float32)
        self.col_black = np.array([22.0, 24.0, 28.0], dtype=np.float32)
        self.col_charcoal = np.array([76.0, 82.0, 92.0], dtype=np.float32)
        self.col_intake = np.array([24.0, 26.0, 30.0], dtype=np.float32)
        self.col_nav_red = np.array([220.0, 32.0, 28.0], dtype=np.float32)
        self.col_nav_green = np.array([28.0, 175.0, 72.0], dtype=np.float32)

        # Red/white dividing curve knots (y_mm -> z_mm) matching CATC side profile
        self.div_y = np.array([-74.0, -60.0, -45.0, -30.0, -15.0, 0.0, 14.0, 26.0, 42.0, 58.0, 72.0, 90.0])
        self.div_z = np.array([39.5,  38.2,  36.8,  36.0,  36.0,  37.8, 41.2, 44.8, 43.2, 41.8, 41.2, 41.0])
        yd = np.linspace(-74.0, 90.0, 512)
        zr = np.interp(yd, self.div_y, self.div_z)
        ker = np.hanning(25)
        ker /= ker.sum()
        self.y_dense = yd
        self.z_dense = np.convolve(np.pad(zr, 12, mode='edge'), ker, mode='valid')

        # Window polygons in (Y, Z) mm
        self.win_ws = _rounded_poly_2d(
            [(-40.5, 53.0), (-40.5, 58.0), (-30.0, 67.5), (-20.0, 72.5), (-18.5, 65.5), (-26.5, 48.0), (-34.5, 49.5)],
            [1.0, 1.0, 1.5, 0.8, 1.8, 1.8, 1.8]
        )
        self.win_door = _rounded_poly_2d(
            [(-23.0, 47.8), (-16.8, 66.2), (-9.0, 66.8), (-0.5, 65.2), (-4.0, 47.8)],
            [1.6, 1.8, 1.4, 1.6, 1.6]
        )
        self.win_rear = _rounded_poly_2d(
            [(1.2, 47.8), (4.0, 64.5), (11.5, 61.8), (18.5, 56.8), (21.5, 52.0), (15.5, 48.6), (8.0, 47.9)],
            [1.4, 1.5, 3.8, 3.8, 2.0, 3.8, 3.0]
        )

        # Rasterized glyph meshes
        print("Rasterizing vector fonts for JA71MA & 71...", flush=True)
        self.glyphs_ja71ma_fus = _rasterize_font_triangles("JA71MA", 15.0, space_char=1.03, x_condense=0.78)
        self.glyphs_71_nose = _rasterize_font_triangles("71", 7.2, space_char=1.03, x_condense=0.82)
        self.glyphs_71_tail = _rasterize_font_triangles("71", 7.2, space_char=1.02, x_condense=0.80)
        self.glyphs_ja71ma_wing = _rasterize_font_triangles("JA71MA", 15.0, space_char=1.04, x_condense=0.78)

        # CATC winged emblem PNG
        emb_path = os.path.join(ORIG_TEX_DIR, "catc_tail_emblem.png")
        self.emblem_rgba = load_png_via_blender(emb_path)  # (H, W, 4), float32 0..1

    def eval_livery_3d(self, part_id, X, Y, Z):
        """Evaluate RGB uint8/float32 array of shape (..., 3) at 3D coords (X, Y, Z) in mm."""
        shape = X.shape
        rgb = np.broadcast_to(self.col_white, shape + (3,)).copy()

        # 1. Fuselage + Tail Fin Two-Tone & S-Curve + Windows + Markings
        if part_id.startswith("F") or part_id == "T1":
            z_edge = np.interp(Y, self.y_dense, self.z_dense)
            dz = Z - z_edge
            aa = 0.14

            def smask(val, edge):
                t = np.clip((val - edge) / aa + 0.5, 0.0, 1.0)
                return t * t * (3.0 - 2.0 * t)

            w_blk = 0.72 + 1.15 * np.exp(-((Y - 8.0) / 14.0) ** 2)
            t_sw = np.clip((Y - (-12.0)) / (36.0 - (-12.0)), 0.0, 1.0)
            env_sw = np.maximum(0.0, np.sin(np.pi * t_sw)) ** 1.25
            dz_sw_top = -1.05 - w_blk - 1.1 * env_sw
            dz_sw_bot = dz_sw_top - 0.70 * env_sw

            m_red = smask(dz, 0.0)
            m_red_hair = smask(dz, -0.70) * (1.0 - smask(dz, -0.35))
            m_blk = smask(dz, -1.05 - w_blk) * (1.0 - smask(dz, -1.05))
            m_char = smask(dz, dz_sw_bot) * (1.0 - smask(dz, dz_sw_top)) * (env_sw > 0.03)

            rgb = rgb * (1.0 - m_red[..., None]) + self.col_red * m_red[..., None]
            rgb = rgb * (1.0 - m_red_hair[..., None]) + self.col_red * m_red_hair[..., None]
            rgb = rgb * (1.0 - m_blk[..., None]) + self.col_black * m_blk[..., None]
            rgb = rgb * (1.0 - m_char[..., None]) + self.col_charcoal * m_char[..., None]

            # Subtle firewall, cowling split, gullwing door shutlines, CAPS hatch
            if part_id in ("F1", "F2", "F3", "F4", "F5", "F6"):
                # Firewall seam Y = -36 (subtle)
                fw = (np.abs(Y - (-36.0)) < 0.18) & (Z > 20.0) & (Z < 57.0)
                rgb[fw] *= 0.88
                # Cowling horizontal split line Z = 41.2
                cs = (np.abs(Z - 41.2) < 0.16) & (Y > -70.0) & (Y < -36.0)
                rgb[cs] *= 0.88
                # Door seams at Y = -24, Y = -4, Z_bot = 31.5
                ds1 = ((np.abs(Y - (-24.0)) < 0.18) | (np.abs(Y - (-4.0)) < 0.18)) & (Z > 31.5) & (Z < 66.0) & (np.abs(X) > 7.0)
                ds2 = (np.abs(Z - 31.5) < 0.18) & (Y > -24.0) & (Y < -4.0) & (np.abs(X) > 7.0)
                rgb[ds1 | ds2] *= 0.85

            # Port (+X) side ONLY subtle baggage door seam on F5/F6 (Y = 12..28, Z = 28..42)
            if part_id in ("F5", "F6"):
                b1 = ((np.abs(Y - 12.0) < 0.16) | (np.abs(Y - 27.5) < 0.16)) & (Z > 28.0) & (Z < 42.0) & (X > 6.0)
                b2 = ((np.abs(Z - 28.0) < 0.16) | (np.abs(Z - 42.0) < 0.16)) & (Y > 12.0) & (Y < 27.5) & (X > 6.0)
                rgb[b1 | b2] *= 0.86
                # CAPS parachute hatch panel outline on dorsal roof of F6 (Y = 25..36, |X| < 5.5)
                c1 = ((np.abs(Y - 25.0) < 0.16) | (np.abs(Y - 35.5) < 0.16)) & (np.abs(X) < 5.5) & (Z > 54.0)
                c2 = (np.abs(np.abs(X) - 5.5) < 0.16) & (Y > 25.0) & (Y < 35.5) & (Z > 54.0)
                rgb[c1 | c2] *= 0.84

            # Twin nostrils & chin landing scoop on F0 / F1
            if part_id in ("F0", "F1"):
                # Twin cooling nostrils 100% clear outboard of R=9.4 spinner rim!
                for side_n in (-1.0, 1.0):
                    d_nos = ((X - side_n * 11.8) / 1.85) ** 2 + ((Z - 43.2) / 1.45) ** 2
                    m_in = (d_nos <= 1.0) & (Y < -63.0)
                    m_rim = (d_nos > 1.0) & (d_nos <= 1.28) & (Y < -63.0)
                    rgb[m_in] = self.col_intake
                    rgb[m_rim] = self.col_charcoal
                # Chin scoop under spinner (|X| < 3.0, Z = 31.5..34.4, Y < -62)
                m_chin = (np.abs(X) < 3.0) & (Z > 31.5) & (Z < 34.4) & (Y < -62.0)
                rgb[m_chin] = self.col_intake
                m_lamp = (X ** 2 + (Z - 32.9) ** 2) <= 0.90 ** 2
                rgb[m_lamp & (Y < -63.0)] = np.array([235.0, 240.0, 248.0])

            # Painted Windows with Glossy Sky Sheen & Black Ceramic Borders on F3, F4, F5
            if part_id in ("F3", "F4", "F5"):
                # Windshield spans X across front (|X| < 20.5)
                d_ws = _point_in_poly_dist(self.win_ws, Y, Z)
                # Restrict windshield to upper front hemisphere (avoid wrapping onto belly)
                ws_zone = (Z > 48.0) & (Y > -42.0) & (Y < -17.0)
                d_ws = np.where(ws_zone, d_ws, -10.0)

                # Door & rear windows on side flanks (|X| > 9.5 mm)
                side_zone = np.abs(X) > 9.2
                d_dr = np.where(side_zone, _point_in_poly_dist(self.win_door, Y, Z), -10.0)
                d_rr = np.where(side_zone, _point_in_poly_dist(self.win_rear, Y, Z), -10.0)

                d_win = np.maximum(d_ws, np.maximum(d_dr, d_rr))
                # Glass shading: stylized blue-slate gradient + diagonal reflection streak
                grad_t = np.clip((Z - 48.0) / 24.0, 0.0, 1.0)
                glass_base = (1.0 - grad_t[..., None]) * np.array([86.0, 118.0, 146.0]) + grad_t[..., None] * np.array([44.0, 64.0, 88.0])
                sheen = np.exp(-(((Y + 18.0) * 0.55 + (Z - 58.0) * 0.85 - 2.0) / 3.2) ** 2) * 0.35
                sheen += np.exp(-(((Y + 18.0) * 0.55 + (Z - 58.0) * 0.85 + 7.0) / 1.4) ** 2) * 0.22
                glass_col = np.clip(glass_base + sheen[..., None] * 110.0, 0, 255)

                m_glass = smask(d_win, 0.0)
                m_frame = smask(d_win, -0.95) * (1.0 - m_glass)
                rgb = rgb * (1.0 - m_glass[..., None]) + glass_col * m_glass[..., None]
                rgb = rgb * (1.0 - m_frame[..., None]) + self.col_black * m_frame[..., None]

                # Chrome door handle oval on F4 below door window
                m_dh = (np.abs(X) > 16.0) & (((Y - (-6.5)) / 1.6) ** 2 + ((Z - 44.5) / 0.55) ** 2 <= 1.0)
                rgb[m_dh] = np.array([185.0, 190.0, 198.0])

            # Non-mirrored Markings: "71" on F2, "JA71MA" on F6/F7, "71" & CATC Emblem on T1!
            if part_id in ("F1", "F2"):
                for side_s in (1.0, -1.0):
                    # Port (+X): u = +Y - y_c; Starboard (-X): u = -(Y - y_c)
                    side_m = (X > 12.0) if side_s > 0 else (X < -12.0)
                    u_loc = side_s * (Y - (-47.0))
                    v_loc = Z - 30.8
                    g_m = side_m & _rasterize_tris_to_mask(self.glyphs_71_nose, u_loc, v_loc)
                    rgb[g_m] = self.col_black

            if part_id in ("F5", "F6", "F7"):
                for side_s in (1.0, -1.0):
                    side_m = (X > 5.0) if side_s > 0 else (X < -5.0)
                    u_loc = side_s * (Y - 48.0)
                    v_loc = Z - 36.2
                    g_m = side_m & _rasterize_tris_to_mask(self.glyphs_ja71ma_fus, u_loc, v_loc)
                    rgb[g_m] = self.col_black

            if part_id == "T1":
                for side_s in (1.0, -1.0):
                    side_m = (X > 0.0) if side_s > 0 else (X < 0.0)
                    # White "71" near top of vertical stabilizer (Y=78.5, Z=84.5)
                    u_71 = side_s * (Y - 78.2)
                    v_71 = Z - 84.5
                    g_71 = side_m & _rasterize_tris_to_mask(self.glyphs_71_tail, u_71, v_71)
                    rgb[g_71] = self.col_white

                    # CATC winged emblem at Y=72.5, Z=72.0 (width 15 mm, height 6.0 mm)
                    u_emb = side_s * (Y - 72.8) / 15.0 + 0.5
                    v_emb = 0.5 - (Z - 72.0) / 6.0
                    in_e = side_m & (u_emb >= 0.0) & (u_emb < 1.0) & (v_emb >= 0.0) & (v_emb < 1.0)
                    if np.any(in_e):
                        eh, ew, _ = self.emblem_rgba.shape
                        px_e = np.clip((u_emb[in_e] * (ew - 1)).astype(np.int32), 0, ew - 1)
                        py_e = np.clip((v_emb[in_e] * (eh - 1)).astype(np.int32), 0, eh - 1)
                        samp = self.emblem_rgba[py_e, px_e]
                        alp = samp[:, 3:4]
                        rgb[in_e] = rgb[in_e] * (1.0 - alp) + (samp[:, :3] * 255.0) * alp

                # Rudder hinge panel line & trim tab outline on T1
                rh = (np.abs(Y - (71.5 + (Z - 41.0) * 0.16)) < 0.18) & (Z > 40.0) & (Z < 87.5)
                rgb[rh] *= 0.80

        # 2. Main Wings (W1-L, W1-R): White + Wing-Walk Pad + Gear Mount Oval + Wing Registrations!
        elif part_id in ("W1-L", "W1-R"):
            is_port = (part_id == "W1-L")
            ax = np.abs(X)
            # Wing-walk dark grip pad on upper root (|X| = 22..33, Y = -12..-1, Z > 26.5)
            ww = (ax > 22.0) & (ax < 33.5) & (Y > -12.0) & (Y < -0.5) & (Z > 26.5)
            rgb[ww] = np.array([42.0, 44.0, 48.0])
            # Flap & Aileron crisp panel lines
            p_fl = (np.abs(Y - (lerp(1.0, -3.5, (ax - 20.0) / 74.0))) < 0.20) & (ax > 23.0) & (ax < 92.0)
            rgb[p_fl] *= 0.78
            # Chrome fuel cap dot at |X| = 54, Y = -14, upper skin
            fc = ((ax - 54.0) ** 2 + (Y - (-15.0)) ** 2 <= 1.2 ** 2) & (Z > 28.0)
            rgb[fc] = np.array([185.0, 190.0, 198.0])
            # Under-wing main gear mount oval guide at |X| = 32, Y = -11, lower skin
            gm = (((ax - 32.0) / 2.2) ** 2 + ((Y - (-11.0)) / 3.0) ** 2 <= 1.0) & (Z < 26.0)
            gm_ring = ((((ax - 32.0) / 2.2) ** 2 + ((Y - (-11.0)) / 3.0) ** 2) > 0.65) & gm
            rgb[gm_ring] = np.array([150.0, 155.0, 165.0])

            # Starboard (-X) Upper Wing "JA71MA": J inboard (near -35) -> A outboard (near -88), tops toward nose (-Y)!
            if not is_port:
                # Looking down from +Z with nose (-Y) UP: screen right is -X (outboard), screen up is -Y (nose)
                u_loc = (-X) - 61.5
                v_loc = (-Y) - 8.5
                # Only upper wing surface (compare against wing mid Z)
                z_mid = WING_Z_ROOT + np.maximum(0.0, ax - WING_X_ROOT_REF) * WING_DIHEDRAL_TAN
                up_m = (Z > z_mid + 0.5) & _rasterize_tris_to_mask(self.glyphs_ja71ma_wing, u_loc, v_loc)
                rgb[up_m] = self.col_black
            else:
                # Port (+X) Lower Wing "JA71MA": shifted cleanly outboard of G4-L wheel pant (X > +49 mm)!
                u_loc = X - 68.5
                v_loc = (-Y) - 8.5
                z_mid = WING_Z_ROOT + np.maximum(0.0, ax - WING_X_ROOT_REF) * WING_DIHEDRAL_TAN
                lo_m = (Z < z_mid - 0.5) & _rasterize_tris_to_mask(self.glyphs_ja71ma_wing, u_loc, v_loc)
                rgb[lo_m] = self.col_black

        # 3. Wingtips (W2-L Red Nav Light, W2-R Green Nav Light)
        elif part_id in ("W2-L", "W2-R"):
            ax = np.abs(X)
            nav_m = (ax > 103.5) & (Y > -9.5) & (Y < -2.0)
            rgb[nav_m] = self.col_nav_red if part_id == "W2-L" else self.col_nav_green

        # 4. Horizontal Stabilizer T2: Elevator & Starboard Trim Tab panel lines
        elif part_id == "T2":
            el_line = (np.abs(Y - 64.5) < 0.18) & (np.abs(X) > 7.5) & (np.abs(X) < 41.0)
            rgb[el_line] *= 0.76
            tt_line = ((np.abs(Y - 68.0) < 0.16) | (np.abs(X - (-14.0)) < 0.16) | (np.abs(X - (-28.0)) < 0.16)) & (X < -13.5) & (X > -28.5) & (Y > 67.5)
            rgb[tt_line] *= 0.74

        # 5. Wheel Pants G1, G4-L, G4-R: White top / Black speed stripe / Red lower skirt!
        elif part_id.startswith("G1") or part_id.startswith("G4"):
            # Normalized curve along wheel pant Y & Z
            if part_id == "G1":
                yf, ya, zb, zd = -68.0, -43.0, 3.2, 13.5
            else:
                yf, ya, zb, zd = -22.0, 8.0, 3.6, 15.5
            u = np.clip((Y - yf) / (ya - yf), 0.0, 1.0)
            v = (Z - zb) / (zd - zb)
            v_curve = np.interp(u, [0.0, 0.18, 0.36, 0.58, 0.80, 1.0], [0.16, 0.25, 0.31, 0.29, 0.25, 0.20])
            dv = v - v_curve
            m_wp_red = dv < 0.0
            m_wp_blk = (dv >= 0.025) & (dv <= 0.065)
            rgb[m_wp_red] = self.col_red
            rgb[m_wp_blk] = self.col_black

        return np.clip(rgb, 0, 255).astype(np.uint8)

    def render_part_texture(self, part):
        """
        Render exact 300 DPI unfolded texture PNG for `part` using barycentric 3D lookup
        inside all triangles + +1.8 mm outward edge bleed, saving RGBA PNG and returning its info.
        """
        ox, oy = part["canvas_origin_mm"]
        cw, ch = part["canvas_size_mm"]
        w_px = max(32, int(math.ceil(cw * PX_PER_MM)))
        h_px = max(32, int(math.ceil(ch * PX_PER_MM)))

        # Pixel centers in part-2D mm coordinates (top row row=0 corresponds to max_y = oy + ch)
        xs_mm = ox + (np.arange(w_px, dtype=np.float32) + 0.5) / PX_PER_MM
        ys_mm = (oy + ch) - (np.arange(h_px, dtype=np.float32) + 0.5) / PX_PER_MM
        ug, vg = np.meshgrid(xs_mm, ys_mm)  # (h_px, w_px)

        pid = part["id"]
        art_mode = part["art_mode"]

        # Fast path for solid uniform parts
        if art_mode in ("flat_spinner", "flat_white", "flat_bulkhead", "flat_spar", "flat_tire_tread"):
            col = np.array(part["flat_color"], dtype=np.uint8)
            rgba = np.empty((h_px, w_px, 4), dtype=np.uint8)
            rgba[:, :, :3] = col
            rgba[:, :, 3] = 255
            if art_mode == "flat_tire_tread":
                # Subtle ribbed tread lines on dark charcoal rubber
                ribs = (np.sin(vg * 3.5) > 0.4)
                rgba[ribs, :3] = np.clip(col.astype(np.int32) - 10, 0, 255).astype(np.uint8)
            out_path = os.path.join(PARTS_TEX_DIR, f"{pid}.png")
            save_rgba_png(out_path, rgba)
            return out_path, w_px, h_px

        if art_mode == "flat_p0":
            rgba = np.full((h_px, w_px, 4), 255, dtype=np.uint8)
            rgba[:, :, :3] = np.array([246, 246, 248], dtype=np.uint8)
            c2 = part["pts2d"][0]
            du = ug - c2[0]
            dv = vg - c2[1]
            r = np.hypot(du, dv)
            # Outer black circle ring & center dot + 3 blade alignment ticks (10, 130, 250 deg)
            rgba[(r > 9.6) & (r < 10.6), :3] = np.array([40, 42, 48], dtype=np.uint8)
            rgba[r < 1.3, :3] = np.array([30, 32, 36], dtype=np.uint8)
            for a_deg in (10.0, 130.0, 250.0):
                # Align to 3D blade vectors projected onto P0 plane
                ang = math.radians(a_deg)
                # In P0 2D, pick direction relative to vertex 1..16
                # Actually compute exact 2D direction from 3D blade axis!
                tx, ty = math.cos(ang), math.sin(ang)
                # Compare with pts2d[1] direction to match orientation
                p1 = part["pts2d"][1]
                # Let's project actual 3D vector directly via tris!
            # Better: evaluate directly from 3D X, Z coordinates via triangles!
            art_mode = "3d_p0_special"

        if art_mode == "flat_prop":
            # Black blade with TWO crisp WHITE tip stripes near fold edge (5, 11)!
            rgba = np.empty((h_px, w_px, 4), dtype=np.uint8)
            rgba[:, :, :3] = np.array([24, 26, 30], dtype=np.uint8)
            rgba[:, :, 3] = 255
            p_tip = part["pts2d"][5]
            p_tip2 = part["pts2d"][11]
            # Distance from tip fold line!
            dx = p_tip2[0] - p_tip[0]
            dy = p_tip2[1] - p_tip[1]
            L = math.hypot(dx, dy)
            nx, ny = -dy / L, dx / L
            d_fold = np.abs((ug - p_tip[0]) * nx + (vg - p_tip[1]) * ny)
            stripe1 = (d_fold >= 1.2) & (d_fold <= 2.3)
            stripe2 = (d_fold >= 3.2) & (d_fold <= 4.3)
            rgba[stripe1 | stripe2, :3] = np.array([248, 249, 252], dtype=np.uint8)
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
            hub_col = np.array([202, 26, 20], dtype=np.uint8) if part["extra_meta"]["is_nose"] else np.array([196, 200, 208], dtype=np.uint8)
            rgba[r <= hr, :3] = hub_col
            rgba[(r > hr - 0.35) & (r <= hr + 0.25), :3] = np.array([22, 24, 28], dtype=np.uint8)
            out_path = os.path.join(PARTS_TEX_DIR, f"{pid}.png")
            save_rgba_png(out_path, rgba)
            return out_path, w_px, h_px

        # Full 3D barycentric mapping + nearest-triangle fallback for seamless +1.8 mm bleed!
        v2 = part["pts2d"]
        v3 = part["verts3d"]
        tris = part["tris"]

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
            uu = ug[ymin:ymax, xmin:xmax]
            vv = vg[ymin:ymax, xmin:xmax]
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

        # Extrapolate X3, Y3, Z3 outward by ~2.5 mm for crisp color bleed across cut edges!
        bleed_steps = int(math.ceil((BLEED_MM + 0.5) * PX_PER_MM))
        filled = inside_any.copy()
        for _ in range(bleed_steps):
            if np.all(filled):
                break
            # Shift in 4-neighbors to dilate nearest interior 3D coordinate smoothly
            cur_f = filled.copy()
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                src_y0 = max(0, -dy)
                src_y1 = h_px - max(0, dy)
                src_x0 = max(0, -dx)
                src_x1 = w_px - max(0, dx)
                dst_y0 = max(0, dy)
                dst_y1 = h_px - max(0, -dy)
                dst_x0 = max(0, dx)
                dst_x1 = w_px - max(0, -dx)

                avail = (~filled[dst_y0:dst_y1, dst_x0:dst_x1]) & cur_f[src_y0:src_y1, src_x0:src_x1]
                if np.any(avail):
                    X3[dst_y0:dst_y1, dst_x0:dst_x1][avail] = X3[src_y0:src_y1, src_x0:src_x1][avail]
                    Y3[dst_y0:dst_y1, dst_x0:dst_x1][avail] = Y3[src_y0:src_y1, src_x0:src_x1][avail]
                    Z3[dst_y0:dst_y1, dst_x0:dst_x1][avail] = Z3[src_y0:src_y1, src_x0:src_x1][avail]
                    filled[dst_y0:dst_y1, dst_x0:dst_x1][avail] = True

        if art_mode == "3d_p0_special":
            rgb = np.full((h_px, w_px, 3), 246, dtype=np.uint8)
            r = np.hypot(X3, Z3 - 41.5)
            rgb[(r > 8.4) & (r < 9.5)] = np.array([40, 42, 48], dtype=np.uint8)
            rgb[r < 1.3] = np.array([30, 32, 36], dtype=np.uint8)
            for a_deg in (10.0, 130.0, 250.0):
                ang = math.radians(a_deg)
                sa, ca = math.sin(ang), math.cos(ang)
                # Blade axis vector in (X, Z) is (sa, ca)
                proj = X3 * sa + (Z3 - 41.5) * ca
                perp = np.abs(X3 * ca - (Z3 - 41.5) * sa)
                tick = (proj > 2.6) & (proj < 9.1) & (perp < 0.35)
                rgb[tick] = np.array([182, 18, 14], dtype=np.uint8)
        else:
            rgb = self.eval_livery_3d(pid, X3, Y3, Z3)

        rgba = np.empty((h_px, w_px, 4), dtype=np.uint8)
        rgba[:, :, :3] = rgb
        rgba[:, :, 3] = 255
        out_path = os.path.join(PARTS_TEX_DIR, f"{pid}.png")
        save_rgba_png(out_path, rgba)
        return out_path, w_px, h_px


# ---------------------------------------------------------------------------
# 6. BLENDER 3D PROOF SCENE & STUDIO CYCLES RENDERER
# ---------------------------------------------------------------------------

def clear_entire_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_paper_material(name, tex_path):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (350, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, 0)
    bsdf.inputs["Roughness"].default_value = 0.68
    spec = bsdf.inputs.get("Specular IOR Level") or bsdf.inputs.get("Specular")
    if spec:
        spec.default_value = 0.25
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex = nodes.new("ShaderNodeTexImage")
    tex.location = (-320, 0)
    tex.image = bpy.data.images.load(tex_path)
    tex.image.colorspace_settings.name = "sRGB"
    tex.extension = 'EXTEND'
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-580, 0)
    links.new(tc.outputs["UV"], tex.inputs["Vector"])
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def create_blender_part_object(part, col):
    """Build 3D Blender mesh for `part` (scaled mm -> m) with exact unfolded Papercraft_UV."""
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
            u = (u_mm - ox) / cw
            v = (v_mm - oy) / ch
            loop[uv_layer].uv = (u, v)

    # Set flat shading so crisp papercraft facets look authentic!
    for f in bm.faces:
        f.smooth = False
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(f"{part['id']}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(f"Paper_{part['id']}", mesh)
    col.objects.link(obj)
    mat = make_paper_material(f"Mat_{part['id']}", part["tex_path"])
    obj.data.materials.append(mat)
    return obj


def setup_studio_environment():
    scene = bpy.context.scene
    col = bpy.data.collections.new("Studio_Env")
    scene.collection.children.link(col)

    # Soft seamless light cyclorama ground at Z = 0.000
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

    # Clean bright softbox world
    world = bpy.data.worlds.new("Studio_World")
    scene.world = world
    wn = world.node_tree.nodes
    wl = world.node_tree.links
    wn.clear()
    w_out = wn.new("ShaderNodeOutputWorld")
    bg = wn.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.82, 0.86, 0.92, 1.0)
    bg.inputs["Strength"].default_value = 0.65
    wl.new(bg.outputs["Background"], w_out.inputs["Surface"])

    # Key, Fill, Rim soft Area Lights
    def add_area(name, loc, target, energy, size, color=(1.0, 1.0, 1.0)):
        ld = bpy.data.lights.new(name, type='AREA')
        ld.energy = energy
        ld.size = size
        ld.color = color
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        lo.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        col.objects.link(lo)

    add_area("Key_Light", (-0.45, -0.50, 0.55), (0.0, 0.0, 0.04), 18.0, 0.65, (1.0, 0.98, 0.95))
    add_area("Fill_Light", (0.55, -0.35, 0.35), (0.0, 0.0, 0.04), 11.0, 0.80, (0.88, 0.93, 1.0))
    add_area("Rim_Light", (0.15, 0.60, 0.45), (0.0, 0.0, 0.04), 9.0, 0.50, (1.0, 1.0, 1.0))

    # Cycles CPU + Denoise + AgX
    try:
        scene.render.engine = 'CYCLES'
    except TypeError:
        pass
    if scene.render.engine == 'CYCLES':
        scene.cycles.device = 'CPU'
        scene.cycles.samples = 36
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


def render_camera_view(name, loc, target, lens_mm, out_path, res_x=1100, res_y=720, ortho_scale=None):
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
    print("=== Building Deformed Cirrus SR22 (JA71MA) Papercraft Parts ===")

    all_parts = []
    all_parts.extend(build_fuselage_parts())
    all_parts.extend(build_wing_parts())
    all_parts.extend(build_empennage_parts())
    all_parts.extend(build_propulsion_parts())
    all_parts.extend(build_gear_parts())
    all_parts.extend(build_optional_details())

    # Verification 1: Unfolding accuracy & 2D self-overlap checks
    max_global_err = 0.0
    total_overlaps = 0
    total_area_mm2 = 0.0
    moment_y_mm3 = 0.0

    for p in all_parts:
        max_global_err = max(max_global_err, p["max_edge_err_mm"])
        ov = check_part_self_intersections(p)
        total_overlaps += ov
        # Compute 3D surface area & Y moment for CG balance check
        v3 = p["verts3d_vec"]
        for a, b, c in p["tris"]:
            pa, pb, pc = v3[a], v3[b], v3[c]
            area = 0.5 * ((pb - pa).cross(pc - pa)).length
            yc = (pa.y + pb.y + pc.y) / 3.0
            total_area_mm2 += area
            moment_y_mm3 += area * yc

        status = "OK" if (p["max_edge_err_mm"] < 1e-3 and ov == 0) else f"WARN(err={p['max_edge_err_mm']:.4f}, ov={ov})"
        print(f"  [{p['id']:6s}] sh={p['sheet']} st={p['step']} | err={p['max_edge_err_mm']:.6f} mm | ov={ov} | {status}", flush=True)

    y_cg = moment_y_mm3 / max(1e-6, total_area_mm2)
    print(f"\nSUMMARY: {len(all_parts)} parts | max_edge_err = {max_global_err:.6f} mm | total_overlaps = {total_overlaps}", flush=True)
    print(f"CG CHECK: Surface-weighted Y_cg = {y_cg:.2f} mm (Main wheel axle Y = -8.00 mm -> {'NOSE-HEAVY OK' if y_cg < -8.0 else 'ADD 1-YEN NOSE BALLAST!'})", flush=True)

    # Ground contact check for wheels
    for gpid in ("G2", "G5-L", "G5-R"):
        gp = next(p for p in all_parts if p["id"] == gpid)
        min_z = min(v[2] for v in gp["verts3d"])
        print(f"  GROUND CHECK [{gpid}]: min_Z = {min_z:.4f} mm", flush=True)

    # Render 300 DPI part textures
    print("\n=== Generating 300 DPI Unfolded Textures ===")
    oracle = LiveryOracle()
    for p in all_parts:
        tex_path, w_px, h_px = oracle.render_part_texture(p)
        p["tex_path"] = tex_path
        p["tex_px"] = [w_px, h_px]
    print("300 DPI textures generated for all parts.")

    # Save parts manifest JSON (strip Vector objects)
    manifest = []
    for p in all_parts:
        rec = {k: v for k, v in p.items() if k != "verts3d_vec"}
        manifest.append(rec)
    manifest_path = os.path.join(SHEETS_DIR, "parts_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("Saved manifest:", manifest_path)

    # Build Blender 3D meshes & assign UV textures
    col_craft = bpy.data.collections.new("SR22_Papercraft_Model")
    bpy.context.scene.collection.children.link(col_craft)
    part_objs = {}
    for p in all_parts:
        part_objs[p["id"]] = create_blender_part_object(p, col_craft)

    setup_studio_environment()
    blend_path = os.path.join(PAPER_DIR, "sr22_deformed_papercraft.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print("Saved .blend:", blend_path)

    # Render Proof Views (all parts visible)
    print("\n=== Rendering 3D Proof Views ===")
    proof_views = [
        ("preview_hero_3quarter.png", (-0.26, -0.31, 0.13), (0.0, 0.0, 0.042), 45.0, 1200, 800, None),
        ("preview_side_left.png", (0.42, 0.0, 0.046), (0.0, 0.0, 0.046), 70.0, 1200, 750, 0.22),
        ("preview_side_right.png", (-0.42, 0.0, 0.046), (0.0, 0.0, 0.046), 70.0, 1200, 750, 0.22),
        ("preview_top.png", (0.0, 0.0, 0.45), (0.0, 0.0, 0.030), 70.0, 1200, 900, 0.24),
        ("preview_bottom.png", (0.0, 0.0, -0.45), (0.0, 0.0, 0.030), 70.0, 1200, 900, 0.24),
        ("preview_front.png", (0.0, -0.40, 0.055), (0.0, 0.0, 0.044), 60.0, 1100, 750, None),
        ("preview_rear_3quarter.png", (0.25, 0.28, 0.12), (0.0, 0.01, 0.044), 45.0, 1200, 800, None),
    ]
    # Note for preview_bottom: temporarily hide Studio_Floor!
    floor_obj = bpy.data.objects["Studio_Floor"]
    for fname, loc, tgt, lens, rx, ry, ortho in proof_views:
        floor_obj.hide_render = ("bottom" in fname)
        render_camera_view(
            "Cam_" + fname, loc, tgt, lens,
            os.path.join(RENDERS_DIR, fname), rx, ry, ortho_scale=ortho
        )
    floor_obj.hide_render = False

    # Render Manual Step Diagrams (showing cumulative assembly progress cleanly!)
    print("\n=== Rendering Manual Step Diagrams ===")
    step_groups = [
        ("manual_step1_fuselage_front.png", lambda p: p["step"] == 1, (-0.20, -0.22, 0.10), (0.0, -0.025, 0.042)),
        ("manual_step2_wing_spar.png", lambda p: p["step"] in (1, 2), (-0.23, -0.22, 0.12), (0.0, -0.018, 0.040)),
        ("manual_step3_fuselage_aft.png", lambda p: p["step"] in (1, 2, 3), (0.24, 0.22, 0.11), (0.0, 0.020, 0.042)),
        ("manual_step4_empennage.png", lambda p: p["step"] in (1, 2, 3, 4), (0.22, 0.23, 0.11), (0.0, 0.035, 0.052)),
        ("manual_step5_wings.png", lambda p: p["step"] in (1, 2, 3, 4, 5), (-0.25, -0.26, 0.14), (0.0, 0.0, 0.042)),
        ("manual_step6_propeller.png", lambda p: p["step"] in (1, 2, 3, 4, 5, 6), (-0.18, -0.22, 0.08), (0.0, -0.055, 0.042)),
        ("manual_step7_gear_detail.png", lambda p: p["step"] == 7, (-0.13, -0.15, 0.06), (0.0, -0.022, 0.010)),
        ("manual_step8_complete.png", lambda p: True, (-0.26, -0.30, 0.125), (0.0, 0.0, 0.042)),
    ]
    for fname, pred, loc, tgt in step_groups:
        floor_obj.hide_render = ("step1" in fname or "step2" in fname or "step3" in fname or "step4" in fname or "step7" in fname)
        for p in all_parts:
            part_objs[p["id"]].hide_render = not pred(p)
        render_camera_view(
            "Cam_" + fname, loc, tgt, 46.0,
            os.path.join(RENDERS_DIR, fname), 1000, 660
        )

    # Render Exploded View (offset each object by its `manual_offset` in mm -> m, then restore!)
    floor_obj.hide_render = True
    for p in all_parts:
        o = part_objs[p["id"]]
        o.hide_render = p["is_optional"]
        ox, oy, oz = p["manual_offset"]
        o.location = (ox * 0.001, oy * 0.001, oz * 0.001)
    render_camera_view(
        "Cam_Exploded", (-0.34, -0.38, 0.18), (0.0, 0.0, 0.036), 44.0,
        os.path.join(RENDERS_DIR, "manual_exploded.png"), 1200, 800
    )
    for p in all_parts:
        part_objs[p["id"]].location = (0.0, 0.0, 0.0)
        part_objs[p["id"]].hide_render = False
    floor_obj.hide_render = False

    print("ALL 3D PROOFS & MANUAL RENDERS COMPLETE!")


if __name__ == "__main__":
    main()
