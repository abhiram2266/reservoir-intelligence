"""Build per-state district layers for the home map from geoBoundaries IND ADM2 (2021, source: lgdirectory.gov.in).
Input:  data/raw/districts/ind_adm2_simplified.geojson
Output: web/geo/districts/<state id>.json = {"names": [[name, lon, lat, area_km2]], "lines": [[lon, lat, lon, lat, ...]]}
  names - one label point per district (pole of inaccessibility, so the label sits well inside the district)
  lines - district borders inside the state, merged so shared edges are drawn once; the state's own outline is left out
Each district goes to the state that holds most of it, read from the same state-id raster the map uses."""
import json, sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image
from shapely.geometry import shape
from shapely.ops import linemerge, polylabel, unary_union

ROOT = Path(__file__).resolve().parents[1]
GEO = ROOT / "web" / "geo"
SRC = ROOT / "data" / "raw" / "districts" / "ind_adm2_simplified.geojson"
OUT = GEO / "districts"
meta = json.loads((GEO / "india_terrain.json").read_text())
img = np.asarray(Image.open(GEO / "india_terrain.png"))
L0, B0, L1, B1 = meta["bbox"]
W, H = meta["w"], meta["h"]
KM2 = 111.32 * 110.57  # km² per square degree at the equator; scaled by cos(lat) below


def state_of_poly(g):
    """Majority state id over raster pixels whose centres fall inside the district."""
    x0, y0, x1, y1 = g.bounds
    c0, c1 = int((x0 - L0) / (L1 - L0) * W), int((x1 - L0) / (L1 - L0) * W) + 1
    r0, r1 = int((B1 - y1) / (B1 - B0) * H), int((B1 - y0) / (B1 - B0) * H) + 1
    from shapely import contains_xy
    votes = Counter()
    for r in range(max(0, r0), min(H, r1 + 1)):
        cols = np.arange(max(0, c0), min(W, c1 + 1))
        if not len(cols): continue
        lon = L0 + (cols + 0.5) / W * (L1 - L0); lat = B1 - (r + 0.5) / H * (B1 - B0)
        inside = contains_xy(g, lon, np.full(len(cols), lat))
        for c in cols[inside]:
            if img[r, c, 3] > 250 and img[r, c, 1]: votes[int(img[r, c, 1])] += 1
    if not votes:  # district smaller than a pixel: use its label point
        p = g.representative_point(); c = int((p.x - L0) / (L1 - L0) * W); r = int((B1 - p.y) / (B1 - B0) * H)
        return int(img[r, c, 1]) if 0 <= r < H and 0 <= c < W and img[r, c, 3] > 250 else 0
    return votes.most_common(1)[0][0]


def flat(line):
    return [round(v, 3) for xy in line.coords for v in xy]


def main():
    feats = json.loads(SRC.read_text(encoding="utf-8"))["features"]
    by_state = {}
    for f in feats:
        g = shape(f["geometry"]).buffer(0)
        if g.is_empty: continue
        sid = state_of_poly(g)
        if not sid: continue
        by_state.setdefault(sid, []).append((f["properties"]["shapeName"].strip(), g))
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for sid, ds in sorted(by_state.items()):
        names = []
        for n, g in ds:
            big = max(g.geoms, key=lambda p: p.area) if g.geom_type == "MultiPolygon" else g
            p = polylabel(big, tolerance=0.01)
            area = g.area * KM2 * np.cos(np.radians(p.y))
            names.append([n, round(p.x, 3), round(p.y, 3), round(float(area))])
        names.sort(key=lambda r: -r[3])
        outline = unary_union([g for _, g in ds])
        edges = unary_union([g.boundary for _, g in ds]).difference(outline.boundary.buffer(0.004))
        edges = linemerge(edges) if edges.geom_type == "MultiLineString" else edges
        edges = edges.simplify(0.002)
        parts = getattr(edges, "geoms", [edges])
        lines = [flat(l) for l in parts if l.geom_type == "LineString" and len(l.coords) > 1]
        (OUT / f"{sid}.json").write_text(json.dumps({"names": names, "lines": lines}, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        total += len(ds)
        print(f"{sid:3d} {meta['names'][sid - 1]:<28} {len(ds):3d} districts  {len(lines):4d} lines")
    print("districts placed:", total, "of", len(feats))


if __name__ == "__main__":
    main()
