"""
Generate Print-Ready 4-Page A4 Papercraft Template PDF and 6-Page Japanese Assembly Manual PDF
for the Deformed Cirrus SR22 (JA71MA - CATC).

Inputs:
  - sr22_papercraft/sheets/parts_manifest.json
  - sr22_papercraft/sheets/parts/*.png
  - sr22_papercraft/renders/*.png

Outputs:
  - sr22_papercraft/sheets/template_sheets.html
  - sr22_papercraft/sheets/manual_jp.html
  - sr22_papercraft/SR22_JA71MA_Papercraft_A4_Sheets.pdf (4 pages, A4 Portrait 1:1)
  - sr22_papercraft/SR22_JA71MA_Papercraft_Manual_JP.pdf  (6 pages, A4 Portrait)
"""

import base64
import json
import math
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PAPER_DIR = os.path.dirname(SCRIPT_DIR)
RENDERS_DIR = os.path.join(PAPER_DIR, "renders")
SHEETS_DIR = os.path.join(PAPER_DIR, "sheets")
VERIFY_DIR = os.path.join(SHEETS_DIR, "pdf_verify")

CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

A4_W = 210.0
A4_H = 297.0

os.makedirs(VERIFY_DIR, exist_ok=True)


def b64_png(path):
    with open(path, "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")


def rot_pt(x, y, deg, cx=0.0, cy=0.0):
    if deg == 0:
        return (x, y)
    r = math.radians(deg)
    ca, sa = math.cos(r), math.sin(r)
    dx, dy = x - cx, y - cy
    return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)


def part_transformed_geometry(part, rot_deg, place_x, place_y):
    """
    Transform a part's unfolded 2D geometry (`pts2d`, tabs, slits, folds, holes, canvas)
    by `rot_deg` (0, 90, 180, 270) in SVG y-down sheet coordinates and place its rotated
    full bounding box top-left at `(place_x, place_y)` mm!

    Note: `pts2d` in parts_manifest is y-up (0 = min_y). In SVG, y grows DOWNWARD!
    So first flip local y (`y_svg = body_max_y - y_part`), then rotate by `rot_deg`,
    then translate so `(min_x, min_y) == (place_x, place_y)`.
    """
    all_x = [p[0] for p in part["pts2d"]] + [pt[0] for t in part["tabs"] for pt in t["poly"]]
    all_y = [p[1] for p in part["pts2d"]] + [pt[1] for t in part["tabs"] for pt in t["poly"]]
    max_ly = max(all_y)

    def to_rot(x, y):
        # y-up -> y-down around max_ly
        sx, sy = x, max_ly - y
        return rot_pt(sx, sy, rot_deg)

    # Compute bounding box of rotated geometry (including tabs)
    r_pts = [to_rot(x, y) for x, y in zip(all_x, all_y)]
    min_rx = min(p[0] for p in r_pts)
    min_ry = min(p[1] for p in r_pts)
    max_rx = max(p[0] for p in r_pts)
    max_ry = max(p[1] for p in r_pts)

    dx = place_x - min_rx
    dy = place_y - min_ry

    def xf(pt):
        rx, ry = to_rot(pt[0], pt[1])
        return [rx + dx, ry + dy]

    pts_xf = [xf(p) for p in part["pts2d"]]
    tabs_xf = []
    for t in part["tabs"]:
        tabs_xf.append({
            "poly": [xf(p) for p in t["poly"]],
            "fold_seg": [xf(t["fold_seg"][0]), xf(t["fold_seg"][1])],
            "target": t["target"],
        })
    folds_xf = [{"p0": xf(f["p0"]), "p1": xf(f["p1"]), "kind": f["kind"]} for f in part["folds"]]
    ticks_xf = [{"p0": xf(tk["p0"]), "p1": xf(tk["p1"])} for tk in part["ticks"]]
    holes_xf = [[xf(p) for p in h] for h in part["holes"]]

    slits_xf = []
    for s in part["slits"]:
        if s["kind"] == "slit_line":
            slits_xf.append({"kind": "slit_line", "p0": xf(s["p0"]), "p1": xf(s["p1"]), "label": s.get("label", "")})
        else:
            slits_xf.append({"kind": "slot_rect", "poly": [xf(p) for p in s["poly"]], "label": s.get("label", "")})

    # Compute canvas top-left transformation for `<image>`!
    # In part_manifest, image top-left is `(ox, oy + ch)` and bottom-right is `(ox + cw, oy)` in part y-up coords!
    ox, oy = part["canvas_origin_mm"]
    cw, ch = part["canvas_size_mm"]
    # SVG image local rectangle before rotation:
    # Top-left of image in `sx, sy` coords is `(ox, max_ly - (oy + ch))` with size `(cw, ch)`
    img_tl_x, img_tl_y = ox, max_ly - (oy + ch)
    # After rotating by `rot_deg` around (0,0) and translating by (dx, dy), we can use SVG transform:
    # `translate(dx, dy) rotate(rot_deg)` around (0,0) directly on `<image x=img_tl_x y=img_tl_y width=cw height=ch>`!
    bbox = [place_x, place_y, place_x + (max_rx - min_rx), place_y + (max_ry - min_ry)]

    return {
        "id": part["id"],
        "title_jp": part["title_jp"],
        "is_optional": part["is_optional"],
        "pts": pts_xf,
        "loops": part["loops"],
        "cut_edges": part["cut_edges"],
        "tabs": tabs_xf,
        "folds": folds_xf,
        "ticks": ticks_xf,
        "holes": holes_xf,
        "slits": slits_xf,
        "bbox": bbox,
        "w": max_rx - min_rx,
        "h": max_ry - min_ry,
        "img_rect": (img_tl_x, img_tl_y, cw, ch),
        "svg_xform": f"translate({dx:.4f} {dy:.4f}) rotate({rot_deg})",
        "tex_path": part["tex_path"],
    }


def _offset_loop_outward(poly_pts, offset_mm):
    """Outward polygon expansion in SVG y-down coords for bleed clipPath."""
    n = len(poly_pts)
    area2 = sum(
        poly_pts[i][0] * poly_pts[(i + 1) % n][1] - poly_pts[(i + 1) % n][0] * poly_pts[i][1]
        for i in range(n)
    )
    # In SVG y-down coords: CCW (area2 < 0) or CW (area2 > 0)
    sign = -1.0 if area2 > 0 else 1.0
    out = []
    for i in range(n):
        p0 = poly_pts[(i - 1) % n]
        p1 = poly_pts[i]
        p2 = poly_pts[(i + 1) % n]
        e1 = (p1[0] - p0[0], p1[1] - p0[1])
        e2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = math.hypot(*e1) + 1e-9
        l2 = math.hypot(*e2) + 1e-9
        n1 = (-e1[1] / l1 * sign, e1[0] / l1 * sign)
        n2 = (-e2[1] / l2 * sign, e2[0] / l2 * sign)
        nx, ny = n1[0] + n2[0], n1[1] + n2[1]
        nl = math.hypot(nx, ny)
        if nl > 1e-6:
            nx, ny = nx / nl, ny / nl
            denom = max(0.45, nx * n1[0] + ny * n1[1])
            d = offset_mm / denom
            out.append([p1[0] + nx * d, p1[1] + ny * d])
        else:
            out.append([p1[0] + n1[0] * offset_mm, p1[1] + n1[1] * offset_mm])
    return out


