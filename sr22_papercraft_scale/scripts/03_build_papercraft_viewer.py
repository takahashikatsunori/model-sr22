"""
Build standalone single-file HTML mobile-friendly 3D Interactive Papercraft Assembly Viewer
for GitHub Pages: `sr22_papercraft_viewer.html` at the repository root.

Includes BOTH patterns:
  - Pattern 2 (Default): 1:40 Scale Faceted & High-Strength Skeleton (55 parts, 25 stages)
  - Pattern 1: Deformed Chibi Model (45 parts, 18 stages)

Inputs:
  - sr22_anime_studio/vendor/three-bundle.js
  - sr22_papercraft_scale/sheets/parts_manifest.json + parts/*.png
  - sr22_papercraft/sheets/parts_manifest.json + parts/*.png

Output:
  - sr22_papercraft_viewer.html
"""

import base64
import json
import os
import re

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCALE_DIR = os.path.dirname(SCRIPT_DIR)
REPO_DIR = os.path.dirname(SCALE_DIR)
DEFORM_DIR = os.path.join(REPO_DIR, "sr22_papercraft")
THREE_JS_PATH = os.path.join(REPO_DIR, "sr22_anime_studio", "vendor", "three-bundle.js")
OUT_HTML = os.path.join(REPO_DIR, "sr22_papercraft_viewer.html")

FLAT_COLORS = {
    "flat_bulkhead": "#dfd6be",   # Warm kraft cardstock (matches Blender skeleton)
    "flat_spar": "#dfd6be",
    "flat_white": "#fafafc",
    "flat_spinner": "#1d2026",
    "flat_tire_tread": "#22252a",
}

SCALE_STAGES = [
    {
        "step": 1,
        "name": "背骨キール貼合 ＋ 1円玉おもり",
        "parts": ["K0-A", "K0-B"],
        "tip": "K0-AとK0-Bを裏面全面ボンドで貼り合わせて平らに乾燥。先端の赤丸(Ø20mm)に1円玉(1g)を固定します。",
        "slide": {"K0-A": [-18, 0, 0], "K0-B": [18, 0, 0]},
        "cam": [55, 22, 1.15],
        "showCoin": True,
    },
    {
        "step": 1,
        "name": "前部隔壁 B1・B2 の差込み",
        "parts": ["B1", "B2"],
        "tip": "K0の赤スリットを開口し、前側2箇所へB1・B2を90°直角に差し込み接着（小タブは後で外板を支えます）。",
        "slide": {"B1": [0, 0, 32], "B2": [0, 0, 36]},
        "cam": [52, 24, 1.2],
    },
    {
        "step": 1,
        "name": "中央〜後部隔壁 B3〜B5 の差込み",
        "parts": ["B3", "B4", "B5"],
        "tip": "K0残り3箇所のスリットへB3・B4・B5を90°直角に差し込み、機軸が真っ直ぐか確認します。",
        "slide": {"B3": [0, 0, 36], "B4": [0, 0, 30], "B5": [0, 0, 24]},
        "cam": [125, 25, 1.15],
    },
    {
        "step": 1,
        "name": "水平尾翼内蔵スパー (T2-S)",
        "parts": ["T2-S"],
        "tip": "T2-Sを中央線で2つ折り貼合し、K0尾部のT2-Sスリットへ左右均等に水平貫通させます。",
        "slide": {"T2-S": [55, 0, 0]},
        "cam": [138, 28, 1.2],
    },
    {
        "step": 2,
        "name": "全幅256mm 主翼上反角スパー",
        "parts": ["W0-A", "W0-B"],
        "tip": "Sheet 3のW0-A/Bを裏面貼合し、K0のW0スロットへ貫通。左右5.5°の上反角と水平を確認します。",
        "slide": {"W0-A": [0, -14, 34], "W0-B": [0, 14, 34]},
        "cam": [28, 30, 1.15],
    },
    {
        "step": 2,
        "name": "主翼段差リブ WR1 (NASAカフ位置)",
        "parts": ["WR1-L", "WR1-R"],
        "tip": "W0内側スリットへWR1-L/Rを直交差込み固定。ここが実機特有の翼前縁段差の芯になります。",
        "slide": {"WR1-L": [0, 0, 22], "WR1-R": [0, 0, 22]},
        "cam": [35, 32, 1.15],
    },
    {
        "step": 2,
        "name": "主翼外側リブ WR2（十字骨格完成）",
        "parts": ["WR2-L", "WR2-R"],
        "tip": "W0外側スリットへWR2-L/Rを差込み固定。手持ち飛行態勢検討に耐える高剛性骨格が完成します！",
        "slide": {"WR2-L": [0, 0, 20], "WR2-R": [0, 0, 20]},
        "cam": [38, 34, 1.1],
    },
    {
        "step": 3,
        "name": "胴体中央外板 F4（主翼桁スリット）",
        "parts": ["F4"],
        "tip": "事前にF4左右のW0赤スリットを開口。8面体を山折りし、W0を通しながらB2〜B3周囲へ巻き接着します。",
        "slide": {"F4": [0, 0, -45]},
        "cam": [42, 18, 1.2],
    },
    {
        "step": 3,
        "name": "胴体前部3・風防 (F3)",
        "parts": ["F3"],
        "tip": "8面体折り線に定規でシャープに折り癖をつけ、F4前端タブへ隙間なく連結します（透視ONで内部確認可）。",
        "slide": {"F3": [0, -35, 0]},
        "cam": [42, 22, 1.25],
    },
    {
        "step": 3,
        "name": "胴体前部2・カウル後 (F2)",
        "parts": ["F2"],
        "tip": "B1付近を包みながらF3前端へ連結。上面の赤ラインと左右の「71」がズレないよう合印を揃えます。",
        "slide": {"F2": [0, -40, 0]},
        "cam": [45, 22, 1.25],
    },
    {
        "step": 3,
        "name": "機首カウル F1 ＆ 前面キャップ F0",
        "parts": ["F1", "F0"],
        "tip": "1円玉を貼ったK0鼻先ごとF1で包み、最後に機首前面F0を貼り付けて前部胴体を閉じます。",
        "slide": {"F1": [0, -42, 0], "F0": [0, -58, 0]},
        "cam": [36, 18, 1.25],
    },
    {
        "step": 3,
        "name": "胴体後部1・後窓 (F5)",
        "parts": ["F5"],
        "tip": "側面の赤・黒S字ラインが滑らかに繋がるようにF4後端へ連結します。",
        "slide": {"F5": [0, 35, 0]},
        "cam": [115, 20, 1.2],
    },
    {
        "step": 3,
        "name": "胴体後部2・JA71MA (F6)",
        "parts": ["F6"],
        "tip": "B4〜B5を包みながらF5後端へ連結。JA71MAの文字とS字ラインの繋がりを両側面で確認します。",
        "slide": {"F6": [0, 42, 0]},
        "cam": [122, 18, 1.2],
    },
    {
        "step": 3,
        "name": "胴体後部3・尾翼スロット F7 ＆ 後端 F8",
        "parts": ["F7", "F8"],
        "tip": "F7左右のT2赤枠を事前開口。T2-Sを通しながらF6後端へ連結しF8で閉じます（K0垂直尾翼骨が出ます）。",
        "slide": {"F7": [0, 48, 0], "F8": [0, 65, 0]},
        "cam": [132, 20, 1.25],
    },
    {
        "step": 4,
        "name": "水平尾翼 (T2)",
        "parts": ["T2"],
        "tip": "後縁を山折りにし、内部のT2-S桁とF7根元を挟み込むように接着。機体正面から水平を確認します。",
        "slide": {"T2": [0, 42, 0]},
        "cam": [142, 24, 1.25],
    },
    {
        "step": 4,
        "name": "垂直尾翼・ラダー (T1 / CATC紋章)",
        "parts": ["T1"],
        "tip": "後縁を折り、突き出ているK0の垂直尾翼背骨へ真上からスポッと被せて接着します（捻じれない強構造）。",
        "slide": {"T1": [0, 0, 45]},
        "cam": [130, 22, 1.25],
    },
    {
        "step": 5,
        "name": "主翼内側 W1（左右）",
        "parts": ["W1-L", "W1-R"],
        "tip": "6面体翼型に折り後縁を接着。W0桁・WR1リブへ差し込み、根元タブを胴体側面へ密着します（黒パッド上側）。",
        "slide": {"W1-L": [45, 0, 4], "W1-R": [-45, 0, 4]},
        "cam": [36, 30, 1.15],
    },
    {
        "step": 5,
        "name": "主翼外側・NASA段差カフ W2（左右）",
        "parts": ["W2-L", "W2-R"],
        "tip": "W0・WR2リブへ差し込みW1外端と接着。SR22特有の「前縁が一段前に出るNASAカフ段差」を確認します。",
        "slide": {"W2-L": [65, 0, 6], "W2-R": [-65, 0, 6]},
        "cam": [34, 34, 1.1],
    },
    {
        "step": 5,
        "name": "上昇ウイングチップ W3（左右）",
        "parts": ["W3-L", "W3-R"],
        "tip": "上向きに跳ね上がる翼端W3をW2外端へ接着します（左翼が赤灯、右翼が緑灯です）。",
        "slide": {"W3-L": [55, 0, 10], "W3-R": [-55, 0, 10]},
        "cam": [42, 32, 1.12],
    },
    {
        "step": 6,
        "name": "スピナー背板 P0 ＆ 3翅プロペラ",
        "parts": ["P0", "P3a", "P3b", "P3c"],
        "tip": "P3a/b/cを白破線で2つ折り貼合し、P0の赤い3本基準線(10°/130°/250°)へ根元タブを接着します。",
        "slide": {
            "P0": [0, -35, 0],
            "P3a": [4, -42, 22],
            "P3b": [18, -42, -15],
            "P3c": [-22, -42, -8],
        },
        "cam": [24, 16, 1.25],
    },
    {
        "step": 6,
        "name": "8面体スピナーコーン (P1)",
        "parts": ["P1"],
        "tip": "8本の折り線に沿って8角錐を作り、羽根の上からP0へ被せて接着した後、機首前面F0中央へ固定します。",
        "slide": {"P1": [0, -52, 0]},
        "cam": [28, 16, 1.25],
    },
    {
        "step": 7,
        "name": "前脚ユニット（タイヤ・パンツ・支柱）",
        "parts": ["G2", "G2-L", "G2-R", "G1", "G3"],
        "tip": "赤ハブタイヤ(G2)をG1パンツに収め、三角柱支柱G3を上部に付けてF2下面マークへ装着します。",
        "slide": {
            "G3": [0, -10, -24],
            "G1": [0, -14, -36],
            "G2": [0, -14, -48],
            "G2-L": [10, -14, -48],
            "G2-R": [-10, -14, -48],
        },
        "cam": [42, -8, 1.25],
    },
    {
        "step": 7,
        "name": "左主脚ユニット",
        "parts": ["G5-L", "G5-L-L", "G5-L-R", "G4-L", "G6-L"],
        "tip": "銀ハブタイヤ(G5-L)をG4-Lパンツに収め、G6-L支柱で左主翼下面の楕円マークへ接着します。",
        "slide": {
            "G6-L": [14, 0, -22],
            "G4-L": [20, 0, -34],
            "G5-L": [20, 0, -46],
            "G5-L-L": [30, 0, -46],
            "G5-L-R": [10, 0, -46],
        },
        "cam": [46, -12, 1.25],
    },
    {
        "step": 7,
        "name": "右主脚ユニット（3点接地確認）",
        "parts": ["G5-R", "G5-R-L", "G5-R-R", "G4-R", "G6-R"],
        "tip": "同様に右主脚を右主翼下面マークへ装着。平らな面で3輪同時接地＆水平直立になるよう微調整します。",
        "slide": {
            "G6-R": [-14, 0, -22],
            "G4-R": [-20, 0, -34],
            "G5-R": [-20, 0, -46],
            "G5-R-L": [-10, 0, -46],
            "G5-R-R": [-30, 0, -46],
        },
        "cam": [-46, -12, 1.25],
    },
    {
        "step": 8,
        "name": "任意ディテール・完成！",
        "parts": ["D1-L", "D1-R", "D2", "D3"],
        "tip": "乗降ステップ(D1-L/R)・屋根COMアンテナ(D2)・下面アンテナ(D3)を追加して完成！飛行態勢検討時は主翼付け根〜W0胴体下面を持ってください。",
        "slide": {
            "D1-L": [24, 6, -10],
            "D1-R": [-24, 6, -10],
            "D2": [0, 0, 28],
            "D3": [0, 8, -22],
        },
        "cam": [42, 22, 1.12],
    },
]

