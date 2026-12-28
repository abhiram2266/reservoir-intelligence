"""Download named OSM water bodies (reservoirs, lakes, tanks) for India with their outlines, in 2° tiles,
to data/raw/osm/waters/<tile>.json = [[osm type+id, name, name:en, water tag, [ring lon,lat,...], ...]].
Used to name dams that have no name of their own: a dam on the shore of a named reservoir is that reservoir's dam.
Resumable: tiles already on disk are skipped. Only tiles that touch the India mask are fetched."""
import json, time, urllib.parse, urllib.request
from pathlib import Path

import numpy as np

from fetch_osm_villages import B0, B1, L0, L1, STEP, URL, touches_india

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "osm" / "waters"


def fetch(s, w, n, e):
    b = f"({s},{w},{n},{e})"
    q = (f'[out:json][timeout:240];('
         f'way["natural"="water"]["name"]{b};relation["natural"="water"]["name"]{b};'
         f'way["landuse"="reservoir"]["name"]{b};relation["landuse"="reservoir"]["name"]{b};'
         f');out geom qt;')
    req = urllib.request.Request(URL, data=urllib.parse.urlencode({"data": q}).encode(), headers={"User-Agent": "reservoir-map/1.0"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode("utf-8"))


def compact(el):
    t = el.get("tags", {})
    rings = []
    if el["type"] == "way" and el.get("geometry"):
        rings.append(el["geometry"])
    for m in el.get("members", []) if el["type"] == "relation" else []:
        if m.get("role") == "outer" and m.get("geometry"):
            rings.append(m["geometry"])
    rings = [[round(v, 5) for p in g for v in (p["lon"], p["lat"])] for g in rings if len(g) > 2]
    if not rings: return None
    return [el["type"][0] + str(el["id"]), t.get("name", ""), t.get("name:en", ""), t.get("water", t.get("landuse", "")), *rings]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for s in np.arange(B0, B1, STEP):
        for w in np.arange(L0, L1, STEP):
            s_, w_ = round(float(s), 1), round(float(w), 1); n, e = s_ + STEP, w_ + STEP
            f = OUT / f"{s_}_{w_}.json"
            if f.exists() or not touches_india(s_, w_, n, e): continue
            for attempt in range(5):
                try:
                    els = fetch(s_, w_, n, e).get("elements", [])
                    rows = [r for r in map(compact, els) if r]
                    f.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                    print(f"{s_},{w_}: {len(rows)} water bodies", flush=True)
                    break
                except Exception as ex:
                    print(f"{s_},{w_}: retry {attempt + 1} ({str(ex)[:80]})", flush=True)
                    time.sleep(20 * (attempt + 1))
            time.sleep(2)
    print("done")


if __name__ == "__main__":
    main()