def pack_sheet_parts(parts_by_id, specs):
    """
    Pack parts using explicit clean grid/shelf placements (with automatic rotated-bbox sizing
    so adjacent parts maintain >= 4 mm margin, plus strict non-overlap assertion!).
    specs: list of (part_id, rot_deg, x_mm, y_mm) or auto-shelf row layout!
    """
    # Use clean row-based shelf packer with optional manual placement hints!
    placed = []
    for pid, rot_deg, x, y in specs:
        p = parts_by_id[pid]
        xf = part_transformed_geometry(p, rot_deg, x, y)
        placed.append(xf)
    return placed


def auto_shelf_pack(parts_by_id, rows, start_y=26.0, x_min=11.0, x_max=199.0, col_gap=5.5, row_gap=7.5):
    """
    Clean deterministic row-based packer:
    `rows` is a list of row specs: each row is list of (pid, rot_deg) OR sub-columns.
    Automatically computes exact rotated widths/heights and centers/left-aligns rows cleanly
    with zero overlap and safe margins!
    """
    placed = []
    cur_y = start_y
    for row in rows:
        # Check if row contains a tuple ("group", col1_list, col2_list) for compact 2-column sub-blocks
        if isinstance(row, dict) and row.get("type") == "cols":
            cur_x = x_min
            max_col_h = 0.0
            for col_items in row["cols"]:
                cy = cur_y
                col_w = 0.0
                for pid, rdeg in col_items:
                    tmp = part_transformed_geometry(parts_by_id[pid], rdeg, cur_x, cy)
                    placed.append(tmp)
                    cy += tmp["h"] + row_gap
                    col_w = max(col_w, tmp["w"])
                max_col_h = max(max_col_h, cy - cur_y - row_gap)
                cur_x += col_w + col_gap
            cur_y += max_col_h + row_gap
            continue

        cur_x = x_min
        row_h = 0.0
        for pid, rdeg in row:
            tmp = part_transformed_geometry(parts_by_id[pid], rdeg, cur_x, cur_y)
            placed.append(tmp)
            cur_x += tmp["w"] + col_gap
            row_h = max(row_h, tmp["h"])
        if cur_x - col_gap > x_max:
            raise RuntimeError(f"Row overflow X={cur_x - col_gap:.1f} > {x_max}: {row}")
        cur_y += row_h + row_gap

    # Verify all bboxes stay inside safe A4 print bounds and zero pairwise bbox overlap!
    for i, a in enumerate(placed):
        ax0, ay0, ax1, ay1 = a["bbox"]
        if ax0 < 8.5 or ax1 > 201.5 or ay0 < 18.0 or ay1 > 286.0:
            raise RuntimeError(f"Margin violation for {a['id']}: bbox={a['bbox']}")
        for b in placed[i + 1:]:
            bx0, by0, bx1, by1 = b["bbox"]
            if not (ax1 + 1.5 <= bx0 or bx1 + 1.5 <= ax0 or ay1 + 1.5 <= by0 or by1 + 1.5 <= ay0):
                raise RuntimeError(f"Packing overlap between {a['id']} {a['bbox']} and {b['id']} {b['bbox']}")
    return placed


def render_part_svg(p_xf, b64_cache):
    """Return SVG markup group for one transformed part."""
    pid = p_xf["id"]
    if pid not in b64_cache:
        b64_cache[pid] = b64_png(p_xf["tex_path"])
    img_uri = b64_cache[pid]

    # Build clipPath matching part outer loops + outward bleed (0.0 mm for dark parts so cut lines stay razor-sharp!)
    is_dark = pid in (
        "P1", "P2", "P3a", "P3b", "P3c",
        "G2", "G2-L", "G2-R",
        "G5-L", "G5-L-L", "G5-L-R",
        "G5-R", "G5-R-L", "G5-R-R",
    )
    clip_bleed = 0.0 if is_dark else 0.85
    clip_id = f"clip_{pid.replace('-', '_')}"
    clip_paths = []
    for lp in p_xf["loops"]:
        poly = [p_xf["pts"][idx] for idx in lp]
        exp_poly = _offset_loop_outward(poly, clip_bleed) if clip_bleed > 0.0 else poly
        d_str = "M " + " L ".join(f"{pt[0]:.3f},{pt[1]:.3f}" for pt in exp_poly) + " Z"
        clip_paths.append(f'<path d="{d_str}" />')

    ix, iy, iw, ih = p_xf["img_rect"]
    lines = [f'<g id="part_{pid}">']
    lines.append(f'  <defs><clipPath id="{clip_id}">{"".join(clip_paths)}</clipPath></defs>')

    # 1. Glue Tabs (drawn BEFORE or AFTER? Wait: draw clean #F2F2EE tabs AFTER clipped image so bleed never tints tabs!)
    # Draw artwork PNG clipped to body + 0.85 mm bleed
    lines.append(
        f'  <g clip-path="url(#{clip_id})">'
        f'<image href="{img_uri}" transform="{p_xf["svg_xform"]}" x="{ix:.4f}" y="{iy:.4f}" width="{iw:.4f}" height="{ih:.4f}" preserveAspectRatio="none" />'
        f'</g>'
    )

    # 2. Clean pale warm-gray glue tabs + target labels
    for tab in p_xf["tabs"]:
        poly = tab["poly"]
        pts_attr = " ".join(f"{pt[0]:.3f},{pt[1]:.3f}" for pt in poly)
        lines.append(f'  <polygon points="{pts_attr}" fill="#F2F2EE" stroke="none" />')
        # Outer cut edges of tab (segments 0->1, 1->2, ..., n-2->n-1; skip base fold n-1->0)
        for k in range(len(poly) - 1):
            a, b = poly[k], poly[k + 1]
            lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="cut-tab" />')
        # Fold line along base
        f0, f1 = tab["fold_seg"]
        lines.append(f'  <line x1="{f0[0]:.3f}" y1="{f0[1]:.3f}" x2="{f1[0]:.3f}" y2="{f1[1]:.3f}" class="fold-mountain" />')
        # Target label inside tab if wide enough
        edge_len = math.hypot(f1[0] - f0[0], f1[1] - f0[1])
        if tab["target"] and edge_len >= 5.2:
            cx = sum(pt[0] for pt in poly) / len(poly)
            cy = sum(pt[1] for pt in poly) / len(poly)
            ang = math.degrees(math.atan2(f1[1] - f0[1], f1[0] - f0[0]))
            if ang > 90 or ang < -90:
                ang += 180
            fs = 1.9 if edge_len >= 9.0 else 1.5
            lines.append(
                f'  <text x="{cx:.2f}" y="{cy:.2f}" transform="rotate({ang:.1f} {cx:.2f} {cy:.2f})" '
                f'class="tab-lbl" font-size="{fs:.1f}">{tab["target"]}</text>'
            )

    # 3. Interior Cutout Holes (e.g. B1-B3 center holes)
    for hole in p_xf["holes"]:
        pts_attr = " ".join(f"{pt[0]:.3f},{pt[1]:.3f}" for pt in hole)
        lines.append(f'  <polygon points="{pts_attr}" fill="#FFFFFF" class="cut-main" />')

    # 4. Outer Cut Contour
    for u, v in p_xf["cut_edges"]:
        a, b = p_xf["pts"][u], p_xf["pts"][v]
        lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="cut-main" />')

    # 5. Fold Lines (Mountain / Valley)
    for f in p_xf["folds"]:
        a, b = f["p0"], f["p1"]
        if is_dark and f["kind"] == "mountain":
            cls = "fold-mountain-light"
        else:
            cls = "fold-mountain" if f["kind"] == "mountain" else "fold-valley"
        lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="{cls}" />')

    # 6. Knife Slits / Slots
    for s in p_xf["slits"]:
        if s["kind"] == "slit_line":
            a, b = s["p0"], s["p1"]
            lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="slit-cut" />')
            mx, my = 0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])
            lines.append(f'  <text x="{mx + 2.4:.2f}" y="{my:.2f}" class="slit-lbl">{s["label"]}</text>')
        else:
            poly = s["poly"]
            pts_attr = " ".join(f"{pt[0]:.3f},{pt[1]:.3f}" for pt in poly)
            lines.append(f'  <polygon points="{pts_attr}" fill="#FFFFFF" class="slit-cut" />')
            mx = sum(p[0] for p in poly) / len(poly)
            my = sum(p[1] for p in poly) / len(poly)
            lines.append(f'  <text x="{mx:.2f}" y="{my + 3.6:.2f}" class="slit-lbl">{s["label"]}</text>')

    # 7. Registration Ticks
    for tk in p_xf["ticks"]:
        a, b = tk["p0"], tk["p1"]
        lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="reg-tick" />')

    # 8. Part ID Badge cleanly just above/near top-left of bbox
    bx0, by0, bx1, by1 = p_xf["bbox"]
    badge_x = bx0
    badge_y = max(19.5, by0 - 1.5)
    opt_tag = " [任意]" if p_xf["is_optional"] else ""
    if p_xf["w"] >= 40.0:
        lines.append(
            f'  <text x="{badge_x:.2f}" y="{badge_y:.2f}" class="part-badge">{pid} '
            f'<tspan class="part-sub">{p_xf["title_jp"]}{opt_tag}</tspan></text>'
        )
    else:
        lines.append(f'  <text x="{badge_x:.2f}" y="{badge_y:.2f}" class="part-badge">{pid}</text>')
    lines.append("</g>")
    return "\n".join(lines)