DEFORMED_STAGES = [
    {
        "step": 1,
        "name": "胴体中央 F4（主翼桁スリット開口）",
        "parts": ["F4"],
        "tip": "組む前にF4左右側面の赤太線スリットをデザインナイフで開口し、軽く丸めて底面ののりしろを接着します。",
        "slide": {"F4": [0, 0, -30]},
        "cam": [44, 22, 1.25],
    },
    {
        "step": 1,
        "name": "胴体前部3・風防 F3 ＆ 隔壁 B2",
        "parts": ["F3", "B2"],
        "tip": "F3を丸めてF4前端へ連結し、境目(Y=-17)内側から隔壁B2を差し込んで断面を保持します。",
        "slide": {"F3": [0, -32, 0], "B2": [0, -18, 28]},
        "cam": [44, 22, 1.25],
    },
    {
        "step": 1,
        "name": "胴体前部2 F2 ＆ 隔壁 B1（おもり設置）",
        "parts": ["F2", "B1"],
        "tip": "F2を連結する前にB1前面またはF1〜F2内底面へ「1円玉1枚(1g)」をテープでしっかり固定してください。",
        "slide": {"F2": [0, -36, 0], "B1": [0, -24, 26]},
        "cam": [44, 22, 1.25],
    },
    {
        "step": 1,
        "name": "機首カウル F1 ＆ 前面 F0",
        "parts": ["F1", "F0"],
        "tip": "F1を丸めてF2前端へ連結し、機首前面キャップF0を貼り付けて前部胴体を閉じます。",
        "slide": {"F1": [0, -40, 0], "F0": [0, -56, 0]},
        "cam": [36, 18, 1.25],
    },
    {
        "step": 2,
        "name": "主翼上反角スパー W0-A/B（F4貫通）",
        "parts": ["W0-A", "W0-B"],
        "tip": "W0-AとW0-Bを裏面貼合し、F4の左右スリットへ貫通。中央下の足タブを外へ折りF4内底面へ接着します。",
        "slide": {"W0-A": [0, -10, 32], "W0-B": [0, 10, 32]},
        "cam": [34, 30, 1.15],
    },
    {
        "step": 3,
        "name": "胴体後部1 F5 ＆ 隔壁 B3",
        "parts": ["F5", "B3"],
        "tip": "F5を丸めてF4後方へ連結（境目Y=+24に隔壁B3を挿入）。側面のS字ラインを滑らかに揃えます。",
        "slide": {"F5": [0, 32, 0], "B3": [0, 20, 26]},
        "cam": [118, 22, 1.2],
    },
    {
        "step": 3,
        "name": "胴体後部2・JA71MA (F6)",
        "parts": ["F6"],
        "tip": "JA71MAの文字と赤・黒S字ラインが段差なく繋がるようにF5後端へ接着します。",
        "slide": {"F6": [0, 38, 0]},
        "cam": [124, 18, 1.2],
    },
    {
        "step": 3,
        "name": "胴体後部3 F7（尾翼スロット）＆ 後端 F8",
        "parts": ["F7", "F8"],
        "tip": "F7左右の水平尾翼用赤枠を事前開口。F6後方へ連結し後端F8で閉じます。",
        "slide": {"F7": [0, 44, 0], "F8": [0, 58, 0]},
        "cam": [132, 22, 1.25],
    },
    {
        "step": 4,
        "name": "水平尾翼 (T2)（F7左右貫通）",
        "parts": ["T2"],
        "tip": "T2をF7スロットに左右貫通させ、正面から水平を確認して付け根を接着します。",
        "slide": {"T2": [48, 12, 0]},
        "cam": [140, 24, 1.25],
    },
    {
        "step": 4,
        "name": "垂直尾翼・ラダー (T1 / CATC紋章)",
        "parts": ["T1"],
        "tip": "下部サドルタブを外側へ折り、F6・F7上面およびF8後面へ垂直になるよう接着します。",
        "slide": {"T1": [0, 16, 42]},
        "cam": [128, 22, 1.25],
    },
    {
        "step": 5,
        "name": "左右主翼 W1-L/R（W0スパーへ差込み）",
        "parts": ["W1-L", "W1-R"],
        "tip": "W0スパーにW1-L/Rを差し込み、根元タブを胴体側面(F3〜F5)へ隙間なく接着します。",
        "slide": {"W1-L": [44, 0, 4], "W1-R": [-44, 0, 4]},
        "cam": [36, 30, 1.15],
    },
    {
        "step": 5,
        "name": "左右ウイングチップ W2-L/R",
        "parts": ["W2-L", "W2-R"],
        "tip": "W1外端タブにW2-L（左・赤灯）とW2-R（右・緑灯）を被せて接着します。",
        "slide": {"W2-L": [52, 0, 8], "W2-R": [-52, 0, 8]},
        "cam": [40, 32, 1.15],
    },
    {
        "step": 6,
        "name": "スピナー背板 P0 ＆ 3翅プロペラ",
        "parts": ["P0", "P3a", "P3b", "P3c"],
        "tip": "P3a/b/cを2つ折り貼合し、P0の赤い3基準線(10°/130°/250°)へ根元タブを接着します。",
        "slide": {
            "P0": [0, -32, 0],
            "P3a": [4, -40, 20],
            "P3b": [18, -40, -14],
            "P3c": [-20, -40, -8],
        },
        "cam": [24, 16, 1.25],
    },
    {
        "step": 6,
        "name": "オジーブスピナー (P1基部＋P2先端)",
        "parts": ["P1", "P2"],
        "tip": "P1円錐台とP2先端コーンを連結してP0上へ被せ、F0中央へ取り付けます。",
        "slide": {"P1": [0, -44, 0], "P2": [0, -56, 0]},
        "cam": [28, 16, 1.25],
    },
    {
        "step": 7,
        "name": "前脚ユニット",
        "parts": ["G1", "G2", "G2-L", "G2-R", "G3"],
        "tip": "G2タイヤをG1スピードシューへ半分収め、支柱G3でF2下面へ装着します。",
        "slide": {
            "G3": [0, -10, -24],
            "G1": [0, -14, -36],
            "G2": [0, -14, -48],
            "G2-L": [10, -14, -48],
            "G2-R": [-10, -14, -48],
        },
        "cam": [42, -8, 1.25],
    },
    {
        "step": 7,
        "name": "左主脚ユニット",
        "parts": ["G4-L", "G5-L", "G5-L-L", "G5-L-R", "G6-L"],
        "tip": "G5-LタイヤをG4-Lカバーへ収め、G6-L支柱で左主翼下面へ接着します。",
        "slide": {
            "G6-L": [14, 0, -22],
            "G4-L": [20, 0, -34],
            "G5-L": [20, 0, -46],
            "G5-L-L": [30, 0, -46],
            "G5-L-R": [10, 0, -46],
        },
        "cam": [46, -12, 1.25],
    },
    {
        "step": 7,
        "name": "右主脚ユニット（3点接地確認）",
        "parts": ["G4-R", "G5-R", "G5-R-L", "G5-R-R", "G6-R"],
        "tip": "右主脚を装着し、平らな面で3輪が同時に接地するよう調整します。",
        "slide": {
            "G6-R": [-14, 0, -22],
            "G4-R": [-20, 0, -34],
            "G5-R": [-20, 0, -46],
            "G5-R-L": [-10, 0, -46],
            "G5-R-R": [-30, 0, -46],
        },
        "cam": [-46, -12, 1.25],
    },
    {
        "step": 8,
        "name": "任意ディテール・完成！",
        "parts": ["D1-L", "D1-R", "D2", "D3"],
        "tip": "ステップ(D1-L/R)や上下アンテナ(D2/D3)を仕上げに付けてデフォルメSR22の完成です！",
        "slide": {
            "D1-L": [24, 6, -10],
            "D1-R": [-24, 6, -10],
            "D2": [0, 0, 26],
            "D3": [0, 8, -20],
        },
        "cam": [42, 22, 1.12],
    },
]


