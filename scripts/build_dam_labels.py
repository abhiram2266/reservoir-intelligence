"""Labels for dams that have no name in GDW or OpenStreetMap. Nothing is invented:
  1. "lake": the dam lies on the shore of a named OSM water body -> that water body's name.
     Dams with a GDW capacity take the largest named water body within 500 m (a big reservoir, not a pond beside it);
     others take the nearest within 250 m.
  2. "near": otherwise the nearest named OSM village/town within 10 km, with its distance -> shown as "Dam near <place>".
Every label also carries the district (geoBoundaries ADM2). Output: web/geo/dam_labels.json
  {"gdw": {gid: [label, kind, km, district]}, "osm": {oid: [...]}}  kind = "lake" | "near" | ""."""
import csv, glob, json, os, sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from shapely import STRtree
from shapely.geometry import Point, Polygon, shape

ROOT = Path(__file__).resolve().parents[1]
os.environ["RIS_NO_DAM_LABELS"] = "1"  # read the catalogue's own names, not last run's labels
sys.path.insert(0, str(ROOT))
from ris import catalog  # noqa: E402

GEO = ROOT / "web" / "geo"
RAW = ROOT / "data" / "raw"
KX, KY = 111.32 * np.cos(np.radians(22)), 110.57  # km per degree, good enough across India for "within N km" tests


def km(lon, lat):
    return np.c_[np.asarray(lon, float) * KX, np.asarray(lat, float) * KY]


def pick(row):
    en, local = (row[1] or "").strip(), (row[0] or "").strip()
    return en if en and en.isascii() else (local if local.isascii() else (en or local))


def load_waters():
    polys, names = [], []
    seen = set()
    for f in sorted(glob.glob(str(RAW / "osm" / "waters" / "*.json"))):
        for r in json.loads(Path(f).read_text(encoding="utf-8")):
            if r[0] in seen: continue
            seen.add(r[0])
            nm = pick([r[1], r[2]])
            if not nm: continue
            for ring in r[4:]:
                xy = np.array(ring).reshape(-1, 2)
                if len(xy) < 4: continue
                p = Polygon(xy * [KX, KY]).buffer(0)
                if p.is_empty or p.area < 0.002: continue  # under 0.002 km²: not a reservoir
                polys.append(p); names.append(nm)
    return polys, names


def load_places():
    xy, nm = [], []
    for f in sorted(glob.glob(str(RAW / "osm" / "villages" / "*.tsv"))) + [str(RAW / "osm" / "places_all.tsv")]:
        with open(f, encoding="utf-8") as fh:
            for r in csv.reader(fh, delimiter="\t"):
                if len(r) < 4 or not r[0]: continue
                n = pick([r[2], r[3]])
                if n: xy.append((float(r[1]), float(r[0]))); nm.append(n)
    return np.array(xy), nm


def load_districts():
    feats = json.loads((RAW / "districts" / "ind_adm2_simplified.geojson").read_text(encoding="utf-8"))["features"]
    g = [shape(f["geometry"]).buffer(0) for f in feats]
    return STRtree(g), g, [f["properties"]["shapeName"] for f in feats]


def main():
    polys, wnames = load_waters()
    wtree = STRtree(polys)
    pxy, pnames = load_places()
    ptree = cKDTree(km(pxy[:, 0], pxy[:, 1]))
    dtree, dgeo, dnames = load_districts()
    print(f"water bodies {len(polys)}, places {len(pnames)}, districts {len(dnames)}")

    cat = catalog.load_catalog()
    ind = cat[(cat.country == "India") & cat.display_name.astype(str).str.startswith("Unnamed")]
    osm = json.loads((GEO / "osm_dams.json").read_text(encoding="utf-8"))["dams"]
    todo = [("gdw", str(int(r.gdw_id)), r.lon, r.lat, bool(r.cap_mcm > 0)) for r in ind.itertuples()]
    todo += [("osm", d[5], d[0], d[1], False) for d in osm if not d[2]]

    out = {"gdw": {}, "osm": {}}
    counts = {"lake": 0, "near": 0, "": 0}
    for src, key, lon, lat, big in todo:
        p = Point(lon * KX, lat * KY)
        label, kind, dist = "", "", None
        reach = 0.5 if big else 0.25
        cand = [i for i in wtree.query(p.buffer(reach)) if polys[i].distance(p) <= reach]
        if cand:
            i = max(cand, key=lambda i: polys[i].area) if big else min(cand, key=lambda i: polys[i].distance(p))
            label, kind, dist = wnames[i], "lake", round(polys[i].distance(p), 2)
        else:
            d, j = ptree.query([p.x, p.y])
            if d <= 10:
                label, kind, dist = pnames[j], "near", round(float(d), 1)
        dist_name = ""
        for i in dtree.query(Point(lon, lat)):
            if dgeo[i].contains(Point(lon, lat)): dist_name = dnames[i]; break
        counts[kind] += 1
        out[src][key] = [label, kind, dist, dist_name]
    (GEO / "dam_labels.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"unnamed dams {len(todo)}: named from reservoir {counts['lake']}, located near a place {counts['near']}, nothing within 10 km {counts['']}")


if __name__ == "__main__":
    main()