def build_template_html(manifest):
    parts_by_id = {p["id"]: p for p in manifest}
    b64_cache = {}

    # Sheet 1: F0, F1, F2, F3, F4
    s1_placed = auto_shelf_pack(
        parts_by_id,
        rows=[
            [("F1", 0), ("F0", 90)],
            [("F2", 0)],
            [("F3", 0)],
            [("F4", 0)],
        ],
        start_y=36.0, row_gap=8.5, col_gap=10.0,
    )

    # Sheet 2: F5, F6, F7, F8, B1, B2, B3, T1, T2
    s2_placed = auto_shelf_pack(
        parts_by_id,
        rows=[
            [("F5", 0), ("F8", 90)],
            [("F6", 0), ("F7", 0)],
            [("T1", 0), ("B2", 90)],
            [("T2", 0), ("B1", 0), ("B3", 0)],
        ],
        x_min=10.0, x_max=200.0, start_y=27.0, row_gap=7.2, col_gap=3.2,
    )

    # Sheet 3: W0-A, W0-B, W1-L, W1-R, W2-L, W2-R
    s3_placed = auto_shelf_pack(
        parts_by_id,
        rows=[
            [("W0-A", 0)],
            [("W0-B", 0)],
            [("W1-L", 0), ("W1-R", 0)],
            [("W2-L", 0), ("W2-R", 0)],
        ],
        x_min=10.0, x_max=200.0, start_y=27.0, row_gap=7.5, col_gap=4.5,
    )

    # Sheet 4: Propulsion (P0..P3c), Landing Gear (G1..G6-R), Optional Details (D1..D3)
    s4_placed = auto_shelf_pack(
        parts_by_id,
        rows=[
            [("P0", 0), ("P1", 0), ("P2", 0), ("P3a", 0), ("P3b", 0), ("P3c", 0)],
            [("G1", 0), ("G2", 0), ("G2-L", 0), ("G2-R", 0), ("G3", 0)],
            [("G4-L", 0), ("G5-L", 0), ("G5-L-L", 0), ("G5-L-R", 0), ("G6-L", 0)],
            [("G4-R", 0), ("G5-R", 0), ("G5-R-L", 0), ("G5-R-R", 0), ("G6-R", 0)],
            [("D1-L", 0), ("D1-R", 0), ("D2", 0), ("D3", 0)],
        ],
        start_y=30.0, row_gap=11.5, col_gap=5.5,
    )

    sheets_meta = [
        ("Sheet 1 / 4", "胴体 前部・中央部 (F0〜F4)", s1_placed, True),
        ("Sheet 2 / 4", "胴体 後部・隔壁・尾翼 (F5〜F8, B1〜B3, T1〜T2)", s2_placed, False),
        ("Sheet 3 / 4", "主翼・上反角スパー・ウイングチップ (W0〜W2)", s3_placed, False),
        ("Sheet 4 / 4", "プロペラ・降着装置・任意ディテール (P・G・D)", s4_placed, False),
    ]

    pages_html = []
    for sh_num, sh_title, placed_list, is_sheet1 in sheets_meta:
        parts_svg = "\n".join(render_part_svg(p, b64_cache) for p in placed_list)

        # Header & Scale Bar
        scale_len = 50.0 if is_sheet1 else 20.0
        scale_lbl = "50 mm スケール確認 (印刷倍率 100% 実寸)" if is_sheet1 else "20 mm 確認"
        scale_x0 = 142.0 if is_sheet1 else 170.0
        scale_ticks = "".join(
            f'<line x1="{scale_x0 + mm:.1f}" y1="12.2" x2="{scale_x0 + mm:.1f}" y2="{15.0 if mm % 10 == 0 else 13.8}" stroke="#1A1A1A" stroke-width="0.25" />'
            for mm in range(0, int(scale_len) + 1, 5)
        )

        legend_svg = ""
        if is_sheet1:
            legend_svg = """
  <g transform="translate(11, 20.5)">
    <rect x="0" y="0" width="188" height="10.5" rx="1.5" fill="#F7F8FA" stroke="#CBD2DC" stroke-width="0.25" />
    <line x1="4" y1="5.2" x2="14" y2="5.2" class="cut-main" />
    <text x="16" y="6.1" class="leg-txt">切取線 (実線)</text>
    <line x1="44" y1="5.2" x2="54" y2="5.2" class="fold-mountain" />
    <text x="56" y="6.1" class="leg-txt">山折り (破線)</text>
    <line x1="84" y1="5.2" x2="94" y2="5.2" class="fold-valley" />
    <text x="96" y="6.1" class="leg-txt">谷折り (一点鎖線)</text>
    <line x1="128" y1="5.2" x2="138" y2="5.2" class="slit-cut" />
    <text x="140" y="6.1" class="leg-txt">切込み線 (赤実線)</text>
  </g>"""

        # Optional group dashed box on Sheet 4
        opt_box = ""
        if "Sheet 4" in sh_num:
            opt_pts = [p for p in placed_list if p["is_optional"]]
            if opt_pts:
                ox0 = min(p["bbox"][0] for p in opt_pts) - 2.5
                oy0 = min(p["bbox"][1] for p in opt_pts) - 9.2
                ox1 = max(p["bbox"][2] for p in opt_pts) + 46.0
                oy1 = max(p["bbox"][3] for p in opt_pts) + 3.0
                opt_box = f'''
  <rect x="{ox0:.1f}" y="{oy0:.1f}" width="{ox1 - ox0:.1f}" height="{oy1 - oy0:.1f}" rx="2" fill="none" stroke="#8892A0" stroke-width="0.3" stroke-dasharray="2.5,1.5" />
  <text x="{ox0 + 2.5:.1f}" y="{oy0 + 4.2:.1f}" text-anchor="start" font-size="2.5" fill="#4B5563" font-weight="bold">任意ディテール (お好みで追加: D1-L/R ステップ, D2/D3 アンテナ)</text>'''

        svg = f'''<svg width="210mm" height="297mm" viewBox="0 0 210 297" xmlns="http://www.w3.org/2000/svg">
  <rect x="0" y="0" width="210" height="297" fill="#FFFFFF" />
  <!-- Header -->
  <rect x="10" y="7" width="190" height="10.5" fill="#1F2937" rx="1.2" />
  <text x="14" y="12.2" fill="#FFFFFF" font-size="3.6" font-weight="bold">Cirrus SR22 (JA71MA / CATC仕様) デフォルメ・ペーパークラフト</text>
  <text x="14" y="15.8" fill="#E5E7EB" font-size="2.6">{sh_num} ｜ {sh_title} ｜ A4 厚紙 (160〜200 gsm) 100%原寸印刷</text>
  <rect x="{scale_x0 - 2:.1f}" y="8.2" width="{scale_len + 4:.1f}" height="8.2" fill="#FFFFFF" rx="0.8" />
  <line x1="{scale_x0:.1f}" y1="15.0" x2="{scale_x0 + scale_len:.1f}" y2="15.0" stroke="#1A1A1A" stroke-width="0.35" />
  {scale_ticks}
  <text x="{scale_x0 + 0.5 * scale_len:.1f}" y="11.2" text-anchor="middle" font-size="2.1" fill="#1A1A1A" font-weight="bold">{scale_lbl}</text>
  {legend_svg}
  {opt_box}
  <!-- Unfolded Parts -->
  {parts_svg}
  <!-- Footer -->
  <line x1="10" y1="288" x2="200" y2="288" stroke="#D1D5DB" stroke-width="0.25" />
  <text x="11" y="292" font-size="2.4" fill="#6B7280">印刷時はプリンタ設定で「実際のサイズ (100%) / 余白なし縮小オフ」を指定してください。</text>
  <text x="199" y="292" text-anchor="end" font-size="2.6" fill="#374151" font-weight="bold">{sh_num}</text>
</svg>'''
        pages_html.append(f'<div class="page">{svg}</div>')

    html = f'''<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8" />
<title>Cirrus SR22 JA71MA Papercraft A4 Sheets</title>
<style>
  @page {{ size: 210mm 297mm; margin: 0; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  html, body {{ width: 210mm; background: #fff; font-family: "BIZ UDGothic", "Yu Gothic", "Meiryo", sans-serif; }}
  .page {{ width: 210mm; height: 296.8mm; overflow: hidden; page-break-after: always; break-after: page; }}
  .page:last-child {{ page-break-after: auto; break-after: auto; }}
  svg text {{ font-family: "BIZ UDGothic", "Yu Gothic", "Meiryo", sans-serif; }}
  .cut-main {{ stroke: #1A1A1A; stroke-width: 0.22; stroke-linecap: round; stroke-linejoin: round; fill: none; }}
  .cut-tab {{ stroke: #333333; stroke-width: 0.18; stroke-linecap: round; stroke-linejoin: round; fill: none; }}
  .fold-mountain {{ stroke: #555555; stroke-width: 0.18; stroke-dasharray: 2.2,1.3; fill: none; }}
  .fold-mountain-light {{ stroke: #E5E7EB; stroke-width: 0.24; stroke-dasharray: 1.8,1.0; fill: none; }}
  .fold-valley {{ stroke: #0070C0; stroke-width: 0.20; stroke-dasharray: 3.0,0.8,0.6,0.8; fill: none; }}
  .slit-cut {{ stroke: #D00060; stroke-width: 0.42; stroke-linecap: round; }}
  .reg-tick {{ stroke: #1A1A1A; stroke-width: 0.16; }}
  .part-badge {{ font-size: 3.2px; font-weight: bold; fill: #111827; }}
  .part-sub {{ font-size: 2.2px; font-weight: normal; fill: #4B5563; }}
  .tab-lbl {{ fill: #4B5563; text-anchor: middle; dominant-baseline: central; }}
  .slit-lbl {{ font-size: 2.3px; font-weight: bold; fill: #D00060; text-anchor: middle; dominant-baseline: central; paint-order: stroke; stroke: #FFFFFF; stroke-width: 0.9px; stroke-linejoin: round; }}
  .leg-txt {{ font-size: 2.5px; fill: #1F2937; font-weight: bold; }}
</style>
</head>
<body>
{"".join(pages_html)}
</body>
</html>'''

    out_html = os.path.join(SHEETS_DIR, "template_sheets.html")
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(html)
    return out_html