def escape_script(js_text: str) -> str:
    return re.sub(r"</script", r"<\/script", js_text, flags=re.IGNORECASE)


def pack_model_dataset(key: str, base_dir: str, stages: list, meta: dict) -> dict:
    manifest_path = os.path.join(base_dir, "sheets", "parts_manifest.json")
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    manifest_ids = [p["id"] for p in manifest]
    stage_part_ids = [pid for st in stages for pid in st["parts"]]
    if len(stage_part_ids) != len(set(stage_part_ids)):
        raise RuntimeError(f"[{key}] Duplicate part IDs in stages!")
    if set(stage_part_ids) != set(manifest_ids):
        missing = set(manifest_ids) - set(stage_part_ids)
        extra = set(stage_part_ids) - set(manifest_ids)
        raise RuntimeError(f"[{key}] Stage mismatch! missing={missing}, extra={extra}")

    parts_out = {}
    png_count = 0
    png_bytes = 0
    for p in manifest:
        pid = p["id"]
        v_flat = [round(val, 2) for pt in p["verts3d"] for val in pt]
        t_flat = [int(idx) for tri in p["tris"] for idx in tri]
        ox, oy = p["canvas_origin_mm"]
        cw, ch = p["canvas_size_mm"]
        pts2d = p["pts2d"]
        uv_flat = []
        for u_mm, v_mm in pts2d:
            uv_flat.append(round((u_mm - ox) / cw, 5))
            uv_flat.append(round((v_mm - oy) / ch, 5))

        mode = p["art_mode"]
        is_skel = bool(p.get("is_skeleton", pid.startswith(("B", "W0", "K0", "T2-S", "WR"))))
        entry = {
            "id": pid,
            "title": p["title_jp"],
            "sheet": int(p["sheet"]),
            "step": int(p["step"]),
            "skel": is_skel,
            "opt": bool(p["is_optional"]),
            "mode": mode,
            "off": [round(float(x), 2) for x in p["manual_offset"]],
            "v": v_flat,
            "t": t_flat,
            "uv": uv_flat,
        }

        if mode in FLAT_COLORS:
            entry["col"] = FLAT_COLORS[mode]
        else:
            tex_path = p["tex_path"]
            if not os.path.exists(tex_path):
                alt = os.path.join(base_dir, "sheets", "parts", f"{pid}.png")
                tex_path = alt
            with open(tex_path, "rb") as tf:
                raw = tf.read()
            png_count += 1
            png_bytes += len(raw)
            entry["tex"] = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")

        parts_out[pid] = entry

    print(
        f"[{key}] {len(parts_out)} parts, {len(stages)} stages | "
        f"embedded PNGs: {png_count} ({png_bytes / 1024:.1f} KB raw)"
    )
    return {
        "key": key,
        "meta": meta,
        "parts": parts_out,
        "stages": stages,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="theme-color" content="#182233" />
  <title>Cirrus SR22 (JA71MA) ペーパークラフト 3D組立ビューア</title>
  <style>
    :root {
      --bg-top: #edf3f9;
      --bg-bot: #c7d4e4;
      --hud-dark: rgba(18, 28, 45, 0.88);
      --sheet-bg: rgba(255, 255, 255, 0.94);
      --accent: #c81e1a;
      --accent-soft: #fde8e8;
      --text-main: #0f172a;
      --text-sub: #475569;
      --border: rgba(15, 23, 42, 0.12);
      --safe-t: env(safe-area-inset-top, 0px);
      --safe-b: env(safe-area-inset-bottom, 0px);
      --safe-l: env(safe-area-inset-left, 0px);
      --safe-r: env(safe-area-inset-right, 0px);
    }
    * {
      box-sizing: border-box;
      margin: 0;
      padding: 0;
      -webkit-tap-highlight-color: transparent;
      user-select: none;
    }
    html, body {
      width: 100%;
      height: 100%;
      overflow: hidden;
      background: radial-gradient(circle at 50% 35%, var(--bg-top) 0%, var(--bg-bot) 100%);
      font-family: "Hiragino Kaku Gothic ProN", "Yu Gothic UI", "BIZ UDGothic", system-ui, -apple-system, sans-serif;
      color: var(--text-main);
      touch-action: none;
    }
    #stage-canvas {
      position: fixed;
      inset: 0;
      width: 100%;
      height: 100%;
      display: block;
      touch-action: none;
      cursor: grab;
    }
    #stage-canvas:active {
      cursor: grabbing;
    }

    /* TOP HUD */
    .top-hud {
      position: fixed;
      top: calc(8px + var(--safe-t));
      left: calc(10px + var(--safe-l));
      right: calc(10px + var(--safe-r));
      display: flex;
      flex-direction: column;
      gap: 6px;
      pointer-events: none;
      z-index: 20;
    }
    .top-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      flex-wrap: wrap;
    }
    .pill-group {
      display: inline-flex;
      background: var(--hud-dark);
      backdrop-filter: blur(10px);
      -webkit-backdrop-filter: blur(10px);
      border-radius: 999px;
      padding: 3px;
      border: 1px solid rgba(255, 255, 255, 0.16);
      box-shadow: 0 4px 14px rgba(15, 23, 42, 0.22);
      pointer-events: auto;
    }
    .model-btn {
      border: none;
      background: transparent;
      color: #cbd5e1;
      font-size: 11.5px;
      font-weight: 700;
      padding: 6px 11px;
      border-radius: 999px;
      cursor: pointer;
      white-space: nowrap;
      transition: background 0.15s, color 0.15s;
    }
    .model-btn.active {
      background: var(--accent);
      color: #ffffff;
      box-shadow: 0 1px 6px rgba(200, 30, 26, 0.5);
    }
    .hud-actions {
      display: flex;
      gap: 6px;
      pointer-events: auto;
    }
    .icon-pill {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      border: 1px solid rgba(15, 23, 42, 0.12);
      background: rgba(255, 255, 255, 0.9);
      backdrop-filter: blur(8px);
      -webkit-backdrop-filter: blur(8px);
      color: var(--text-main);
      font-size: 11.5px;
      font-weight: 700;
      padding: 6px 10px;
      border-radius: 999px;
      cursor: pointer;
      text-decoration: none;
      box-shadow: 0 3px 10px rgba(15, 23, 42, 0.14);
      white-space: nowrap;
    }
    .chip-strip {
      display: flex;
      gap: 5px;
      overflow-x: auto;
      scrollbar-width: none;
      padding-bottom: 2px;
      pointer-events: auto;
    }
    .chip-strip::-webkit-scrollbar { display: none; }
    .chip {
      flex: 0 0 auto;
      border: 1px solid rgba(15, 23, 42, 0.14);
      background: rgba(255, 255, 255, 0.86);
      backdrop-filter: blur(8px);
      -webkit-backdrop-filter: blur(8px);
      color: #1e293b;
      font-size: 11px;
      font-weight: 700;
      padding: 5px 10px;
      border-radius: 999px;
      cursor: pointer;
      box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
      white-space: nowrap;
    }
    .chip.on {
      background: #1e293b;
      color: #ffffff;
      border-color: #1e293b;
    }
    .chip.xray.on {
      background: #0369a1;
      border-color: #0369a1;
      color: #ffffff;
    }

    /* FLOATING INSPECTOR TOAST */
    .inspector-toast {
      position: fixed;
      top: calc(86px + var(--safe-t));
      left: 50%;
      transform: translateX(-50%) translateY(-8px);
      background: rgba(15, 23, 42, 0.92);
      color: #f8fafc;
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 600;
      display: flex;
      align-items: center;
      gap: 8px;
      max-width: calc(100vw - 24px);
      box-shadow: 0 6px 18px rgba(15, 23, 42, 0.28);
      opacity: 0;
      pointer-events: none;
      transition: opacity 0.18s ease, transform 0.18s ease;
      z-index: 25;
      white-space: nowrap;
    }
    .inspector-toast.visible {
      opacity: 1;
      transform: translateX(-50%) translateY(0);
      pointer-events: auto;
    }
    .inspector-badge {
      background: var(--accent);
      color: #fff;
      padding: 1px 7px;
      border-radius: 999px;
      font-weight: 800;
      font-size: 11px;
    }
    .inspector-title {
      overflow: hidden;
      text-overflow: ellipsis;
    }

    /* FLOATING ZOOM CLUSTER (RIGHT) */
    .zoom-cluster {
      position: fixed;
      right: calc(10px + var(--safe-r));
      bottom: calc(238px + var(--safe-b));
      display: flex;
      flex-direction: column;
      gap: 6px;
      z-index: 20;
      transition: bottom 0.2s ease;
    }
    .zoom-cluster.compact {
      bottom: calc(106px + var(--safe-b));
    }
    .zoom-btn {
      width: 40px;
      height: 40px;
      border-radius: 12px;
      border: 1px solid var(--border);
      background: rgba(255, 255, 255, 0.9);
      backdrop-filter: blur(8px);
      -webkit-backdrop-filter: blur(8px);
      color: #0f172a;
      font-size: 17px;
      font-weight: 800;
      display: flex;
      align-items: center;
      justify-content: center;
      box-shadow: 0 3px 10px rgba(15, 23, 42, 0.15);
      cursor: pointer;
    }
    .zoom-btn:active {
      transform: scale(0.94);
      background: #e2e8f0;
    }

    /* HINT WATERMARK */
    .gesture-hint {
      position: fixed;
      left: calc(10px + var(--safe-l));
      bottom: calc(242px + var(--safe-b));
      background: rgba(15, 23, 42, 0.62);
      color: #f8fafc;
      font-size: 10px;
      padding: 4px 8px;
      border-radius: 999px;
      pointer-events: none;
      z-index: 15;
      backdrop-filter: blur(4px);
      -webkit-backdrop-filter: blur(4px);
      transition: opacity 0.35s ease, bottom 0.2s ease;
    }
    .gesture-hint.hidden { opacity: 0; }
    .gesture-hint.compact { bottom: calc(106px + var(--safe-b)); }

    /* BOTTOM CONTROL SHEET */
    .bottom-sheet {
      position: fixed;
      left: calc(8px + var(--safe-l));
      right: calc(8px + var(--safe-r));
      bottom: calc(8px + var(--safe-b));
      max-width: 720px;
      margin: 0 auto;
      background: var(--sheet-bg);
      backdrop-filter: blur(14px);
      -webkit-backdrop-filter: blur(14px);
      border: 1px solid rgba(255, 255, 255, 0.85);
      border-radius: 18px;
      padding: 10px 12px 10px;
      box-shadow: 0 10px 32px rgba(15, 23, 42, 0.22);
      z-index: 30;
      display: flex;
      flex-direction: column;
      gap: 7px;
    }
    .stage-head {
      display: flex;
      align-items: center;
      gap: 7px;
    }
    .step-tag {
      flex: 0 0 auto;
      background: var(--accent);
      color: #ffffff;
      font-size: 10.5px;
      font-weight: 800;
      padding: 3px 8px;
      border-radius: 6px;
      letter-spacing: 0.03em;
    }
    .stage-title {
      flex: 1 1 auto;
      font-size: 13.5px;
      font-weight: 800;
      color: var(--text-main);
      line-height: 1.25;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .stage-count {
      flex: 0 0 auto;
      font-size: 11.5px;
      font-weight: 800;
      color: var(--text-sub);
      background: #f1f5f9;
      padding: 3px 8px;
      border-radius: 999px;
      font-variant-numeric: tabular-nums;
    }
    .collapse-btn {
      flex: 0 0 auto;
      width: 28px;
      height: 28px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: #f8fafc;
      color: #334155;
      font-size: 13px;
      font-weight: 800;
      cursor: pointer;
    }
    .sheet-details {
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .bottom-sheet.collapsed .sheet-details {
      display: none;
    }
    .part-chips {
      display: flex;
      align-items: center;
      gap: 5px;
      overflow-x: auto;
      scrollbar-width: none;
    }
    .part-chips::-webkit-scrollbar { display: none; }
    .sheet-badge {
      flex: 0 0 auto;
      background: #e2e8f0;
      color: #334155;
      font-size: 10.5px;
      font-weight: 700;
      padding: 2px 7px;
      border-radius: 5px;
    }
    .pchip {
      flex: 0 0 auto;
      border: 1px solid rgba(200, 30, 26, 0.35);
      background: var(--accent-soft);
      color: #991b1b;
      font-size: 11px;
      font-weight: 800;
      padding: 2px 8px;
      border-radius: 999px;
      cursor: pointer;
    }
    .pchip:active { transform: scale(0.95); }
    .stage-tip {
      font-size: 11.8px;
      color: #334155;
      line-height: 1.42;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }
    .slider-grid {
      display: flex;
      flex-direction: column;
      gap: 5px;
    }
    .slider-row {
      display: grid;
      grid-template-columns: 54px 1fr auto;
      align-items: center;
      gap: 8px;
      font-size: 11px;
      font-weight: 700;
      color: var(--text-sub);
    }
    input[type="range"] {
      width: 100%;
      height: 22px;
      accent-color: var(--accent);
      cursor: pointer;
      touch-action: pan-x;
    }
    .replay-btn {
      border: 1px solid var(--border);
      background: #f8fafc;
      color: #1e293b;
      font-size: 10.5px;
      font-weight: 700;
      padding: 3px 8px;
      border-radius: 999px;
      cursor: pointer;
      white-space: nowrap;
    }
    .nav-bar {
      display: grid;
      grid-template-columns: 42px 1fr 44px 1.25fr 66px;
      gap: 6px;
      align-items: center;
    }
    .nav-btn {
      height: 42px;
      border-radius: 12px;
      border: 1px solid var(--border);
      background: #f1f5f9;
      color: var(--text-main);
      font-size: 13px;
      font-weight: 800;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 4px;
    }
    .nav-btn:disabled {
      opacity: 0.4;
      cursor: default;
    }
    .nav-btn:not(:disabled):active {
      transform: scale(0.97);
    }
    .nav-btn.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
      box-shadow: 0 4px 12px rgba(200, 30, 26, 0.28);
    }
    .nav-btn.primary:disabled {
      opacity: 0.92;
      background: #16a34a;
      border-color: #16a34a;
      color: #ffffff;
      box-shadow: 0 4px 12px rgba(22, 163, 74, 0.25);
    }
    .nav-btn.play.active {
      background: #1e293b;
      color: #ffffff;
    }

    /* STAGE LIST DRAWER */
    .drawer-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(15, 23, 42, 0.48);
      backdrop-filter: blur(3px);
      -webkit-backdrop-filter: blur(3px);
      z-index: 50;
      opacity: 0;
      pointer-events: none;
      transition: opacity 0.2s ease;
    }
    .drawer-backdrop.open {
      opacity: 1;
      pointer-events: auto;
    }
    .drawer {
      position: fixed;
      left: 0;
      right: 0;
      bottom: 0;
      max-width: 720px;
      margin: 0 auto;
      max-height: 78vh;
      background: #ffffff;
      border-radius: 20px 20px 0 0;
      padding: 14px 14px calc(16px + var(--safe-b));
      z-index: 55;
      transform: translateY(105%);
      transition: transform 0.24s cubic-bezier(0.22, 1, 0.36, 1);
      display: flex;
      flex-direction: column;
      gap: 10px;
      box-shadow: 0 -10px 34px rgba(15, 23, 42, 0.28);
      touch-action: pan-y;
    }
    .drawer.open {
      transform: translateY(0);
    }
    .drawer-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-bottom: 1px solid #e2e8f0;
      padding-bottom: 8px;
    }
    .drawer-head h2 {
      font-size: 15px;
      font-weight: 800;
    }
    .drawer-links {
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
    }
    .drawer-link {
      font-size: 11px;
      font-weight: 700;
      color: #1e293b;
      background: #f1f5f9;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      padding: 6px 9px;
      text-decoration: none;
    }
    .drawer-list {
      overflow-y: auto;
      -webkit-overflow-scrolling: touch;
      display: flex;
      flex-direction: column;
      gap: 6px;
      padding-right: 2px;
      touch-action: pan-y;
    }
    .stage-item {
      border: 1px solid #e2e8f0;
      background: #f8fafc;
      border-radius: 12px;
      padding: 9px 10px;
      display: flex;
      align-items: center;
      gap: 9px;
      cursor: pointer;
      text-align: left;
    }
    .stage-item.current {
      border-color: var(--accent);
      background: #fff5f5;
    }
    .stage-item.done {
      border-color: #cbd5e1;
      background: #ffffff;
    }
    .st-num {
      flex: 0 0 auto;
      width: 26px;
      height: 26px;
      border-radius: 8px;
      background: #e2e8f0;
      color: #334155;
      font-size: 11.5px;
      font-weight: 800;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .stage-item.current .st-num {
      background: var(--accent);
      color: #ffffff;
    }
    .stage-item.done .st-num {
      background: #16a34a;
      color: #ffffff;
    }
    .st-meta {
      flex: 1 1 auto;
      min-width: 0;
    }
    .st-name {
      font-size: 12.5px;
      font-weight: 800;
      color: #0f172a;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .st-parts {
      font-size: 10.5px;
      color: #64748b;
      margin-top: 1px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    /* COMPACT LANDSCAPE FOR MOBILE */
    @media (orientation: landscape) and (max-height: 520px) {
      .bottom-sheet {
        left: calc(8px + var(--safe-l));
        right: auto;
        width: 335px;
        margin: 0;
      }
      .zoom-cluster {
        bottom: calc(14px + var(--safe-b));
      }
      .gesture-hint {
        left: 355px;
        bottom: calc(14px + var(--safe-b));
      }
    }
  </style>
</head>
<body>
  <canvas id="stage-canvas"></canvas>

  <header class="top-hud">
    <div class="top-row">
      <div class="pill-group" role="tablist" aria-label="モデル切替">
        <button class="model-btn active" id="btn-scale" data-model="scale">1:40 スケール (55)</button>
        <button class="model-btn" id="btn-deformed" data-model="deformed">デフォルメ (45)</button>
      </div>
      <div class="hud-actions">
        <a class="icon-pill" id="btn-pdf-open" href="./sr22_papercraft_scale/SR22_JA71MA_ScaleFacet_A4_Sheets.pdf" target="_blank" rel="noopener">📄 型紙PDF</a>
        <a class="icon-pill" href="./index.html">🏠</a>
      </div>
    </div>
    <div class="chip-strip">
      <button class="chip xray" id="tog-xray">👁 透視</button>
      <button class="chip on" id="tog-edges">輪郭線</button>
      <button class="chip on" id="tog-focus">自動追従</button>
      <button class="chip" data-view="active">🎯 注目</button>
      <button class="chip" data-view="iso">全体</button>
      <button class="chip" data-view="top">真上</button>
      <button class="chip" data-view="side">横</button>
      <button class="chip" data-view="front">正面</button>
      <button class="chip" data-view="bottom">裏側</button>
    </div>
  </header>

  <div class="inspector-toast" id="inspector-toast">
    <span class="inspector-badge" id="insp-id">K0-A</span>
    <span class="inspector-title" id="insp-title">胴体〜尾翼 背骨キール</span>
  </div>

  <div class="gesture-hint" id="gesture-hint">指1本:回転 ／ ピンチ:拡大縮小 ／ 2本指:移動 ／ タップ:部品名</div>

  <div class="zoom-cluster" id="zoom-cluster">
    <button class="zoom-btn" id="btn-zoom-in" title="拡大">＋</button>
    <button class="zoom-btn" id="btn-zoom-out" title="縮小">－</button>
    <button class="zoom-btn" id="btn-focus-now" title="現在の部品にズーム">🎯</button>
    <button class="zoom-btn" id="btn-reset-view" title="全体表示へ戻る">↺</button>
  </div>

  <section class="bottom-sheet" id="bottom-sheet">
    <div class="stage-head">
      <span class="step-tag" id="ui-step">STEP 1</span>
      <span class="stage-title" id="ui-title">背骨キール貼合 ＋ 1円玉おもり</span>
      <span class="stage-count" id="ui-count">1 / 25</span>
      <button class="collapse-btn" id="btn-collapse" title="説明をたたむ">▾</button>
    </div>

    <div class="sheet-details">
      <div class="part-chips" id="ui-part-chips"></div>
      <div class="stage-tip" id="ui-tip"></div>
      <div class="slider-grid">
        <div class="slider-row">
          <span>段階移動</span>
          <input type="range" id="rng-stage" min="0" max="24" value="0" />
          <span id="lbl-step-pct">4%</span>
        </div>
        <div class="slider-row">
          <span>差込位置</span>
          <input type="range" id="rng-explode" min="0" max="100" value="0" />
          <button class="replay-btn" id="btn-replay">差込アニメ ↻</button>
        </div>
      </div>
    </div>

    <div class="nav-bar">
      <button class="nav-btn" id="btn-first" title="最初の段階へ">⏮</button>
      <button class="nav-btn" id="btn-prev">◀ 戻る</button>
      <button class="nav-btn play" id="btn-play" title="自動再生 / 停止">▶</button>
      <button class="nav-btn primary" id="btn-next">次へ ▶</button>
      <button class="nav-btn" id="btn-list">☰ 一覧</button>
    </div>
  </section>

  <div class="drawer-backdrop" id="drawer-backdrop"></div>
  <aside class="drawer" id="stage-drawer" aria-hidden="true">
    <div class="drawer-head">
      <h2 id="drawer-title">組立ステップ一覧 (1:40 スケール版)</h2>
      <button class="collapse-btn" id="btn-drawer-close">✕</button>
    </div>
    <div class="drawer-links" id="drawer-links"></div>
    <div class="drawer-list" id="drawer-list"></div>
  </aside>

  <script>
/*__THREE_BUNDLE__*/
  </script>
  <script>
  window.SR22_VIEWER_DATA = /*__VIEWER_DATA__*/;
  </script>
  <script>
  (function () {
    "use strict";
    const THREE = window.THREE;
    const OrbitControls = window.OrbitControls;
    const DATA = window.SR22_VIEWER_DATA;

    const SCALE = 0.01; // 100 mm = 1.0 Three.js unit
    function blToThree(x, y, z) {
      return new THREE.Vector3(x * SCALE, z * SCALE, -y * SCALE);
    }

    const canvas = document.getElementById("stage-canvas");
    const renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
      powerPreference: "high-performance",
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.NoToneMapping;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, window.innerWidth / window.innerHeight, 0.04, 40);
    camera.position.set(2.35, 1.45, 2.35);

    const controls = new OrbitControls(camera, canvas);
    controls.enableDamping = true;
    controls.dampingFactor = 0.085;
    controls.minDistance = 0.25;
    controls.maxDistance = 16.0;
    controls.enablePan = true;
    controls.target.set(0, 0.34, 0.05);
    if (THREE.TOUCH) {
      controls.touches = {
        ONE: THREE.TOUCH.ROTATE,
        TWO: THREE.TOUCH.DOLLY_PAN,
      };
    }

    // Studio multi-directional lights (including bottom bounce for underside inspection)
    const hemiLight = new THREE.HemisphereLight(0xffffff, 0xb8c4d4, 1.15);
    scene.add(hemiLight);

    const keyLight = new THREE.DirectionalLight(0xfffaf2, 1.05);
    keyLight.position.set(2.8, 4.5, 3.6);
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0xdce8f8, 0.6);
    fillLight.position.set(-3.2, 2.4, -2.8);
    scene.add(fillLight);

    const bottomLight = new THREE.DirectionalLight(0xffffff, 0.45);
    bottomLight.position.set(0.2, -3.5, 0.8);
    scene.add(bottomLight);

    // Subtle ground reference grid at Y = 0
    const grid = new THREE.GridHelper(3.4, 17, 0x64748b, 0x94a3b8);
    grid.material.transparent = true;
    grid.material.opacity = 0.28;
    grid.material.depthWrite = false;
    scene.add(grid);

    const rootGroup = new THREE.Group();
    scene.add(rootGroup);

    // State
    let currentModelKey = "scale";
    let currentStageIdx = 0;
    let explodeManual = 0.0;
    let xrayOn = false;
    let edgesOn = true;
    let autoFocusOn = true;
    let autoPlaying = false;
    let playTimer = 0;
    let slideAnimT = 1.0; // 0 -> 1 over slideAnimDuration
    let slideAnimStart = 0;
    const SLIDE_ANIM_MS = 850;

    let camTween = null; // { startPos, endPos, startTgt, endTgt, t0, dur }
    let hintHidden = false;
    let inspectedId = null;

    const modelGroups = {};
    const edgeNormalMat = new THREE.LineBasicMaterial({
      color: 0x1e293b,
      transparent: true,
      opacity: 0.36,
    });
    const edgeActiveMat = new THREE.LineBasicMaterial({
      color: 0xff3b0a,
      transparent: true,
      opacity: 0.96,
    });

    function createCoinTexture() {
      const c = document.createElement("canvas");
      c.width = 128;
      c.height = 128;
      const ctx = c.getContext("2d");
      ctx.fillStyle = "#d5dbe3";
      ctx.fillRect(0, 0, 128, 128);
      ctx.strokeStyle = "#94a3b8";
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.arc(64, 64, 56, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = "#475569";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = "bold 42px sans-serif";
      ctx.fillText("1円", 64, 58);
      ctx.font = "bold 18px sans-serif";
      ctx.fillText("1g おもり", 64, 92);
      const tex = new THREE.CanvasTexture(c);
      tex.colorSpace = THREE.SRGBColorSpace;
      return tex;
    }

    function createPartGeometry(p) {
      const verts = p.v;
      const uvs = p.uv;
      const tris = p.t;
      const triCount = tris.length / 3;
      const posArr = new Float32Array(triCount * 9);
      const uvArr = new Float32Array(triCount * 6);
      for (let i = 0; i < tris.length; i++) {
        const vi = tris[i];
        const x = verts[vi * 3];
        const y = verts[vi * 3 + 1];
        const z = verts[vi * 3 + 2];
        posArr[i * 3] = x * SCALE;
        posArr[i * 3 + 1] = z * SCALE;
        posArr[i * 3 + 2] = -y * SCALE;
        uvArr[i * 2] = uvs[vi * 2];
        uvArr[i * 2 + 1] = uvs[vi * 2 + 1];
      }
      const geom = new THREE.BufferGeometry();
      geom.setAttribute("position", new THREE.BufferAttribute(posArr, 3));
      geom.setAttribute("uv", new THREE.BufferAttribute(uvArr, 2));
      geom.computeVertexNormals();
      geom.computeBoundingBox();
      geom.computeBoundingSphere();
      return geom;
    }

    function buildModelScene(key) {
      const ds = DATA[key];
      const group = new THREE.Group();
      const partsMap = {};
      const pickables = [];

      // Map partId -> stage index & explicit slide
      const stageOfPart = {};
      const slideOfPart = {};
      ds.stages.forEach((st, idx) => {
        st.parts.forEach((pid) => {
          stageOfPart[pid] = idx;
          if (st.slide && st.slide[pid]) {
            slideOfPart[pid] = st.slide[pid];
          }
        });
      });

      Object.keys(ds.parts).forEach((pid) => {
        const p = ds.parts[pid];
        const geom = createPartGeometry(p);
        const matParams = {
          roughness: 0.78,
          metalness: 0.04,
          side: THREE.DoubleSide,
          polygonOffset: true,
          polygonOffsetFactor: 1,
          polygonOffsetUnits: 1,
          transparent: false,
          opacity: 1.0,
        };
        if (p.tex) {
          const img = new Image();
          const tex = new THREE.Texture(img);
          tex.colorSpace = THREE.SRGBColorSpace;
          tex.flipY = true;
          tex.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
          img.onload = function () {
            tex.needsUpdate = true;
          };
          img.src = p.tex;
          matParams.map = tex;
        } else {
          matParams.color = new THREE.Color(p.col || "#fafafc");
        }
        const mat = new THREE.MeshStandardMaterial(matParams);
        const mesh = new THREE.Mesh(geom, mat);
        mesh.userData.partId = pid;
        mesh.userData.stageIdx = stageOfPart[pid];

        const edgeGeo = new THREE.EdgesGeometry(geom, 11);
        const edgeNormal = new THREE.LineSegments(edgeGeo, edgeNormalMat);
        const edgeActive = new THREE.LineSegments(edgeGeo, edgeActiveMat);
        edgeActive.visible = false;
        edgeActive.renderOrder = 2;
        mesh.add(edgeNormal);
        mesh.add(edgeActive);

        const sv = slideOfPart[pid] || p.off || [0, 0, 20];
        const slideVec = blToThree(sv[0], sv[1], sv[2]);

        group.add(mesh);
        pickables.push(mesh);
        partsMap[pid] = {
          meta: p,
          mesh,
          mat,
          edgeNormal,
          edgeActive,
          slideVec,
          stageIdx: stageOfPart[pid],
        };
      });

      // Add 1-yen coin ballast helper mesh to Scale model
      let coinMesh = null;
      if (key === "scale") {
        const coinGeo = new THREE.CylinderGeometry(0.10, 0.10, 0.014, 28);
        const coinMat = new THREE.MeshStandardMaterial({
          map: createCoinTexture(),
          roughness: 0.35,
          metalness: 0.55,
        });
        coinMesh = new THREE.Mesh(coinGeo, coinMat);
        coinMesh.rotation.z = Math.PI / 2;
        const basePos = blToThree(1.3, -60.5, 29.5);
        coinMesh.position.copy(basePos);
        coinMesh.userData.basePos = basePos.clone();
        coinMesh.userData.slideVec = blToThree(26, 0, 0);
        coinMesh.userData.stageIdx = 0;
        group.add(coinMesh);
      }

      rootGroup.add(group);
      return {
        key,
        ds,
        group,
        partsMap,
        pickables,
        coinMesh,
      };
    }

    modelGroups.scale = buildModelScene("scale");
    modelGroups.deformed = buildModelScene("deformed");
    modelGroups.deformed.group.visible = false;

    function activeModel() {
      return modelGroups[currentModelKey];
    }

    function currentExplodeFactor() {
      if (slideAnimT < 1.0) {
        // Ease-out cubic from 1.0 -> 0.0, combined with manual slider
        const animRem = 1.0 - Math.pow(slideAnimT, 1 / 3);
        const ease = 1.0 - Math.pow(slideAnimT, 3);
        void animRem;
        return Math.max(explodeManual, ease);
      }
      return explodeManual;
    }

    function updateSceneVisuals() {
      const m = activeModel();
      const stage = m.ds.stages[currentStageIdx];
      const activeSet = new Set(stage.parts);
      const effExplode = currentExplodeFactor();
      const pulse = 0.05 + 0.07 * (0.5 + 0.5 * Math.sin(performance.now() * 0.006));

      Object.keys(m.partsMap).forEach((pid) => {
        const item = m.partsMap[pid];
        const stIdx = item.stageIdx;
        const visible = stIdx <= currentStageIdx;
        item.mesh.visible = visible;
        if (!visible) return;

        const isCurrent = activeSet.has(pid);
        const isInspected = inspectedId === pid;

        if (isCurrent) {
          item.mesh.position.copy(item.slideVec).multiplyScalar(effExplode);
        } else {
          item.mesh.position.set(0, 0, 0);
        }

        // Highlights
        item.edgeNormal.visible = edgesOn && !isCurrent && !isInspected;
        item.edgeActive.visible = isCurrent || isInspected;
        item.mat.emissive.setHex(isCurrent || isInspected ? 0xe0281e : 0x000000);
        item.mat.emissiveIntensity = isCurrent ? pulse : (isInspected ? 0.14 : 0.0);

        // X-Ray transparency on previously assembled outer skins so internal skeleton shines through
        const makeTransparent = xrayOn && !isCurrent && !item.meta.skel;
        if (makeTransparent) {
          item.mat.transparent = true;
          item.mat.opacity = 0.22;
          item.mat.depthWrite = false;
          item.mesh.renderOrder = 1;
        } else {
          item.mat.transparent = false;
          item.mat.opacity = 1.0;
          item.mat.depthWrite = true;
          item.mesh.renderOrder = 0;
        }
      });

      if (m.coinMesh) {
        m.coinMesh.visible = true;
        const isCoinStage = currentStageIdx === 0;
        if (isCoinStage) {
          m.coinMesh.position
            .copy(m.coinMesh.userData.basePos)
            .addScaledVector(m.coinMesh.userData.slideVec, effExplode);
        } else {
          m.coinMesh.position.copy(m.coinMesh.userData.basePos);
        }
      }
    }

    function computeStageBounds(onlyActiveParts) {
      const m = activeModel();
      const stage = m.ds.stages[currentStageIdx];
      const activeSet = new Set(stage.parts);
      const box = new THREE.Box3();
      const tmpBox = new THREE.Box3();
      Object.keys(m.partsMap).forEach((pid) => {
        const item = m.partsMap[pid];
        if (!item.mesh.visible) return;
        if (onlyActiveParts && !activeSet.has(pid)) return;
        item.mesh.updateMatrixWorld(true);
        tmpBox.copy(item.mesh.geometry.boundingBox).applyMatrix4(item.mesh.matrixWorld);
        box.union(tmpBox);
      });
      if (box.isEmpty()) {
        box.set(new THREE.Vector3(-0.8, 0, -0.8), new THREE.Vector3(0.8, 0.6, 0.8));
      }
      return box;
    }

    function fitDistanceForBox(box, scaleMul) {
      const size = new THREE.Vector3();
      box.getSize(size);
      const vFov = THREE.MathUtils.degToRad(camera.fov);
      const hFov = 2 * Math.atan(Math.tan(vFov / 2) * camera.aspect);
      const maxDim = Math.max(size.x, size.y, size.z, 0.32);
      const radius = 0.5 * Math.hypot(size.x, size.y, size.z);
      const distV = (size.y * 0.65 + radius * 0.52) / Math.tan(vFov / 2);
      const distH = (0.37 * (size.x + size.z) + size.y * 0.14) / Math.tan(hFov / 2);
      return THREE.MathUtils.clamp(Math.max(distV, distH, maxDim * 1.45) * (scaleMul || 1.15), 0.55, 13.5);
    }

    function applyPortraitTargetOffset(center, dist) {
      const tgt = center.clone();
      const bs = document.getElementById("bottom-sheet");
      if (camera.aspect < 1.0 && bs && !bs.classList.contains("collapsed")) {
        tgt.y -= dist * 0.048;
      }
      return tgt;
    }

    function tweenCameraTo(endPos, endTgt, durMs) {
      camTween = {
        startPos: camera.position.clone(),
        endPos: endPos.clone(),
        startTgt: controls.target.clone(),
        endTgt: endTgt.clone(),
        t0: performance.now(),
        dur: durMs || 420,
      };
    }

    function focusOnParts(partIds, camPreset) {
      const m = activeModel();
      const box = new THREE.Box3();
      const tmp = new THREE.Box3();
      partIds.forEach((pid) => {
        const item = m.partsMap[pid];
        if (!item) return;
        const pos = item.mesh.geometry.boundingBox;
        tmp.copy(pos);
        // Compute assembled bounds (without exploded offset so camera ends centered neatly)
        box.union(tmp);
      });
      if (box.isEmpty()) {
        box.set(new THREE.Vector3(-0.8, 0, -0.8), new THREE.Vector3(0.8, 0.6, 0.8));
      }
      const center = new THREE.Vector3();
      box.getCenter(center);

      const preset = camPreset || m.ds.stages[currentStageIdx].cam || [42, 22, 1.15];
      const az = THREE.MathUtils.degToRad(preset[0]);
      const el = THREE.MathUtils.degToRad(preset[1]);
      const dist = fitDistanceForBox(box, preset[2] || 1.18);
      const tgt = applyPortraitTargetOffset(center, dist);

      const dir = new THREE.Vector3(
        Math.cos(el) * Math.sin(az),
        Math.sin(el),
        Math.cos(el) * Math.cos(az)
      ).normalize();

      tweenCameraTo(tgt.clone().addScaledVector(dir, dist), tgt, 440);
    }

    function setPresetView(mode) {
      const fullBox = computeStageBounds(mode === "active");
      const center = new THREE.Vector3();
      fullBox.getCenter(center);
      const dist = fitDistanceForBox(fullBox, mode === "active" ? 1.2 : 1.18);
      const tgt = applyPortraitTargetOffset(center, dist);

      let dir;
      if (mode === "top") {
        dir = new THREE.Vector3(0.01, 1.0, 0.04).normalize();
      } else if (mode === "bottom") {
        dir = new THREE.Vector3(0.01, -0.96, 0.28).normalize();
      } else if (mode === "side") {
        dir = new THREE.Vector3(1.0, 0.14, 0.05).normalize();
      } else if (mode === "front") {
        dir = new THREE.Vector3(0.08, 0.22, 0.97).normalize();
      } else if (mode === "active") {
        focusOnParts(activeModel().ds.stages[currentStageIdx].parts, activeModel().ds.stages[currentStageIdx].cam);
        return;
      } else {
        dir = new THREE.Vector3(0.68, 0.44, 0.68).normalize();
      }
      tweenCameraTo(tgt.clone().addScaledVector(dir, dist), tgt, 400);
    }

    function zoomBy(factor) {
      camTween = null;
      const dir = camera.position.clone().sub(controls.target);
      const curD = dir.length();
      const newD = THREE.MathUtils.clamp(curD * factor, controls.minDistance, controls.maxDistance);
      dir.setLength(newD);
      tweenCameraTo(controls.target.clone().add(dir), controls.target, 180);
    }

    // Cancel auto-tween the instant user touches or drags!
    controls.addEventListener("start", () => {
      camTween = null;
      if (!hintHidden) {
        hintHidden = true;
        document.getElementById("gesture-hint").classList.add("hidden");
      }
    });

    // DOM Elements
    const uiStep = document.getElementById("ui-step");
    const uiTitle = document.getElementById("ui-title");
    const uiCount = document.getElementById("ui-count");
    const uiPartChips = document.getElementById("ui-part-chips");
    const uiTip = document.getElementById("ui-tip");
    const rngStage = document.getElementById("rng-stage");
    const rngExplode = document.getElementById("rng-explode");
    const lblStepPct = document.getElementById("lbl-step-pct");
    const btnPrev = document.getElementById("btn-prev");
    const btnNext = document.getElementById("btn-next");
    const btnFirst = document.getElementById("btn-first");
    const btnPlay = document.getElementById("btn-play");
    const btnPdfOpen = document.getElementById("btn-pdf-open");

    function triggerSlideAnim() {
      slideAnimT = 0.0;
      slideAnimStart = performance.now();
    }

    function goToStage(idx, triggerSlide) {
      const m = activeModel();
      const total = m.ds.stages.length;
      currentStageIdx = Math.max(0, Math.min(total - 1, idx));
      inspectedId = null;
      hideToast();

      if (triggerSlide) {
        triggerSlideAnim();
      }

      const stage = m.ds.stages[currentStageIdx];
      uiStep.textContent = "STEP " + stage.step;
      uiTitle.textContent = stage.name;
      uiCount.textContent = (currentStageIdx + 1) + " / " + total;
      uiTip.textContent = stage.tip;

      rngStage.max = String(total - 1);
      rngStage.value = String(currentStageIdx);
      lblStepPct.textContent = Math.round(((currentStageIdx + 1) / total) * 100) + "%";

      btnFirst.disabled = currentStageIdx === 0;
      btnPrev.disabled = currentStageIdx === 0;
      btnNext.disabled = currentStageIdx === total - 1;
      btnNext.textContent = currentStageIdx === total - 1 ? "完成 ✓" : "次へ ▶";

      // Part chips
      uiPartChips.innerHTML = "";
      const firstPart = m.partsMap[stage.parts[0]];
      const shSpan = document.createElement("span");
      shSpan.className = "sheet-badge";
      shSpan.textContent = "Sheet " + (firstPart ? firstPart.meta.sheet : "?");
      uiPartChips.appendChild(shSpan);

      stage.parts.forEach((pid) => {
        const b = document.createElement("button");
        b.className = "pchip";
        b.textContent = pid;
        b.addEventListener("click", () => {
          showInspectorForPart(pid);
          focusOnParts([pid], stage.cam);
        });
        uiPartChips.appendChild(b);
      });

      updateSceneVisuals();
      if (autoFocusOn) {
        focusOnParts(stage.parts, stage.cam);
      }
      renderDrawerList();
    }

    function switchModel(key) {
      if (currentModelKey === key) return;
      stopPlay();
      modelGroups[currentModelKey].group.visible = false;
      currentModelKey = key;
      modelGroups[currentModelKey].group.visible = true;

      document.querySelectorAll(".model-btn").forEach((el) => {
        el.classList.toggle("active", el.dataset.model === key);
      });
      btnPdfOpen.href = activeModel().ds.meta.sheetPdf;
      document.getElementById("drawer-title").textContent =
        "組立ステップ一覧 (" + activeModel().ds.meta.shortName + ")";
      renderDrawerLinks();
      goToStage(0, true);
      setPresetView("iso");
    }

    function stopPlay() {
      autoPlaying = false;
      btnPlay.classList.remove("active");
      btnPlay.textContent = "▶";
      if (playTimer) {
        clearInterval(playTimer);
        playTimer = 0;
      }
    }

    function togglePlay() {
      if (autoPlaying) {
        stopPlay();
        return;
      }
      const total = activeModel().ds.stages.length;
      if (currentStageIdx >= total - 1) {
        goToStage(0, true);
      }
      autoPlaying = true;
      btnPlay.classList.add("active");
      btnPlay.textContent = "⏸";
      playTimer = setInterval(() => {
        const tot = activeModel().ds.stages.length;
        if (currentStageIdx >= tot - 1) {
          stopPlay();
          return;
        }
        goToStage(currentStageIdx + 1, true);
      }, 2600);
    }

    // Drawer
    const drawer = document.getElementById("stage-drawer");
    const backdrop = document.getElementById("drawer-backdrop");
    const drawerList = document.getElementById("drawer-list");
    const drawerLinks = document.getElementById("drawer-links");

    function renderDrawerLinks() {
      const meta = activeModel().ds.meta;
      drawerLinks.innerHTML =
        `<a class="drawer-link" href="${meta.sheetPdf}" target="_blank" rel="noopener">📄 型紙PDF (A4)</a>` +
        `<a class="drawer-link" href="${meta.manualPdf}" target="_blank" rel="noopener">📘 日本語説明書PDF</a>` +
        `<a class="drawer-link" href="./index.html">🏠 プロジェクト一覧</a>`;
    }

    function renderDrawerList() {
      if (!drawer.classList.contains("open")) return;
      const stages = activeModel().ds.stages;
      drawerList.innerHTML = "";
      stages.forEach((st, idx) => {
        const btn = document.createElement("button");
        btn.className = "stage-item" + (idx === currentStageIdx ? " current" : idx < currentStageIdx ? " done" : "");
        btn.innerHTML =
          `<span class="st-num">${idx < currentStageIdx ? "✓" : idx + 1}</span>` +
          `<div class="st-meta">` +
          `<div class="st-name">STEP ${st.step}：${st.name}</div>` +
          `<div class="st-parts">部品：${st.parts.join(", ")}</div>` +
          `</div>`;
        btn.addEventListener("click", () => {
          closeDrawer();
          goToStage(idx, true);
        });
        drawerList.appendChild(btn);
      });
    }

    function openDrawer() {
      drawer.classList.add("open");
      backdrop.classList.add("open");
      drawer.setAttribute("aria-hidden", "false");
      renderDrawerLinks();
      renderDrawerList();
      const curEl = drawerList.querySelector(".stage-item.current");
      if (curEl) curEl.scrollIntoView({ block: "center" });
    }
    function closeDrawer() {
      drawer.classList.remove("open");
      backdrop.classList.remove("open");
      drawer.setAttribute("aria-hidden", "true");
    }

    // Tap to inspect 3D part
    const toast = document.getElementById("inspector-toast");
    const inspId = document.getElementById("insp-id");
    const inspTitle = document.getElementById("insp-title");
    const raycaster = new THREE.Raycaster();
    const ptrNdc = new THREE.Vector2();
    let downX = 0;
    let downY = 0;

    function showInspectorForPart(pid) {
      const m = activeModel();
      const item = m.partsMap[pid];
      if (!item) return;
      inspectedId = pid;
      inspId.textContent = pid;
      inspTitle.textContent = `Sheet ${item.meta.sheet} ｜ ${item.meta.title} (段階 ${item.stageIdx + 1})`;
      toast.classList.add("visible");
      updateSceneVisuals();
    }

    function hideToast() {
      toast.classList.remove("visible");
    }

    canvas.addEventListener("pointerdown", (e) => {
      downX = e.clientX;
      downY = e.clientY;
    });
    canvas.addEventListener("pointerup", (e) => {
      if (Math.hypot(e.clientX - downX, e.clientY - downY) > 6) return;
      const rect = canvas.getBoundingClientRect();
      ptrNdc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      ptrNdc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(ptrNdc, camera);
      const m = activeModel();
      const hits = raycaster.intersectObjects(m.pickables.filter((o) => o.visible), false);
      if (hits.length > 0) {
        showInspectorForPart(hits[0].object.userData.partId);
      } else {
        inspectedId = null;
        hideToast();
        updateSceneVisuals();
      }
    });

    // Wire UI Events
    document.querySelectorAll(".model-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchModel(btn.dataset.model));
    });

    const togXray = document.getElementById("tog-xray");
    togXray.addEventListener("click", () => {
      xrayOn = !xrayOn;
      togXray.classList.toggle("on", xrayOn);
      updateSceneVisuals();
    });

    const togEdges = document.getElementById("tog-edges");
    togEdges.addEventListener("click", () => {
      edgesOn = !edgesOn;
      togEdges.classList.toggle("on", edgesOn);
      updateSceneVisuals();
    });

    const togFocus = document.getElementById("tog-focus");
    togFocus.addEventListener("click", () => {
      autoFocusOn = !autoFocusOn;
      togFocus.classList.toggle("on", autoFocusOn);
    });

    document.querySelectorAll(".chip[data-view]").forEach((ch) => {
      ch.addEventListener("click", () => setPresetView(ch.dataset.view));
    });

    document.getElementById("btn-zoom-in").addEventListener("click", () => zoomBy(0.75));
    document.getElementById("btn-zoom-out").addEventListener("click", () => zoomBy(1.32));
    document.getElementById("btn-focus-now").addEventListener("click", () => setPresetView("active"));
    document.getElementById("btn-reset-view").addEventListener("click", () => setPresetView("iso"));

    const bottomSheet = document.getElementById("bottom-sheet");
    const zoomCluster = document.getElementById("zoom-cluster");
    const gestureHint = document.getElementById("gesture-hint");
    const btnCollapse = document.getElementById("btn-collapse");
    btnCollapse.addEventListener("click", () => {
      const c = bottomSheet.classList.toggle("collapsed");
      zoomCluster.classList.toggle("compact", c);
      gestureHint.classList.toggle("compact", c);
      btnCollapse.textContent = c ? "▴" : "▾";
    });

    rngStage.addEventListener("input", () => {
      stopPlay();
      goToStage(parseInt(rngStage.value, 10), false);
    });

    rngExplode.addEventListener("input", () => {
      slideAnimT = 1.0;
      explodeManual = parseInt(rngExplode.value, 10) / 100.0;
      updateSceneVisuals();
    });

    document.getElementById("btn-replay").addEventListener("click", () => {
      explodeManual = 0.0;
      rngExplode.value = "0";
      triggerSlideAnim();
    });

    btnFirst.addEventListener("click", () => {
      stopPlay();
      goToStage(0, true);
    });
    btnPrev.addEventListener("click", () => {
      stopPlay();
      goToStage(currentStageIdx - 1, true);
    });
    btnNext.addEventListener("click", () => {
      stopPlay();
      goToStage(currentStageIdx + 1, true);
    });
    btnPlay.addEventListener("click", togglePlay);

    document.getElementById("btn-list").addEventListener("click", openDrawer);
    document.getElementById("btn-drawer-close").addEventListener("click", closeDrawer);
    backdrop.addEventListener("click", closeDrawer);

    // Keyboard shortcuts
    window.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") {
        stopPlay();
        goToStage(currentStageIdx + 1, true);
      } else if (e.key === "ArrowLeft") {
        stopPlay();
        goToStage(currentStageIdx - 1, true);
      } else if (e.key === "r" || e.key === "R") {
        setPresetView("iso");
      } else if (e.key === "x" || e.key === "X") {
        togXray.click();
      }
    });

    // Expose clean test/debug hook for Playwright / Puppeteer verification
    window.__SR22_VIEWER__ = {
      switchModel,
      goToStage: (idx) => goToStage(idx, false),
      setExplode: (pct) => {
        slideAnimT = 1.0;
        explodeManual = Math.max(0, Math.min(1, pct / 100));
        rngExplode.value = String(Math.round(explodeManual * 100));
        updateSceneVisuals();
      },
      setXray: (on) => {
        xrayOn = !!on;
        togXray.classList.toggle("on", xrayOn);
        updateSceneVisuals();
      },
      setPresetView,
      getState: () => ({
        model: currentModelKey,
        stage: currentStageIdx + 1,
        totalStages: activeModel().ds.stages.length,
        xray: xrayOn,
        explode: Math.round(explodeManual * 100),
      }),
    };

    function handleResize() {
      const w = window.innerWidth;
      const h = window.innerHeight;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
    }
    window.addEventListener("resize", handleResize);
    handleResize();

    function animate() {
      requestAnimationFrame(animate);
      const now = performance.now();

      if (slideAnimT < 1.0) {
        slideAnimT = Math.min(1.0, (now - slideAnimStart) / SLIDE_ANIM_MS);
        updateSceneVisuals();
      } else {
        // Update subtle emissive pulse on active parts
        const m = activeModel();
        const activeSet = new Set(m.ds.stages[currentStageIdx].parts);
        const pulse = 0.05 + 0.06 * (0.5 + 0.5 * Math.sin(now * 0.006));
        activeSet.forEach((pid) => {
          const item = m.partsMap[pid];
          if (item && item.mesh.visible) {
            item.mat.emissiveIntensity = pulse;
          }
        });
      }

      if (camTween) {
        const u = Math.min(1.0, (now - camTween.t0) / camTween.dur);
        const ease = 1 - Math.pow(1 - u, 3);
        camera.position.lerpVectors(camTween.startPos, camTween.endPos, ease);
        controls.target.lerpVectors(camTween.startTgt, camTween.endTgt, ease);
        if (u >= 1.0) camTween = null;
      }

      // Dim ground grid smoothly when looking from underneath
      grid.material.opacity = camera.position.y < 0.05 ? 0.08 : 0.28;

      controls.update();
      renderer.render(scene, camera);
    }

    // Boot
    renderDrawerLinks();
    goToStage(0, false);
    setPresetView("active");
    animate();
  })();
  </script>
