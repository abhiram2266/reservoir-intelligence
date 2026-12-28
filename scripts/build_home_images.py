"""Export small web copies of a few analysed reservoirs for the home page.

For each chosen reservoir it writes, under web/img/home/:
  <rid>_photo.jpg  - the Sentinel-2 true-colour image the pipeline saved (basin3d_photo.jpg)
  <rid>_depth.jpg  - the same image with the measured bed depth drawn on the water (basin3d_tex.jpg)
and web/img/home/index.json with names and coordinates. Images are the project's own outputs; nothing new
is computed here. Run from the repo root: .venv/Scripts/python scripts/build_home_images.py
"""
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "data" / "results"
OUT = ROOT / "web" / "img" / "home"
MAX_PX = 1100

# chosen for how clearly the measured bed reads at small size; order is display order
PICK = ["Totladoh", "Bisalpur", "Kangsabati Kumari", "Mulshi Lake", "Rajiv Sagar Dam", "Pong Dam (Beas)",
        "Rengali", "Upper Kolab", "Supa", "Vaigai", "Chandil", "Rana Pratap Sagar"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    by_name = {}
    for f in RES.glob("*/reservoir.json"):
        r = json.loads(f.read_text(encoding="utf-8"))
        if (f.parent / "basin3d_tex.jpg").exists():
            by_name[r["name"]] = r
    items = []
    for name in PICK:
        hit = by_name.get(name) or next((r for n, r in by_name.items() if n.startswith(name)), None)
        if not hit:
            print("missing:", name)
            continue
        rid = hit["id"]
        for src, dst in (("basin3d_photo.jpg", f"{rid}_photo.jpg"), ("basin3d_tex.jpg", f"{rid}_depth.jpg")):
            im = Image.open(RES / rid / src).convert("RGB")
            im.thumbnail((MAX_PX, MAX_PX), Image.LANCZOS)
            im.save(OUT / dst, quality=80, optimize=True, progressive=True)
        w, h = im.size
        short = hit["name"].split(" (")[0]
        items.append({"rid": rid, "name": short, "lat": round(hit["lat"], 3), "lon": round(hit["lon"], 3), "w": w, "h": h})
        print(rid, short, w, h)
    (OUT / "index.json").write_text(json.dumps(items, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
