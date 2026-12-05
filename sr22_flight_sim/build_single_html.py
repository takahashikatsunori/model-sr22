"""Build standalone single-file HTML for the CATC SR22 2D Anime 3D Terrain Flight Simulator."""
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(ROOT)
STUDIO = os.path.join(REPO, "sr22_anime_studio")
SRC = os.path.join(ROOT, "src")

OUT_HTML = os.path.join(ROOT, "sr22_flight_sim.html")


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def escape_script_tag(js_src: str) -> str:
    return re.sub(r"</script", r"<\/script", js_src, flags=re.IGNORECASE)


def main() -> None:
    tpl = read_text(os.path.join(SRC, "template.html"))
    css = read_text(os.path.join(SRC, "style.css"))
    three_bundle = escape_script_tag(read_text(os.path.join(STUDIO, "vendor", "three-bundle.js")))
    sr22_b64 = escape_script_tag(read_text(os.path.join(STUDIO, "assets", "sr22_ja71ma_b64.js")))
    terrain_js = escape_script_tag(read_text(os.path.join(SRC, "terrain.js")))
    flight_js = escape_script_tag(read_text(os.path.join(SRC, "flight.js")))
    app_js = escape_script_tag(read_text(os.path.join(SRC, "app.js")))

    html = tpl
    replacements = [
        ("/*__CSS__*/", css),
        ("/*__THREE_BUNDLE__*/", three_bundle),
        ("/*__SR22_B64__*/", sr22_b64),
        ("/*__TERRAIN_JS__*/", terrain_js),
        ("/*__FLIGHT_JS__*/", flight_js),
        ("/*__APP_JS__*/", app_js),
    ]
    for marker, payload in replacements:
        if marker not in html:
            raise RuntimeError(f"Missing placeholder marker: {marker}")
        html = html.replace(marker, payload, 1)

    with open(OUT_HTML, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)

    size_mb = os.path.getsize(OUT_HTML) / (1024 * 1024)
    print(f"Built standalone single HTML: {OUT_HTML} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