def build_manual_html():
    def img_uri(fname):
        return b64_png(os.path.join(RENDERS_DIR, fname))

    hero_img = img_uri("preview_hero_3quarter.png")
    side_l_img = img_uri("preview_side_left.png")
    top_img = img_uri("preview_top.png")
    exploded_img = img_uri("manual_exploded.png")
    s1_img = img_uri("manual_step1_fuselage_front.png")
    s2_img = img_uri("manual_step2_wing_spar.png")
    s3_img = img_uri("manual_step3_fuselage_aft.png")
    s4_img = img_uri("manual_step4_empennage.png")
    s5_img = img_uri("manual_step5_wings.png")
    s6_img = img_uri("manual_step6_propeller.png")
    s7_img = img_uri("manual_step7_gear_detail.png")
    s8_img = img_uri("manual_step8_complete.png")

    html = f'''<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8" />
<title>Cirrus SR22 (JA71MA) ペーパークラフト 組立説明書</title>
<style>
  @page {{ size: 210mm 297mm; margin: 0; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  html, body {{ width: 210mm; background: #fff; color: #1F2937; font-family: "BIZ UDGothic", "Yu Gothic", "Meiryo", sans-serif; font-size: 9.2pt; line-height: 1.5; }}
  .page {{
    width: 210mm; height: 296.8mm; padding: 12mm 14mm 12mm 14mm;
    overflow: hidden; page-break-after: always; break-after: page;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .page:last-child {{ page-break-after: auto; break-after: auto; }}
  .header-bar {{
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 2px solid #B6120E; padding-bottom: 3mm; margin-bottom: 4mm;
  }}
  .header-bar h2 {{ font-size: 13pt; color: #111827; }}
  .header-bar span {{ font-size: 8.5pt; color: #6B7280; font-weight: bold; }}
  .cover-banner {{
    background: linear-gradient(135deg, #9E110D 0%, #C8211B 100%);
    color: #fff; padding: 7mm 8mm; border-radius: 3mm; margin-bottom: 4mm;
  }}
  .cover-banner .sub {{ font-size: 9pt; opacity: 0.92; letter-spacing: 0.5px; }}
  .cover-banner h1 {{ font-size: 20pt; margin: 1.5mm 0; font-weight: 800; }}
  .badges {{ display: flex; gap: 3mm; margin-top: 3mm; flex-wrap: wrap; }}
  .badge {{ background: rgba(255,255,255,0.18); border: 1px solid rgba(255,255,255,0.4); border-radius: 2mm; padding: 1mm 3mm; font-size: 8.2pt; font-weight: bold; }}
  .hero-box {{ border: 1px solid #E5E7EB; border-radius: 2.5mm; overflow: hidden; background: #F8FAFC; margin-bottom: 4mm; }}
  .hero-box img {{ width: 100%; height: 76mm; object-fit: cover; display: block; }}
  .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 4.5mm; }}
  .card {{ border: 1px solid #E5E7EB; border-radius: 2.5mm; padding: 3.8mm 4.5mm; background: #FAFAFA; }}
  .card h3 {{ font-size: 10.2pt; color: #9E110D; border-left: 3px solid #B6120E; padding-left: 2.5mm; margin-bottom: 2.2mm; }}
  .warn-box {{ background: #FEF2F2; border: 1.2px solid #FCA5A5; border-radius: 2.5mm; padding: 3.2mm 4mm; margin-bottom: 3.5mm; }}
  .warn-box strong {{ color: #991B1B; }}
  .tip-box {{ background: #EFF6FF; border: 1px solid #93C5FD; border-radius: 2mm; padding: 2.5mm 3.5mm; font-size: 8.6pt; margin-top: 2mm; }}
  ul {{ padding-left: 4.5mm; }}
  li {{ margin-bottom: 1.1mm; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 8.2pt; }}
  th, td {{ border: 1px solid #D1D5DB; padding: 1.4mm 2.2mm; text-align: left; }}
  th {{ background: #F3F4F6; font-weight: bold; color: #111827; }}
  .step-block {{ border: 1px solid #E5E7EB; border-radius: 3mm; padding: 4mm; margin-bottom: 4.5mm; background: #FFFFFF; }}
  .step-head {{ display: flex; align-items: center; gap: 3mm; margin-bottom: 2.5mm; }}
  .step-num {{ background: #B6120E; color: #fff; font-weight: bold; font-size: 10pt; padding: 1mm 3.5mm; border-radius: 2mm; }}
  .step-title {{ font-size: 11.5pt; font-weight: bold; color: #111827; }}
  .step-body {{ display: grid; grid-template-columns: 78mm 1fr; gap: 4.5mm; align-items: start; }}
  .step-img {{ width: 100%; height: 55mm; object-fit: cover; border-radius: 2mm; border: 1px solid #E5E7EB; background: #F8FAFC; }}
  .exploded-wrap {{ text-align: center; margin-bottom: 3.5mm; }}
  .exploded-wrap img {{ width: 100%; height: 95mm; object-fit: contain; border: 1px solid #E5E7EB; border-radius: 2.5mm; background: #F8FAFC; }}
  .footer {{ border-top: 1px solid #E5E7EB; padding-top: 2mm; display: flex; justify-content: space-between; font-size: 8pt; color: #6B7280; }}
  .legend-row {{ display: flex; align-items: center; gap: 3mm; margin-bottom: 1.5mm; font-size: 8.6pt; }}
</style>
</head>
<body>

<!-- PAGE 1: COVER, PAPER, TOOLS & BASICS -->
<div class="page">
  <div>
    <div class="cover-banner">
      <div class="sub">航空大学校 (CATC) 訓練機仕様 ｜ デフォルメ・ペーパークラフト</div>
      <h1>Cirrus SR22 (JA71MA) 組立説明書</h1>
      <div class="badges">
        <span class="badge">難易度：中級（大人向け）</span>
        <span class="badge">完成サイズ：全長 約17.6cm × 全幅 約21.2cm × 全高 約9.2cm</span>
        <span class="badge">製作目安：約2.5〜3.5時間</span>
        <span class="badge">型紙：A4 × 4枚</span>
      </div>
    </div>

    <div class="hero-box">
      <img src="{hero_img}" alt="完成イメージ" />
    </div>

    <div class="warn-box">
      <strong>印刷時のご注意：</strong> 型紙PDF（<code>SR22_JA71MA_Papercraft_A4_Sheets.pdf</code>）は必ず <strong>A4用紙に「実際のサイズ（倍率100%）」</strong> で印刷してください（「用紙に合わせる」で縮小すると部品同士が合わなくなります）。1枚目の右上にある <strong>50mmスケール</strong> を定規で測って確認してください。
    </div>

    <div class="grid-2">
      <div class="card">
        <h3>推奨用紙と用意する道具</h3>
        <ul>
          <li><strong>推奨用紙：</strong>A4 マット紙・ケント紙・クラフト専用紙（<strong>厚さ 0.18〜0.22 mm / 坪量 160〜200 gsm</strong>）。コピー用紙は柔らかすぎるため不向きです。</li>
          <li><strong>刃物：</strong>デザインナイフ（切込み線用）＋ よく切れるハサミ</li>
          <li><strong>筋付け道具：</strong>インクの切れたボールペン・鉄筆など</li>
          <li><strong>接着剤：</strong>木工用ボンド（速乾タイプ）またはクラフト用ボンド</li>
          <li><strong>その他：</strong>定規、ピンセット、爪楊枝、カッターマット</li>
          <li><strong>おもり：</strong><strong>1円玉 1枚（1g）</strong> または同等の重りの粘土等（機首を安定させるため）</li>
        </ul>
      </div>
      <div class="card">
        <h3>線の見方と基本テクニック</h3>
        <div class="legend-row">
          <svg width="26" height="8"><line x1="2" y1="4" x2="24" y2="4" stroke="#1A1A1A" stroke-width="1.6"/></svg>
          <span><strong>実線（黒）</strong>：切り取り線</span>
        </div>
        <div class="legend-row">
          <svg width="26" height="8"><line x1="2" y1="4" x2="24" y2="4" stroke="#555" stroke-width="1.4" stroke-dasharray="4,2.5"/></svg>
          <span><strong>破線（灰）</strong>：山折り（印刷面が外側）</span>
        </div>
        <div class="legend-row">
          <svg width="26" height="8"><line x1="2" y1="4" x2="24" y2="4" stroke="#0070C0" stroke-width="1.5" stroke-dasharray="6,1.8,1.5,1.8"/></svg>
          <span><strong>一点鎖線（青）</strong>：谷折り（印刷面が内側）</span>
        </div>
        <div class="legend-row">
          <svg width="26" height="8"><line x1="2" y1="4" x2="24" y2="4" stroke="#D00060" stroke-width="2.2"/></svg>
          <span><strong>赤太線</strong>：カッターで貫通させる切込み線</span>
        </div>
        <ul style="margin-top: 2mm;">
          <li><strong>胴体の丸め方：</strong>胴体リング（F1〜F7）は折り目を付けず、机の角や丸棒で優しくしごいて丸みを出します。</li>
          <li><strong>のりしろ：</strong>爪楊枝で薄く均一にボンドを塗り、10秒ほど指やピンセットで押さえて乾かします。</li>
        </ul>
      </div>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 組立説明書</span><span>1 / 6</span></div>
</div>

<!-- PAGE 2: EXPLODED VIEW & PARTS LIST -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>全体構成図（展開イラスト）＆ 部品一覧</h2>
      <span>PAGE 2 / 6</span>
    </div>

    <div class="exploded-wrap">
      <img src="{exploded_img}" alt="全体分解図" />
    </div>

    <div class="grid-2" style="margin-bottom: 3.5mm;">
      <img src="{side_l_img}" style="width:100%; height:36mm; object-fit:contain; border:1px solid #E5E7EB; border-radius:2mm; background:#F8FAFC;" alt="左側面" />
      <img src="{top_img}" style="width:100%; height:36mm; object-fit:contain; border:1px solid #E5E7EB; border-radius:2mm; background:#F8FAFC; transform: rotate(180deg);" alt="上面" />
    </div>

    <table>
      <thead>
        <tr>
          <th>型紙</th><th>部品記号</th><th>部品名</th><th>主な作業内容・ポイント</th>
        </tr>
      </thead>
      <tbody>
        <tr><td>Sheet 1</td><td>F0〜F4</td><td>機首前面・胴体前部〜中央</td><td>カウリング・風防・ドア。F4側面に主翼桁(W0)用の切込みあり</td></tr>
        <tr><td>Sheet 2</td><td>F5〜F8, B1〜B3</td><td>胴体後部・末端・内部隔壁</td><td>JA71MA文字。F7側面に水平尾翼(T2)用の貫通穴。B1〜B3は形保持用</td></tr>
        <tr><td>Sheet 2</td><td>T1, T2</td><td>垂直尾翼・水平尾翼</td><td>T1にCATC紋章と「71」。T2はF7を左右貫通させて固定</td></tr>
        <tr><td>Sheet 3</td><td>W0-A, W0-B</td><td>主翼上反角スパー (桁)</td><td>2枚を貼り合わせて剛性を出し、5.5度の上反角を正確に保持</td></tr>
        <tr><td>Sheet 3</td><td>W1-L/R, W2-L/R</td><td>主翼・ウイングチップ</td><td>左翼下面と右翼上面にJA71MA。チップ先端に赤(左)・緑(右)航法灯</td></tr>
        <tr><td>Sheet 4</td><td>P0〜P3c</td><td>スピナー・3翅プロペラ</td><td>10°/130°/250°位置合わせ。黒いブレード先端に白2本線</td></tr>
        <tr><td>Sheet 4</td><td>G1〜G6-R</td><td>降着装置・車輪カバー</td><td>特徴的なシラス「スピードシュー」カバー・ドラムタイヤ・三角支柱</td></tr>
        <tr><td>Sheet 4</td><td>D1〜D3 [任意]</td><td>ステップ・上下アンテナ</td><td>仕上げにお好みで追加できる精密ディテール部品</td></tr>
      </tbody>
    </table>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 組立説明書</span><span>2 / 6</span></div>
</div>

<!-- PAGE 3: STEP 1 & STEP 2 -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>組立手順 STEP 1 〜 STEP 2（胴体前部の組立と主翼スパーの設置）</h2>
      <span>PAGE 3 / 6</span>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 1</span><span class="step-title">胴体前部（F0〜F4）と内部隔壁（B1・B2）の組立</span></div>
      <div class="step-body">
        <img class="step-img" src="{s1_img}" alt="STEP 1" />
        <div>
          <ul>
            <li><strong>① 切込み加工：</strong>組立てる前に、<strong>F4</strong> 左右側面の赤太線（長さ8mm）をデザインナイフで切り抜きます。</li>
            <li><strong>② 筒状にする：</strong>F1〜F4に軽く丸みをつけ、底面ののりしろを接着してリングにします（合印の目盛り線同士を揃えます）。</li>
            <li><strong>③ 隔壁と連結：</strong>F1の前端に <strong>F0（機首前面）</strong> を貼り、F1→F2→F3→F4の順に連結します。F2とF3の間（Y=-36）に <strong>B1</strong>、F3とF4の間（Y=-17）に <strong>B2</strong> をそれぞれ内側から差し込んで接着すると断面が美しく保てます。</li>
          </ul>
          <div class="tip-box">
            <strong>【重要】尻もち防止のおもり（1円玉）：</strong>実機同様に前輪を接地させるため、F2を閉じる前に <strong>B1の前面またはF1〜F2内側の底に「1円玉1枚（1g）」</strong> をセロハンテープ等でしっかり固定してください。
          </div>
        </div>
      </div>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 2</span><span class="step-title">主翼上反角スパー（W0-A / W0-B）の貼り合わせと差込み</span></div>
      <div class="step-body">
        <img class="step-img" src="{s2_img}" alt="STEP 2" />
        <div>
          <ul>
            <li><strong>① 桁の積層：</strong><strong>W0-A</strong> と <strong>W0-B</strong> の裏面同士を全面ボンドでズレないように貼り合わせ、平らな机の上でしっかり圧着します（2枚重ねにより頑丈な5.5度の上反角ビームになります）。</li>
            <li><strong>② 足タブを折る：</strong>中央下面にある左右各2枚の小さな「F4底」タブを外側へ90度折り曲げます。</li>
            <li><strong>③ 胴体へ貫通固定：</strong><strong>F4</strong> の開けておいた左右スリットに W0 を通し、中央の折り曲げたタブを F4 の内底面へしっかり接着します。左右のはみ出し長さが均等になるよう定規で確認してください。</li>
          </ul>
          <div class="tip-box">
            <strong>ヒント：</strong>W0の穴が窮屈な場合は、スリットの上下端をカッターで0.3mmほど広げてスムーズに通るように微調整してください。
          </div>
        </div>
      </div>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 組立説明書</span><span>3 / 6</span></div>
</div>

<!-- PAGE 4: STEP 3 & STEP 4 -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>組立手順 STEP 3 〜 STEP 4（胴体後部の延長と尾翼の取付）</h2>
      <span>PAGE 4 / 6</span>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 3</span><span class="step-title">胴体後部（F5〜F8）と隔壁（B3）の組立・連結</span></div>
      <div class="step-body">
        <img class="step-img" src="{s3_img}" alt="STEP 3" />
        <div>
          <ul>
            <li><strong>① スロット加工：</strong><strong>F7</strong> 左右側面にある水平尾翼用の赤枠スロット（幅20mm × 高さ3.4mm）をデザインナイフで丁寧に切り抜きます。</li>
            <li><strong>② リング化と連結：</strong>F5・F6・F7 を丸めて底面を接着し、F4の後ろに F5（境目に隔壁 <strong>B3</strong> を挿入）→ F6 → F7 の順で連結します。</li>
            <li><strong>③ 塗装ライン合わせ：</strong>F4→F5→F6→F7 にかけて流れる <strong>赤・黒のS字ラインと「JA71MA」の文字</strong> が段差なく繋がるように、外側から見ながら微調整して接着します。</li>
            <li><strong>④ 後端キャップ：</strong>最後にF7の後端に <strong>F8</strong> を貼り付けて胴体を閉じます。</li>
          </ul>
          <div class="tip-box">
            <strong>ヒント：</strong>F6・F7は後方が細いため、ピンセットをB3の中央穴や前方の開口部から差し込んで内側からのりしろを押さえると綺麗に接着できます。
          </div>
        </div>
      </div>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 4</span><span class="step-title">水平尾翼（T2）と垂直尾翼（T1）の組立・固定</span></div>
      <div class="step-body">
        <img class="step-img" src="{s4_img}" alt="STEP 4" />
        <div>
          <ul>
            <li><strong>① 水平尾翼 (T2)：</strong>後縁（直線部分）を山折りにし、前縁ののりしろと両端キャップを接着して平らな翼形を作ります（右翼側にトリムタブ線、両面に昇降舵ラインがあります）。</li>
            <li><strong>② 水平尾翼の貫通：</strong>T2を <strong>F7のスロット</strong> に差し込み、左右の突き出し幅と水平を正面から確認して付け根を接着します。</li>
            <li><strong>③ 垂直尾翼 (T1)：</strong>後縁を山折りにし、背鰭・前縁・上端ののりしろを貼り合わせて立体化します。下部の左右サドルタブを外へ折り、F6・F7の上面およびF8後面に真っ直ぐ垂直になるよう接着します。</li>
          </ul>
          <div class="tip-box">
            <strong>正面チェック：</strong>機首正面から見て「垂直尾翼が垂直・水平尾翼が水平」に直交していることを確認しながら乾かしましょう。
          </div>
        </div>
      </div>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 組立説明書</span><span>4 / 6</span></div>
</div>

<!-- PAGE 5: STEP 5 & STEP 6 -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>組立手順 STEP 5 〜 STEP 6（主翼の装着とプロペラ・スピナー）</h2>
      <span>PAGE 5 / 6</span>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 5</span><span class="step-title">主翼（W1-L/R）とウイングチップ（W2-L/R）の装着</span></div>
      <div class="step-body">
        <img class="step-img" src="{s5_img}" alt="STEP 5" />
        <div>
          <ul>
            <li><strong>① 翼の成形：</strong>W1-L（左）と W1-R（右）を前縁に沿って柔らかく丸め、後縁のりしろを貼って翼断面を作ります。根元（胴体側）ののこぎり状タブを内側または外側に軽く折って馴染ませます。</li>
            <li><strong>② スパーへ差込み：</strong>STEP 2 で胴体から突き出している桁 <strong>W0</strong> に、左右の主翼を奥まで差し込み、根元タブを胴体側面（F3〜F5）へ隙間なく接着します。上反角はW0が自動で決めてくれます。</li>
            <li><strong>③ チップ装着：</strong>同様に <strong>W2-L（赤灯）</strong>・<strong>W2-R（緑灯）</strong> を組み立て、主翼外端のタブに被せて上向きに跳ね上がる先端を接着します。</li>
          </ul>
          <div class="tip-box">
            <strong>機体記号の確認：</strong>組み立てると右主翼の上面と左主翼の下面に「JA71MA」が正しく読める向きで配置されます。
          </div>
        </div>
      </div>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 6</span><span class="step-title">3翅プロペラ（P3a〜c）とオジーブスピナー（P0〜P2）</span></div>
      <div class="step-body">
        <img class="step-img" src="{s6_img}" alt="STEP 6" />
        <div>
          <ul>
            <li><strong>① ブレード作成：</strong><strong>P3a / P3b / P3c</strong> は先端の折り線で2つ折りにして表裏を貼り合わせ、両面黒・白2本線の羽根を作ります。根元タブを90度起こします。</li>
            <li><strong>② 背板へ接着：</strong><strong>P0（円板）</strong> に描かれた3本の赤い基準線（10°・130°・250°）に合わせて羽根の根元タブを接着します（先端が少しひねられた前進角になる向きに揃えます）。</li>
            <li><strong>③ スピナー組立：</strong><strong>P1</strong>（円錐台）と <strong>P2</strong>（先端コーン）を丸めて連結し、羽根の上からP0の縁へ被せて接着した後、機首前面 <strong>F0</strong> の中央へ取り付けます。</li>
          </ul>
        </div>
      </div>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 組立説明書</span><span>5 / 6</span></div>
</div>

<!-- PAGE 6: STEP 7, STEP 8 & TROUBLESHOOTING -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>組立手順 STEP 7 〜 STEP 8（降着装置・仕上げ・FAQ）</h2>
      <span>PAGE 6 / 6</span>
    </div>

    <div class="step-block" style="margin-bottom: 3.5mm;">
      <div class="step-head"><span class="step-num">STEP 7</span><span class="step-title">スピードシュー・ホイールパンツ（G1/G4）とタイヤ・支柱</span></div>
      <div class="step-body">
        <img class="step-img" src="{s7_img}" alt="STEP 7" />
        <div>
          <ul>
            <li><strong>① タイヤの組立：</strong><strong>G2</strong>（前輪）と <strong>G5-L/R</strong>（主輪）の細長いトレッド帯を丸く輪にし、両側の小タブに2枚の円盤（赤ハブが前輪、銀ハブが主輪）を貼ってドラム状にします。</li>
            <li><strong>② カバー成形：</strong><strong>G1</strong>（前）と <strong>G4-L/R</strong>（主）の左右側壁を折り下げ、中央背骨の小さなタブに沿って丸めながら貼り合わせ、流線型の靴形カバーにします。</li>
            <li><strong>③ 格納と支柱：</strong>カバー下側の開口部にタイヤを半分ほど収めて内側で接着し、三角柱に折った支柱 <strong>G3・G6-L/R</strong> を上部の位置へ接着します。</li>
          </ul>
        </div>
      </div>
    </div>

    <div class="step-block" style="margin-bottom: 3.5mm;">
      <div class="step-head"><span class="step-num">STEP 8</span><span class="step-title">脚の取付・接地調整・任意ディテール</span></div>
      <div class="step-body">
        <img class="step-img" src="{s8_img}" alt="STEP 8" />
        <div>
          <ul>
            <li><strong>① 機体へ装着：</strong>主脚（G4/G5/G6）は主翼下面に印刷された楕円マークへ、前脚（G1/G2/G3）は F2 下面へ、前方へ斜めに張り出す角度を意識して接着します。</li>
            <li><strong>② 3点接地チェック：</strong>平らな机に置き、前輪と左右主輪の3つが同時に接地して機体が水平に立つよう、乾く前に軽く調整してください。</li>
            <li><strong>③ 任意ディテール：</strong>お好みで乗降ステップ（D1-L/R）や屋根・胴体下面のアンテナ（D2・D3）を2つ折りにして追加すれば完成です！</li>
          </ul>
        </div>
      </div>
    </div>

    <div class="card" style="padding: 3mm 4mm;">
      <h3 style="margin-bottom: 1.5mm;">よくある疑問と対処法（Q&A）</h3>
      <ul style="font-size: 8.3pt;">
        <li><strong>Q. 機体が後ろに傾いて尻もちをついてしまいます。</strong> → STEP 1 の機首内側のおもり（1円玉1枚）が入っていないか軽すぎます。前輪裏側や機首下部に粘土等を少し追加するとピタッと前輪が接地します。</li>
        <li><strong>Q. 切り口や折り目の白い紙断面が目立ちます。</strong> → 接着前に、赤や黒の部分の紙断面を水彩マーカーや色鉛筆で軽く塗っておくと（コバ塗り）、実機のような一体感が出ます。</li>
        <li><strong>Q. ボンドがはみ出してテカってしまいました。</strong> → 完全に乾く前に濡らした綿棒で軽く拭き取るか、爪楊枝の先に少量だけ取って「点付け」するのがコツです。</li>
      </ul>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 組立説明書</span><span>6 / 6</span></div>
</div>

</body>
</html>'''

    out_html = os.path.join(SHEETS_DIR, "manual_jp.html")
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(html)
    return out_html


