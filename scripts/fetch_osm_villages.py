"""Download OSM village and hamlet points for India, in 2° tiles, to data/raw/osm/villages/<tile>.tsv.
Used to describe the location of dams that have no name in OpenStreetMap ("Dam near <village>").
Resumable: tiles already on disk are skipped. Only tiles that touch the India mask are fetched."""
import json, sys, time, urllib.parse, urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "osm" / "villages"
URL = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
GEO = ROOT / "web" / "geo"
meta = json.loads((GEO / "india_terrain.json").read_text())
img = np.asarray(Image.open(GEO / "india_terrain.png"))
L0, B0, L1, B1 = meta["bbox"]
STEP = 2.0


def touches_india(s, w, n, e):
    c0, c1 = int((w - L0) / (L1 - L0) * meta["w"]), int((e - L0) / (L1 - L0) * meta["w"])
    r0, r1 = int((B1 - n) / (B1 - B0) * meta["h"]), int((B1 - s) / (B1 - B0) * meta["h"])
    win = img[max(0, r0):max(0, r1), max(0, c0):max(0, c1), 3]
    return win.size and (win > 250).any()


def fetch(s, w, n, e):
    q = (f'[out:csv(::lat,::lon,name,"name:en",place;false;"\\t")][timeout:180];'
         f'node["place"~"^(village|hamlet|suburb|neighbourhood|locality)$"]["name"]({s},{w},{n},{e});out;')
    data = urllib.parse.urlencode({"data": q}).encode()
    req = urllib.request.Request(URL, data=data, headers={"User-Agent": "reservoir-map/1.0"})
    with urllib.request.urlopen(req, timeout=240) as r:
        return r.read().decode("utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tiles = [(s, w) for s in np.arange(B0, B1, STEP) for w in np.arange(L0, L1, STEP)]
    for s, w in tiles:
        s, w = round(float(s), 1), round(float(w), 1); n, e = s + STEP, w + STEP
        f = OUT / f"{s}_{w}.tsv"
        if f.exists() or not touches_india(s, w, n, e): continue
        for attempt in range(5):
            try:
                txt = fetch(s, w, n, e)
                if "runtime error" in txt or "<html" in txt[:200].lower(): raise RuntimeError(txt[:200])
                f.write_text(txt, encoding="utf-8")
                print(f"{s},{w}: {txt.count(chr(10))} places", flush=True)
                break
            except Exception as ex:  # busy server: wait and retry
                print(f"{s},{w}: retry {attempt + 1} ({str(ex)[:80]})", flush=True)
                time.sleep(20 * (attempt + 1))
        time.sleep(2)
    print("done")


if __name__ == "__main__":
    main()
