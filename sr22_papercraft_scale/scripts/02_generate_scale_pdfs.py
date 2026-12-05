"""
Generate Print-Ready 4-Page A4 Papercraft Template PDF and 6-Page Japanese Assembly Manual PDF
for the Pattern 2 (1:40 Scale Faceted & High-Strength Skeleton) Cirrus SR22 (JA71MA - CATC).

Inputs:
  - sr22_papercraft_scale/sheets/parts_manifest.json
  - sr22_papercraft_scale/sheets/parts/*.png
  - sr22_papercraft_scale/renders/*.png

Outputs:
  - sr22_papercraft_scale/sheets/template_sheets.html
  - sr22_papercraft_scale/sheets/manual_jp.html
  - sr22_papercraft_scale/SR22_JA71MA_ScaleFacet_A4_Sheets.pdf (4 pages, A4 Portrait 1:1)
  - sr22_papercraft_scale/SR22_JA71MA_ScaleFacet_Manual_JP.pdf  (6 pages, A4 Portrait)
"""

import base64
import json
import math
import os
import subprocess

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
    by `rot_deg` in SVG y-down sheet coordinates and place its rotated
    full bounding box top-left at `(place_x, place_y)` mm.
    """
    all_x = [p[0] for p in part["pts2d"]] + [pt[0] for t in part["tabs"] for pt in t["poly"]]
    all_y = [p[1] for p in part["pts2d"]] + [pt[1] for t in part["tabs"] for pt in t["poly"]]
    max_ly = max(all_y)

    def to_rot(x, y):
        sx, sy = x, max_ly - y
        return rot_pt(sx, sy, rot_deg)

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

    ox, oy = part["canvas_origin_mm"]
    cw, ch = part["canvas_size_mm"]
    img_tl_x, img_tl_y = ox, max_ly - (oy + ch)
    bbox = [place_x, place_y, place_x + (max_rx - min_rx), place_y + (max_ry - min_ry)]

    return {
        "id": part["id"],
        "title_jp": part["title_jp"],
        "is_optional": part["is_optional"],
        "is_skeleton": part.get("is_skeleton", False),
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


def auto_shelf_pack(parts_by_id, rows, start_y=26.0, x_min=11.0, x_max=199.0, col_gap=5.5, row_gap=7.5):
    """Deterministic shelf/column packer with strict A4 bounds and non-overlap checks."""
    placed = []
    cur_y = start_y
    for row in rows:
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
            if cur_x - col_gap > x_max:
                raise RuntimeError(f"Cols overflow X={cur_x - col_gap:.1f} > {x_max}")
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

    is_dark = pid in (
        "P1", "P3a", "P3b", "P3c",
        "G2", "G2-L", "G2-R",
        "G5-L", "G5-L-L", "G5-L-R",
        "G5-R", "G5-R-L", "G5-R-R",
    )
    if is_dark:
        clip_bleed = 0.0
    elif p_xf["is_skeleton"]:
        clip_bleed = 0.45
    else:
        clip_bleed = 0.85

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

    # Clipped artwork raster
    lines.append(
        f'  <g clip-path="url(#{clip_id})">'
        f'<image href="{img_uri}" transform="{p_xf["svg_xform"]}" x="{ix:.4f}" y="{iy:.4f}" width="{iw:.4f}" height="{ih:.4f}" preserveAspectRatio="none" />'
        f'</g>'
    )

    # Glue tabs drawn AFTER clipped artwork so bleed never tints tabs
    for tab in p_xf["tabs"]:
        poly = tab["poly"]
        pts_attr = " ".join(f"{pt[0]:.3f},{pt[1]:.3f}" for pt in poly)
        lines.append(f'  <polygon points="{pts_attr}" fill="#F2F2EE" stroke="none" />')
        for k in range(len(poly) - 1):
            a, b = poly[k], poly[k + 1]
            lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="cut-tab" />')
        f0, f1 = tab["fold_seg"]
        lines.append(f'  <line x1="{f0[0]:.3f}" y1="{f0[1]:.3f}" x2="{f1[0]:.3f}" y2="{f1[1]:.3f}" class="fold-mountain" />')
        edge_len = math.hypot(f1[0] - f0[0], f1[1] - f0[1])
        if tab["target"] and edge_len >= 5.0:
            cx = sum(pt[0] for pt in poly) / len(poly)
            cy = sum(pt[1] for pt in poly) / len(poly)
            ang = math.degrees(math.atan2(f1[1] - f0[1], f1[0] - f0[0]))
            if ang > 90 or ang < -90:
                ang += 180
            fs = 1.8 if edge_len >= 8.5 else 1.4
            lines.append(
                f'  <text x="{cx:.2f}" y="{cy:.2f}" transform="rotate({ang:.1f} {cx:.2f} {cy:.2f})" '
                f'class="tab-lbl" font-size="{fs:.1f}">{tab["target"]}</text>'
            )

    # Interior holes
    for hole in p_xf["holes"]:
        pts_attr = " ".join(f"{pt[0]:.3f},{pt[1]:.3f}" for pt in hole)
        lines.append(f'  <polygon points="{pts_attr}" fill="#FFFFFF" class="cut-main" />')

    # Outer cut edges
    for u, v in p_xf["cut_edges"]:
        a, b = p_xf["pts"][u], p_xf["pts"][v]
        lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="cut-main" />')

    # Fold lines (use lighter dash on dark Prop/Spinner parts)
    for f in p_xf["folds"]:
        a, b = f["p0"], f["p1"]
        if is_dark and f["kind"] == "mountain":
            cls = "fold-mountain-light"
        else:
            cls = "fold-mountain" if f["kind"] == "mountain" else "fold-valley"
        lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="{cls}" />')

    # Knife slits / slots
    for s in p_xf["slits"]:
        if s["kind"] == "slit_line":
            a, b = s["p0"], s["p1"]
            lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="slit-cut" />')
            mx, my = 0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])
            lines.append(f'  <text x="{mx + 2.2:.2f}" y="{my:.2f}" class="slit-lbl">{s["label"]}</text>')
        else:
            poly = s["poly"]
            pts_attr = " ".join(f"{pt[0]:.3f},{pt[1]:.3f}" for pt in poly)
            lines.append(f'  <polygon points="{pts_attr}" fill="#FFFFFF" class="slit-cut" />')
            mx = sum(p[0] for p in poly) / len(poly)
            my = sum(p[1] for p in poly) / len(poly)
            lines.append(f'  <text x="{mx:.2f}" y="{my + 3.2:.2f}" class="slit-lbl">{s["label"]}</text>')

    # Registration ticks
    for tk in p_xf["ticks"]:
        a, b = tk["p0"], tk["p1"]
        lines.append(f'  <line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" class="reg-tick" />')

    # Part ID badge above top-left corner of bbox
    bx0, by0, _, _ = p_xf["bbox"]
    badge_x = bx0
    badge_y = max(19.5, by0 - 1.4)
    opt_tag = " [任意]" if p_xf["is_optional"] else ""
    if p_xf["w"] >= 46.0:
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

    # Sheet 1: Full-length Internal Skeleton (K0-A/B, B1..B5, T2-S, WR1/WR2 ribs)
    s1_placed = auto_shelf_pack(
        parts_by_id,
        rows=[
            [("K0-A", 182.72)],
            [("K0-B", 57.29)],
            [("B1", 0), ("B2", 0), ("B3", 0), ("B4", 0), ("B5", 0)],
            [("T2-S", 0), ("WR1-L", 0), ("WR2-L", 0)],
            [("WR1-R", 0), ("WR2-R", 0)],
        ],
        x_min=11.0, x_max=199.0, start_y=36.0, row_gap=8.0, col_gap=6.0,
    )

    # Sheet 2: Faceted Fuselage Rings & Empennage (F0..F8, T1, T2)
    s2_placed = auto_shelf_pack(
        parts_by_id,
        rows=[
            [("F0", 0), ("F1", 0), ("F2", 0)],
            [("F3", 0), ("F6", 0)],
            [("F4", 0), ("F7", 0), ("F8", 0)],
            {
                "type": "cols",
                "cols": [
                    [("F5", 0), ("T1", 0)],
                    [("T2", 90)],
                ],
            },
        ],
        x_min=10.5, x_max=199.5, start_y=25.5, row_gap=7.2, col_gap=4.5,
    )

    # Sheet 3: Full-Span Dihedral Spar (W0-A/B vertical) & Cuffed Wings (W1..W3 L/R)
    s3_placed = auto_shelf_pack(
        parts_by_id,
        rows=[
            {
                "type": "cols",
                "cols": [
                    [("W0-A", 85)],
                    [("W0-B", 100)],
                    [("W1-L", 25), ("W1-R", 75)],
                    [("W2-L", 95), ("W2-R", 170), ("W3-L", 90), ("W3-R", 30)],
                ],
            }
        ],
        x_min=10.0, x_max=200.0, start_y=25.5, row_gap=6.2, col_gap=3.5,
    )

    # Sheet 4: Propulsion (P0..P3c), Landing Gear (G1..G6-R), Optional Details (D1..D3)
    s4_placed = auto_shelf_pack(
        parts_by_id,
        rows=[
            [("P0", 0), ("P1", 0), ("P3a", 0), ("P3b", 0), ("P3c", 0)],
            [("G1", 0), ("G2", 0), ("G2-L", 0), ("G2-R", 0), ("G3", 0)],
            [("G4-L", 0), ("G5-L", 0), ("G5-L-L", 0), ("G5-L-R", 0), ("G6-L", 0)],
            [("G4-R", 0), ("G5-R", 0), ("G5-R-L", 0), ("G5-R-R", 0), ("G6-R", 0)],
            [("D1-L", 0), ("D1-R", 0), ("D2", 0), ("D3", 0)],
        ],
        x_min=11.0, x_max=199.0, start_y=28.0, row_gap=11.5, col_gap=5.5,
    )

    sheets_meta = [
        ("Sheet 1 / 4", "高剛性 内部骨格一式 (K0キール, B1〜B5隔壁, T2-S尾翼桁, WR翼リブ)", s1_placed, True, False),
        ("Sheet 2 / 4", "多面体 胴体外板・垂直/水平尾翼 (F0〜F8, T1, T2)", s2_placed, False, False),
        ("Sheet 3 / 4", "主翼全幅上反角スパー・カフ付き主翼 (W0〜W3)", s3_placed, False, False),
        ("Sheet 4 / 4", "プロペラ・降着装置・任意ディテール (P・G・D)", s4_placed, False, True),
    ]

    pages_html = []
    for sh_num, sh_title, placed_list, is_sheet1, is_sheet4 in sheets_meta:
        parts_svg = "\n".join(render_part_svg(p, b64_cache) for p in placed_list)

        scale_len = 50.0 if is_sheet1 else 20.0
        scale_lbl = "50 mm スケール確認 (印刷倍率 100% 実寸)" if is_sheet1 else "20 mm 確認"
        scale_x0 = 142.0 if is_sheet1 else 170.0
        scale_ticks = "".join(
            f'<line x1="{scale_x0 + mm:.1f}" y1="12.2" x2="{scale_x0 + mm:.1f}" y2="{15.0 if mm % 10 == 0 else 13.8}" stroke="#1A1A1A" stroke-width="0.25" />'
            for mm in range(0, int(scale_len) + 1, 5)
        )

        extra_svg = ""
        if is_sheet1:
            extra_svg = """
  <g transform="translate(11, 20.5)">
    <rect x="0" y="0" width="188" height="10.5" rx="1.5" fill="#F7F8FA" stroke="#CBD2DC" stroke-width="0.25" />
    <line x1="4" y1="5.2" x2="14" y2="5.2" class="cut-main" />
    <text x="16" y="6.1" class="leg-txt">切取線 (実線)</text>
    <line x1="44" y1="5.2" x2="54" y2="5.2" class="fold-mountain" />
    <text x="56" y="6.1" class="leg-txt">山折り (破線)</text>
    <line x1="84" y1="5.2" x2="94" y2="5.2" class="fold-valley" />
    <text x="96" y="6.1" class="leg-txt">谷折り (一点鎖線)</text>
    <line x1="128" y1="5.2" x2="138" y2="5.2" class="slit-cut" />
    <text x="140" y="6.1" class="leg-txt">切込み線 (赤太線)</text>
  </g>
  <g transform="translate(11, 224)">
    <rect x="0" y="0" width="188" height="44" rx="2.0" fill="#FFFBEB" stroke="#D97706" stroke-width="0.35" />
    <text x="5" y="7.5" font-size="3.1" font-weight="bold" fill="#92400E">【高剛性骨格 (Sheet 1 ＋ Sheet 3 W0桁) の組立ポイント】</text>
    <text x="5" y="14.5" font-size="2.7" fill="#374151">1. K0-A と K0-B の裏面同士を木工用ボンドで全面貼り合わせ、本などで重しをして完全に平らに乾燥させます。</text>
    <text x="5" y="20.5" font-size="2.7" fill="#374151">2. 赤丸印 (Ø20mm) の位置に、尻もち防止用の「1円玉 1枚 (1g)」を両面テープや接着剤でしっかり固定します。</text>
    <text x="5" y="26.5" font-size="2.7" fill="#374151">3. 7箇所の赤太スリットを2枚重ね厚 (~0.8mm) に合わせて丁寧に切り抜き、B1〜B5を90°に組んで十字固定します。</text>
    <text x="5" y="32.5" font-size="2.7" fill="#374151">4. T2-S は中央線で2つ折り貼合して尾部スロットへ、W0-A/B貼合桁は胴体中央へ通し、WR1/WR2翼リブを嵌め込みます。</text>
    <text x="5" y="39.0" font-size="2.6" font-weight="bold" fill="#991B1B">※ この内部骨格は飛行態勢の検討時に「手で持つ強度」を生む要パーツです。200〜220gsmの厚紙使用もおすすめです。</text>
  </g>"""

        if is_sheet4:
            opt_pts = [p for p in placed_list if p["is_optional"]]
            if opt_pts:
                ox0 = min(p["bbox"][0] for p in opt_pts) - 2.5
                oy0 = min(p["bbox"][1] for p in opt_pts) - 9.2
                ox1 = max(p["bbox"][2] for p in opt_pts) + 56.0
                oy1 = max(p["bbox"][3] for p in opt_pts) + 3.0
                extra_svg = f'''
  <rect x="{ox0:.1f}" y="{oy0:.1f}" width="{ox1 - ox0:.1f}" height="{oy1 - oy0:.1f}" rx="2" fill="none" stroke="#8892A0" stroke-width="0.3" stroke-dasharray="2.5,1.5" />
  <text x="{ox0 + 2.5:.1f}" y="{oy0 + 4.2:.1f}" text-anchor="start" font-size="2.5" fill="#4B5563" font-weight="bold">任意ディテール (お好みで追加: D1-L/R ステップ, D2/D3 アンテナ)</text>'''

        svg = f'''<svg width="210mm" height="297mm" viewBox="0 0 210 297" xmlns="http://www.w3.org/2000/svg">
  <rect x="0" y="0" width="210" height="297" fill="#FFFFFF" />
  <!-- Header -->
  <rect x="10" y="7" width="190" height="10.5" fill="#1F2937" rx="1.2" />
  <text x="14" y="12.2" fill="#FFFFFF" font-size="3.4" font-weight="bold">Cirrus SR22 (JA71MA / CATC) 1:40 スケール多面体＆高剛性モデル</text>
  <text x="14" y="15.8" fill="#E5E7EB" font-size="2.5">{sh_num} ｜ {sh_title}</text>
  <rect x="{scale_x0 - 2:.1f}" y="8.2" width="{scale_len + 4:.1f}" height="8.2" fill="#FFFFFF" rx="0.8" />
  <line x1="{scale_x0:.1f}" y1="15.0" x2="{scale_x0 + scale_len:.1f}" y2="15.0" stroke="#1A1A1A" stroke-width="0.35" />
  {scale_ticks}
  <text x="{scale_x0 + 0.5 * scale_len:.1f}" y="11.2" text-anchor="middle" font-size="2.1" fill="#1A1A1A" font-weight="bold">{scale_lbl}</text>
  {extra_svg}
  <!-- Unfolded Parts -->
  {parts_svg}
  <!-- Footer -->
  <line x1="10" y1="288" x2="200" y2="288" stroke="#D1D5DB" stroke-width="0.25" />
  <text x="11" y="292" font-size="2.4" fill="#6B7280">印刷時はプリンタ設定で「実際のサイズ (100%) / 余白調整オフ」を指定してください（推奨 A4 厚紙 160〜220 gsm）。</text>
  <text x="199" y="292" text-anchor="end" font-size="2.6" fill="#374151" font-weight="bold">{sh_num}</text>
</svg>'''
        pages_html.append(f'<div class="page">{svg}</div>')

    html = f'''<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8" />
<title>Cirrus SR22 JA71MA Scale Faceted Papercraft A4 Sheets</title>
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
  .part-badge {{ font-size: 3.1px; font-weight: bold; fill: #111827; }}
  .part-sub {{ font-size: 2.1px; font-weight: normal; fill: #4B5563; }}
  .tab-lbl {{ fill: #4B5563; text-anchor: middle; dominant-baseline: central; }}
  .slit-lbl {{ font-size: 2.2px; font-weight: bold; fill: #D00060; text-anchor: middle; dominant-baseline: central; paint-order: stroke; stroke: #FFFFFF; stroke-width: 0.9px; stroke-linejoin: round; }}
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
    skel_img = img_uri("manual_skeleton.png")
    exploded_img = img_uri("manual_exploded.png")
    s1_img = img_uri("manual_step1_skeleton_fuselage.png")
    s2_img = img_uri("manual_step2_wing_spar_ribs.png")
    s3_img = img_uri("manual_step3_fuselage_skins.png")
    s4_img = img_uri("manual_step4_empennage.png")
    s5_img = img_uri("manual_step5_wings.png")
    s6_img = img_uri("manual_step6_propeller.png")
    s7_img = img_uri("manual_step7_gear_detail.png")
    s8_img = img_uri("manual_step8_complete.png")

    html = f'''<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8" />
<title>Cirrus SR22 (JA71MA) 1:40 スケール多面体ペーパークラフト 組立説明書</title>
<style>
  @page {{ size: 210mm 297mm; margin: 0; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  html, body {{ width: 210mm; background: #fff; color: #1F2937; font-family: "BIZ UDGothic", "Yu Gothic", "Meiryo", sans-serif; font-size: 9.0pt; line-height: 1.48; }}
  .page {{
    width: 210mm; height: 296.8mm; padding: 11.5mm 14mm 11.5mm 14mm;
    overflow: hidden; page-break-after: always; break-after: page;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .page:last-child {{ page-break-after: auto; break-after: auto; }}
  .header-bar {{
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 2px solid #B6120E; padding-bottom: 2.6mm; margin-bottom: 3.5mm;
  }}
  .header-bar h2 {{ font-size: 12.6pt; color: #111827; }}
  .header-bar span {{ font-size: 8.4pt; color: #6B7280; font-weight: bold; }}
  .cover-banner {{
    background: linear-gradient(135deg, #1E293B 0%, #9E110D 100%);
    color: #fff; padding: 6.5mm 7.5mm; border-radius: 3mm; margin-bottom: 3.5mm;
  }}
  .cover-banner .sub {{ font-size: 8.8pt; opacity: 0.92; letter-spacing: 0.4px; }}
  .cover-banner h1 {{ font-size: 18pt; margin: 1.5mm 0; font-weight: 800; }}
  .badges {{ display: flex; gap: 2.5mm; margin-top: 2.8mm; flex-wrap: wrap; }}
  .badge {{ background: rgba(255,255,255,0.16); border: 1px solid rgba(255,255,255,0.38); border-radius: 2mm; padding: 0.9mm 2.6mm; font-size: 8.0pt; font-weight: bold; }}
  .hero-box {{ border: 1px solid #E5E7EB; border-radius: 2.5mm; overflow: hidden; background: #F8FAFC; margin-bottom: 3.5mm; }}
  .hero-box img {{ width: 100%; height: 74mm; object-fit: cover; display: block; }}
  .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 4mm; }}
  .card {{ border: 1px solid #E5E7EB; border-radius: 2.5mm; padding: 3.4mm 4.2mm; background: #FAFAFA; }}
  .card h3 {{ font-size: 9.8pt; color: #9E110D; border-left: 3px solid #B6120E; padding-left: 2.5mm; margin-bottom: 2.0mm; }}
  .warn-box {{ background: #FEF2F2; border: 1.2px solid #FCA5A5; border-radius: 2.5mm; padding: 2.8mm 3.8mm; margin-bottom: 3.2mm; font-size: 8.6pt; }}
  .warn-box strong {{ color: #991B1B; }}
  .tip-box {{ background: #EFF6FF; border: 1px solid #93C5FD; border-radius: 2mm; padding: 2.2mm 3.2mm; font-size: 8.3pt; margin-top: 1.8mm; }}
  .grip-box {{ background: #F0FDF4; border: 1.2px solid #86EFAC; border-radius: 2.2mm; padding: 2.4mm 3.4mm; font-size: 8.2pt; margin-bottom: 2.8mm; }}
  .grip-box strong {{ color: #166534; }}
  ul {{ padding-left: 4.3mm; }}
  li {{ margin-bottom: 1.0mm; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 7.9pt; }}
  th, td {{ border: 1px solid #D1D5DB; padding: 1.2mm 2.0mm; text-align: left; }}
  th {{ background: #F3F4F6; font-weight: bold; color: #111827; }}
  .step-block {{ border: 1px solid #E5E7EB; border-radius: 3mm; padding: 3.6mm; margin-bottom: 4.0mm; background: #FFFFFF; }}
  .step-head {{ display: flex; align-items: center; gap: 3mm; margin-bottom: 2.2mm; }}
  .step-num {{ background: #B6120E; color: #fff; font-weight: bold; font-size: 9.5pt; padding: 0.9mm 3.2mm; border-radius: 2mm; }}
  .step-title {{ font-size: 11.0pt; font-weight: bold; color: #111827; }}
  .step-body {{ display: grid; grid-template-columns: 76mm 1fr; gap: 4.2mm; align-items: start; }}
  .step-img {{ width: 100%; height: 53mm; object-fit: cover; border-radius: 2mm; border: 1px solid #E5E7EB; background: #F8FAFC; }}
  .fig-box {{ border: 1px solid #E5E7EB; border-radius: 2.2mm; background: #F8FAFC; padding: 1.5mm; text-align: center; }}
  .fig-box img {{ width: 100%; object-fit: contain; display: block; }}
  .fig-cap {{ font-size: 7.6pt; color: #4B5563; margin-top: 1mm; font-weight: bold; }}
  .footer {{ border-top: 1px solid #E5E7EB; padding-top: 1.8mm; display: flex; justify-content: space-between; font-size: 7.9pt; color: #6B7280; }}
  .legend-row {{ display: flex; align-items: center; gap: 3mm; margin-bottom: 1.3mm; font-size: 8.4pt; }}
</style>
</head>
<body>

<!-- PAGE 1: COVER, PAPER, TOOLS & BASICS -->
<div class="page">
  <div>
    <div class="cover-banner">
      <div class="sub">航空大学校 (CATC) 訓練機仕様 ｜ 1:40 実機プロポーション・多面体（ローポリ）＆ 高剛性骨格版</div>
      <h1>Cirrus SR22 (JA71MA) ペーパークラフト 組立説明書</h1>
      <div class="badges">
        <span class="badge">難易度：中級（大人向け）</span>
        <span class="badge">完成実寸 (1:40)：全幅 約29.2cm × 全長 約19.8cm × 全高 約6.8cm</span>
        <span class="badge">特徴：実機平面形維持＋強固な十字内部骨格</span>
        <span class="badge">型紙：A4 × 4枚（全55パーツ）</span>
      </div>
    </div>

    <div class="hero-box">
      <img src="{hero_img}" alt="完成イメージ" />
    </div>

    <div class="warn-box">
      <strong>印刷時のご注意：</strong> 型紙PDF（<code>SR22_JA71MA_ScaleFacet_A4_Sheets.pdf</code>）は必ず <strong>A4用紙に「実際のサイズ（倍率100%）」</strong> で印刷してください（「用紙に合わせる」で縮小すると部品や1円玉マークが合わなくなります）。1枚目の右上にある <strong>50mmスケール</strong> を定規で実測確認してください。
    </div>

    <div class="grid-2">
      <div class="card">
        <h3>推奨用紙と用意する道具</h3>
        <ul>
          <li><strong>推奨用紙：</strong>A4 マット紙・ケント紙・クラフト専用紙（<strong>坪量 160〜200 gsm</strong>）。<br/>★ 手に持って飛行態勢を検討する場合は、骨格用の <strong>Sheet 1 と Sheet 3（W0桁）を 200〜220 gsm の厚紙</strong> にするとさらに頑丈になります。</li>
          <li><strong>刃物：</strong>デザインナイフ（切込み線用）＋ よく切れるハサミ・カッター</li>
          <li><strong>筋付け：</strong>定規 ＋ インクの切れたボールペンや鉄筆（角出しに必須）</li>
          <li><strong>接着剤：</strong>木工用ボンド（速乾タイプ）またはクラフト用ボンド</li>
          <li><strong>重し・ピンセット・爪楊枝・1円玉 1枚（1g）</strong></li>
        </ul>
      </div>
      <div class="card">
        <h3>多面体造形のコツと線の見方</h3>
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
        <ul style="margin-top: 1.5mm;">
          <li><strong>多面体ファセットの折り方：</strong>胴体や翼の山折り破線は丸めず、<strong>定規をあててシャープな折れ線</strong>を作ると、実機シルエットを保ったまま面構造の剛性が高まります。</li>
        </ul>
      </div>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 1:40 スケール多面体版 組立説明書</span><span>1 / 6</span></div>
</div>

<!-- PAGE 2: SKELETON ARCHITECTURE, PLANFORM, GRIP GUIDE & PARTS TABLE -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>内部骨格・全体構成図・保持ガイド ＆ 部品一覧</h2>
      <span>PAGE 2 / 6</span>
    </div>

    <div class="grid-2" style="margin-bottom: 2.6mm;">
      <div class="fig-box">
        <img src="{skel_img}" style="height: 49mm;" alt="高剛性内部骨格" />
        <div class="fig-cap">高剛性 内部十字骨格（K0背骨＋B1〜B5隔壁＋W0桁＋WR翼リブ＋T2-S尾翼桁）</div>
      </div>
      <div class="fig-box">
        <img src="{exploded_img}" style="height: 49mm;" alt="全体展開図" />
        <div class="fig-cap">全55パーツ 構成展開図（内部骨格を芯にして外板を被せる構造）</div>
      </div>
    </div>

    <div class="grid-2" style="margin-bottom: 2.6mm;">
      <div class="fig-box">
        <img src="{top_img}" style="height: 36mm;" alt="真上平面図" />
        <div class="fig-cap">実機 1:40 上面フォルム（NASAカフ段差翼＋しぼり胴体）</div>
      </div>
      <div class="fig-box">
        <img src="{side_l_img}" style="height: 36mm;" alt="左側面図" />
        <div class="fig-cap">側面プロポーション・5.5°上反角＆3点姿勢バランス</div>
      </div>
    </div>

    <div class="grip-box">
      <strong>【飛行態勢（ピッチ・バンク・ヨー）検討時の推奨保持ポイント】</strong><br/>
      手に持って様々な飛行姿勢を確認する際は、<strong>「主翼付け根（W1内側）と胴体中央下面（B2〜B4・W0交差部）」を親指と指先で支える／つまむ</strong>ように持ってください。内部の <strong>2枚重ねW0主翼桁＋K0背骨キール＋隔壁</strong> が荷重を受け止めるため外板が凹みません。（翼端W3・尾翼T2・車輪カバーG1/G4だけを持つと変形する恐れがあります）
    </div>

    <table>
      <thead>
        <tr>
          <th>型紙</th><th>部品記号</th><th>部品名</th><th>主な作業内容・構造上の役割</th>
        </tr>
      </thead>
      <tbody>
        <tr><td>Sheet 1</td><td>K0-A/B, B1〜B5</td><td>背骨キール・隔壁5枚</td><td>機首〜垂直尾翼まで一体の背骨＋8角形隔壁5枚（K0鼻先に1円玉を接着）</td></tr>
        <tr><td>Sheet 1</td><td>T2-S, WR1/WR2</td><td>水平尾翼桁・翼リブ4枚</td><td>T2-Sは2つ折り水平尾翼の芯。WR1(段差位置)/WR2はW0桁に直交差込</td></tr>
        <tr><td>Sheet 2</td><td>F0〜F8</td><td>機首面〜多面体胴体外板</td><td>8角形多面体スキン。F4に主翼桁スリット、F7に水平尾翼スロットあり</td></tr>
        <tr><td>Sheet 2</td><td>T1, T2</td><td>垂直尾翼・水平尾翼</td><td>T1はK0垂直尾翼骨へ被せて固定（CATC紋章・71）。T2はT2-S/F7を包む</td></tr>
        <tr><td>Sheet 3</td><td>W0-A, W0-B</td><td>全幅256mm 主翼スパー</td><td>左右貫通2枚重ね。5.5°上反角を保持し両翼を手持ち荷重から守る要</td></tr>
        <tr><td>Sheet 3</td><td>W1/W2/W3 (L/R)</td><td>カフ付き多面体主翼</td><td>6面体翼型。W1-W2間の実機特有の段差、上昇翼端W3、JA71MA表記</td></tr>
        <tr><td>Sheet 4</td><td>P0, P1, P3a〜c</td><td>背板・8面スピナー・3翅</td><td>8面体一体コーン(P1)＋10°/130°/250°位置合わせの黒白2本線プロペラ</td></tr>
        <tr><td>Sheet 4</td><td>G1〜G6-R, D1〜D3</td><td>降着装置・任意詳細</td><td>スピードシュー(G1/G4)・車輪・支柱、任意ステップ/上下アンテナ</td></tr>
      </tbody>
    </table>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 1:40 スケール多面体版 組立説明書</span><span>2 / 6</span></div>
</div>

<!-- PAGE 3: STEP 1 & STEP 2 -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>組立手順 STEP 1 〜 STEP 2（高剛性 内部骨格を最初に組む）</h2>
      <span>PAGE 3 / 6</span>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 1</span><span class="step-title">背骨キール（K0-A/B）・隔壁（B1〜B5）・尾翼桁（T2-S）の組立</span></div>
      <div class="step-body">
        <img class="step-img" src="{s1_img}" alt="STEP 1" />
        <div>
          <ul>
            <li><strong>① K0キール貼り合わせ：</strong><strong>K0-A</strong> と <strong>K0-B</strong> を切り出し、裏面同士を外周ズレなく全面接着し、本などで重しをして完全に平らに乾かします（垂直尾翼の芯まで一体になった強い背骨になります）。</li>
            <li><strong>② 7つの切込み加工：</strong>K0上にある <strong>B1〜B5・W0・T2-S</strong> の赤枠スリット（2枚厚対応）をデザインナイフで丁寧に切り抜きます。</li>
            <li><strong>③ 隔壁B1〜B5とT2-Sの組込み：</strong>各隔壁の「K0」スリットを使い、K0へ90度直角に差し込んで接着します（小さい4つのタブは外板を後から支えるために少し折っておきます）。<strong>T2-S</strong> は中央線で2つ折り貼合し、尾部のT2-Sスリットに通して水平に接着します。</li>
          </ul>
          <div class="tip-box">
            <strong>【重要】尻もち防止のおもり（1円玉）：</strong>K0先端側面に描かれた <strong>赤い円（Ø20mm）に「1円玉 1枚（1g）」</strong> をボンドまたは両面テープで貼り付けてください。実機位置の主脚に対して機首がしっかり接地します。
          </div>
        </div>
      </div>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 2</span><span class="step-title">全幅主翼スパー（W0-A/B）の貼合・貫通と翼リブ（WR1/WR2）の差込み</span></div>
      <div class="step-body">
        <img class="step-img" src="{s2_img}" alt="STEP 2" />
        <div>
          <ul>
            <li><strong>① 全幅桁の積層：</strong>Sheet 3 の <strong>W0-A</strong> と <strong>W0-B</strong> を裏面全面ボンドでズレなく貼り合わせ、平らに圧着乾燥させます（左右翼端付近まで届く256mm高剛性ビームになります）。中央下にある「F4底」タブは後程外板へ接着するため少し折り目をつけておきます。</li>
            <li><strong>② K0への貫通固定：</strong><strong>K0の「W0」スロット</strong> に W0桁を水平対称になるよう差し込み、交差部をたっぷりボンドで補強固定します。両端が左右とも同じ高さ（5.5°上反角）になっているか机の上で確認します。</li>
            <li><strong>③ 翼リブ4枚の差込み：</strong>W0の左右4箇所の縦スリットに、<strong>WR1-L/R</strong>（段差カフ位置）と <strong>WR2-L/R</strong>（外側）を直交差込みして接着します。これで機体全体の強固な骨組みが完成です。</li>
          </ul>
        </div>
      </div>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 1:40 スケール多面体版 組立説明書</span><span>3 / 6</span></div>
</div>

<!-- PAGE 4: STEP 3 & STEP 4 -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>組立手順 STEP 3 〜 STEP 4（多面体胴体外板と尾翼の被覆）</h2>
      <span>PAGE 4 / 6</span>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 3</span><span class="step-title">多面体胴体外板（F0〜F8）の折り曲げと骨格への被覆</span></div>
      <div class="step-body">
        <img class="step-img" src="{s3_img}" alt="STEP 3" />
        <div>
          <ul>
            <li><strong>① スリット開口＆シャープな筋付け：</strong>組む前に <strong>F4</strong>（主翼桁用）と <strong>F7</strong>（水平尾翼用）の赤太線／赤枠をナイフで貫通させます。F1〜F7にある8面体の <strong>山折り破線（グレー）</strong> は定規をあてて軽く折り癖をつけ、キレのある多面体リングにします。</li>
            <li><strong>② 前部（F0〜F4）を骨格へ装着：</strong><strong>F4</strong> のスリットに W0桁を通しながら K0・B2・B3 周囲に巻き、底面を接着します（この時W0中央下のタブもF4内底面へ接着すると極めて強固になります）。続いて前方へ <strong>F3→F2→F1</strong> を K0・B1（1円玉ごと）を包み込むように連結し、機首前面 <strong>F0</strong> で閉じます。</li>
            <li><strong>③ 後部（F5〜F8）の連結：</strong>K0後方・B4・B5を包みながら <strong>F5→F6→F7</strong> を連結します。側面の <strong>赤・黒S字ラインと「JA71MA」</strong> が滑らかに繋がるよう位置を揃え、最後に後端 <strong>F8</strong> を貼ります（K0の垂直尾翼骨が上面から突き出します）。</li>
          </ul>
        </div>
      </div>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 4</span><span class="step-title">水平尾翼（T2）と垂直尾翼（T1）の装着（骨格と一体化）</span></div>
      <div class="step-body">
        <img class="step-img" src="{s4_img}" alt="STEP 4" />
        <div>
          <ul>
            <li><strong>① 水平尾翼 (T2)：</strong>後縁を山折りにし、内部の <strong>T2-S（水平尾翼桁）</strong> と F7側面の根元を挟み込むように両端・前縁タブを閉じ接着します。T2-Sが左右貫通しているため、傾きのない水平尾翼に仕上がります。</li>
            <li><strong>② 垂直尾翼 (T1)：</strong>後縁を山折りにして背鰭〜前縁形状を整え、上部から突き出ている <strong>K0の垂直尾翼背骨</strong> にスポッと被せます。背骨両面にもボンドを塗ってから背鰭・前縁・下部サドルタブを F6/F7上面＆F8後面に密着させれば、指でつまんでも捻じれない垂直尾翼が完成します。</li>
          </ul>
          <div class="tip-box">
            <strong>正面＆背面チェック：</strong>機首正面から見て垂直尾翼が真上90°、水平尾翼が左右水平に直交していることを乾く前に微調整してください。
          </div>
        </div>
      </div>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 1:40 スケール多面体版 組立説明書</span><span>4 / 6</span></div>
</div>

<!-- PAGE 5: STEP 5 & STEP 6 -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>組立手順 STEP 5 〜 STEP 6（カフ付き主翼とプロペラの装着）</h2>
      <span>PAGE 5 / 6</span>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 5</span><span class="step-title">NASA段差カフ付き多面体主翼（W1・W2・W3 L/R）の装着</span></div>
      <div class="step-body">
        <img class="step-img" src="{s5_img}" alt="STEP 5" />
        <div>
          <ul>
            <li><strong>① 6面体翼の成形：</strong><strong>W1-L/R（内側）・W2-L/R（外側）・W3-L/R（翼端）</strong> の山折り破線を定規で軽く折り、立体的な多面体翼型にして後縁タブを貼り合わせます。</li>
            <li><strong>② 内翼 W1 の差込み：</strong>胴体から突き出す W0桁・WR1リブの上へ <strong>W1-L（左）・W1-R（右）</strong> を奥まで差し込み、根元ののこぎり状タブを胴体側面（F3〜F5）へ隙間なく密着接着します（黒の滑り止めウォークパッドが上側です）。</li>
            <li><strong>③ 外翼 W2（段差カフ）と翼端 W3 の装着：</strong>W0・WR2リブの上へ <strong>W2-L/R</strong> を差し込み W1外端のタブと接着します。実機SR22の特徴である <strong>前縁が前へ一段飛び出す「NASAカフ段差」</strong> が再現されます。最後に上向きに跳ね上がる <strong>W3-L（左・赤灯）／W3-R（右・緑灯）</strong> を取り付けて両翼完成です。</li>
          </ul>
          <div class="tip-box">
            <strong>文字向き確認：</strong>右主翼の上面と左主翼の下面に「JA71MA」が正立して読めるように配置されます。
          </div>
        </div>
      </div>
    </div>

    <div class="step-block">
      <div class="step-head"><span class="step-num">STEP 6</span><span class="step-title">3翅プロペラ（P3a〜c）と8面体スピナー（P0・P1）</span></div>
      <div class="step-body">
        <img class="step-img" src="{s6_img}" alt="STEP 6" />
        <div>
          <ul>
            <li><strong>① 3枚ブレード作成：</strong><strong>P3a / P3b / P3c</strong> を先端の白破線で2つ折りに貼り合わせ、両面黒・白2本線入りのプロペラを作ります（根元タブを90度起こします）。</li>
            <li><strong>② スピナー背板へ接着：</strong><strong>P0（円板）</strong> の3本の赤い基準線（10°・130°・250°）に合わせて根元タブを接着します（白い2本線側が前縁/回転方向です）。</li>
            <li><strong>③ 8面体スピナーコーン (P1)：</strong><strong>P1</strong> の8本の折り線に沿ってシャープな8角錐を作り、羽根の上からP0へ被せて接着した後、機首前面 <strong>F0</strong> 中央の基準枠へ取り付けます。</li>
          </ul>
        </div>
      </div>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 1:40 スケール多面体版 組立説明書</span><span>5 / 6</span></div>
</div>

<!-- PAGE 6: STEP 7, STEP 8 & TROUBLESHOOTING -->
<div class="page">
  <div>
    <div class="header-bar">
      <h2>組立手順 STEP 7 〜 STEP 8（降着装置・完成チェック・Q&A）</h2>
      <span>PAGE 6 / 6</span>
    </div>

    <div class="step-block" style="margin-bottom: 3.4mm;">
      <div class="step-head"><span class="step-num">STEP 7</span><span class="step-title">スピードシュー・ホイールパンツ（G1/G4）とタイヤ・支柱の組立</span></div>
      <div class="step-body">
        <img class="step-img" src="{s7_img}" alt="STEP 7" />
        <div>
          <ul>
            <li><strong>① ドラムタイヤ：</strong><strong>G2</strong>（前輪）と <strong>G5-L/R</strong>（主輪）を輪にし、両側面円盤（赤ハブが前輪、銀ハブが主輪）の小タブを貼り合わせてドラム状にします。</li>
            <li><strong>② 多面体ホイールパンツ：</strong><strong>G1</strong>（前）と <strong>G4-L/R</strong>（主）の折り線に沿って折り下げ、流線型カバーの形に貼り合わせます。</li>
            <li><strong>③ タイヤと支柱の固定：</strong>カバー下開口部にタイヤを半分収めて接着し、三角柱に折った支柱 <strong>G3・G6-L/R</strong> をカバー上部に接合します。</li>
          </ul>
        </div>
      </div>
    </div>

    <div class="step-block" style="margin-bottom: 3.4mm;">
      <div class="step-head"><span class="step-num">STEP 8</span><span class="step-title">脚の取付・3点接地チェック・任意ディテール（D1〜D3）</span></div>
      <div class="step-body">
        <img class="step-img" src="{s8_img}" alt="STEP 8" />
        <div>
          <ul>
            <li><strong>① 機体への装着：</strong>主脚（G4/G5/G6）は左右主翼下面の楕円マークへ、前脚（G1/G2/G3）は F2下面のマークへ角度を揃えてしっかり接着します。</li>
            <li><strong>② 3点接地チェック：</strong>平らな机の上で、前輪と左右主輪の3点が同時に接地して水平・直立に立つか乾く前に微調整してください。</li>
            <li><strong>③ 任意ディテール：</strong>お好みで乗降ステップ（<strong>D1-L/R</strong>）、屋根COMアンテナ（<strong>D2</strong>）、下面アンテナ（<strong>D3</strong>）を2つ折りにして取り付けて完成です！</li>
          </ul>
        </div>
      </div>
    </div>

    <div class="card" style="padding: 2.8mm 3.8mm;">
      <h3 style="margin-bottom: 1.4mm;">飛行態勢検討・仕上げ・よくある質問（Q&A）</h3>
      <ul style="font-size: 8.1pt;">
        <li><strong>Q. 手に持って旋回・上昇などの姿勢を検討する際、どこを持てば良いですか？</strong> → Page 2記載のとおり <strong>主翼の付け根内側〜胴体下面のW0桁付近</strong> を持ってください。内部の十字骨格に直接荷重が乗り、外板を傷めず安定した操作ができます。</li>
        <li><strong>Q. 機体が後ろに傾いて尻もちをつきます。</strong> → STEP 1 の <strong>K0先端の1円玉（1g）</strong> が抜けているか軽いためです。鼻先内部に粘土等を少量足すと確実に前輪が接地します。</li>
        <li><strong>Q. 多面体の角や切口の白い紙断面が気になります。</strong> → 接着前に赤・黒パーツの紙断面をカラーペンで軽く塗る（コバ塗り）と、引き締まった仕上がりになります。</li>
      </ul>
    </div>
  </div>
  <div class="footer"><span>Cirrus SR22 (JA71MA) 1:40 スケール多面体版 組立説明書</span><span>6 / 6</span></div>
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

    tpl_pdf = os.path.join(PAPER_DIR, "SR22_JA71MA_ScaleFacet_A4_Sheets.pdf")
    man_pdf = os.path.join(PAPER_DIR, "SR22_JA71MA_ScaleFacet_Manual_JP.pdf")

    export_pdf_chrome(tpl_html, tpl_pdf)
    export_pdf_chrome(man_html, man_pdf)

    print("\n=== Verifying PDFs & Rendering Page PNGs ===")
    verify_pdf_and_render_pngs(tpl_pdf, "sheets", 4)
    verify_pdf_and_render_pngs(man_pdf, "manual", 6)
    print("\nPATTERN 2 PDF GENERATION & VERIFICATION COMPLETE!")


if __name__ == "__main__":
    main()