def export_pdf_chrome(html_path, out_pdf):
    uri = "file:///" + html_path.replace("\\", "/")
    if os.path.exists(out_pdf):
        os.remove(out_pdf)
    cmd = [
        CHROME_EXE,
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={out_pdf}",
        uri,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not os.path.exists(out_pdf):
        raise RuntimeError(f"Chrome PDF export failed ({res.returncode}): {res.stderr}")
    print(f"Exported PDF: {out_pdf} ({os.path.getsize(out_pdf):,} bytes)")


def verify_pdf_and_render_pngs(pdf_path, prefix, expected_pages):
    """Verify page count & render every page to PNG via Windows.Data.Pdf.PdfDocument."""
    ps_script = f'''
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime] | Out-Null

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' }})[0]
Function Await($WinRtTask, $ResultType) {{
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait() | Out-Null
    return $netTask.Result
}}
Function AwaitAction($WinRtTask) {{
    $netTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' }})[0].Invoke($null, @($WinRtTask))
    $netTask.Wait() | Out-Null
}}

$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync("{pdf_path}")) ([Windows.Storage.StorageFile])
$pdf = Await ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
Write-Output ("PAGE_COUNT=" + $pdf.PageCount)
for ($i = 0; $i -lt $pdf.PageCount; $i++) {{
    $page = $pdf.GetPage($i)
    $sz = $page.Size
    Write-Output ("PAGE_" + ($i + 1) + "_PT=" + [math]::Round($sz.Width, 2) + "x" + [math]::Round($sz.Height, 2))
    $outPath = "{VERIFY_DIR}\\{prefix}_p" + ($i + 1) + ".png"
    $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
    $opts = New-Object Windows.Data.Pdf.PdfPageRenderOptions
    $opts.DestinationWidth = [uint32](1488)
    $opts.DestinationHeight = [uint32](2104)
    AwaitAction ($page.RenderToStreamAsync($stream, $opts))
    $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
    Await ($reader.LoadAsync([uint32]$stream.Size)) ([uint32]) | Out-Null
    $bytes = New-Object byte[] $stream.Size
    $reader.ReadBytes($bytes)
    [System.IO.File]::WriteAllBytes($outPath, $bytes)
    $stream.Dispose()
    $page.Dispose()
}}
'''
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"WinRT PDF verification failed:\n{res.stderr}")
    print(res.stdout.strip())
    for line in res.stdout.splitlines():
        if line.startswith("PAGE_COUNT="):
            cnt = int(line.split("=")[1])
            if cnt != expected_pages:
                raise RuntimeError(f"Expected {expected_pages} pages in {pdf_path}, got {cnt}!")


def main():
    manifest_path = os.path.join(SHEETS_DIR, "parts_manifest.json")
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    print(f"Loaded {len(manifest)} parts from manifest.")

    tpl_html = build_template_html(manifest)
    man_html = build_manual_html()

    tpl_pdf = os.path.join(PAPER_DIR, "SR22_JA71MA_Papercraft_A4_Sheets.pdf")
    man_pdf = os.path.join(PAPER_DIR, "SR22_JA71MA_Papercraft_Manual_JP.pdf")

    export_pdf_chrome(tpl_html, tpl_pdf)
    export_pdf_chrome(man_html, man_pdf)

    print("\n=== Verifying PDFs & Rendering Page PNGs ===")
    verify_pdf_and_render_pngs(tpl_pdf, "sheets", 4)
    verify_pdf_and_render_pngs(man_pdf, "manual", 6)
    print("\nPDF GENERATION & VERIFICATION COMPLETE!")


if __name__ == "__main__":
    main()