</body>
</html>
"""


def main() -> None:
    if not os.path.exists(THREE_JS_PATH):
        raise FileNotFoundError(f"Missing Three.js bundle: {THREE_JS_PATH}")
    with open(THREE_JS_PATH, "r", encoding="utf-8") as f:
        three_js = escape_script(f.read())

    scale_ds = pack_model_dataset(
        "scale",
        SCALE_DIR,
        SCALE_STAGES,
        {
            "shortName": "1:40 スケール版",
            "sheetPdf": "./sr22_papercraft_scale/SR22_JA71MA_ScaleFacet_A4_Sheets.pdf",
            "manualPdf": "./sr22_papercraft_scale/SR22_JA71MA_ScaleFacet_Manual_JP.pdf",
        },
    )
    deformed_ds = pack_model_dataset(
        "deformed",
        DEFORM_DIR,
        DEFORMED_STAGES,
        {
            "shortName": "デフォルメ版",
            "sheetPdf": "./sr22_papercraft/SR22_JA71MA_Papercraft_A4_Sheets.pdf",
            "manualPdf": "./sr22_papercraft/SR22_JA71MA_Papercraft_Manual_JP.pdf",
        },
    )

    payload = json.dumps(
        {"scale": scale_ds, "deformed": deformed_ds},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    payload = escape_script(payload)

    html = HTML_TEMPLATE.replace("/*__THREE_BUNDLE__*/", three_js, 1)
    html = html.replace("/*__VIEWER_DATA__*/", payload, 1)

    with open(OUT_HTML, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)

    size_mb = os.path.getsize(OUT_HTML) / (1024 * 1024)
    print(f"Built standalone 3D viewer: {OUT_HTML} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
