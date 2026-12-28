"""Check every reservoir's map layers for errors a reader would see (no network, reads saved results).

    python scripts/audit/map_audit.py [--out data/benchmark/map_audit.csv]

Checks (fail = shown wrong on the map):
  lake_in_catch   share of today's water outline inside the catchment line   (fail < 0.98)
  catch_vs_cat    our catchment area / catalogue catchment area              (fail outside 0.5-2)
  rivers          rivers.json present with at least one drawn line           (fail if none)
  river_gap_km    distance from the biggest river line to the lake           (fail > 2 km)
  inlet_gap_km    farthest river-inlet point from the lake                   (fail > 3 km)
  wall_gap_km     distance from the nearest dam-wall line to the lake        (fail > 1.5 km)
  outline_area    outline polygon area / stated area                         (fail outside 0.9-1.1)
"""
import argparse, csv, json, math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import warnings; warnings.filterwarnings("ignore")
from shapely.geometry import shape, Point
from ris import store, catalog

def km(lat):  # degrees -> km factors
    return 111.32 * math.cos(math.radians(lat)), 110.57

def area_km2(g, lat):
    fx, fy = km(lat); return g.area * fx * fy

def gap_km(a, b, lat):
    fx, _ = km(lat); return a.distance(b) * (fx + 110.57) / 2

ap = argparse.ArgumentParser(); ap.add_argument("--out", default="data/benchmark/map_audit.csv"); a = ap.parse_args()
cat = catalog.load_catalog().set_index("gdw_id")
rows = []
for rid in sorted(store.processed_ids()):
    if not rid.startswith("gdw-") or not store.read_json(rid, "summary"):
        continue
    g = int(rid[4:]); r = {"rid": rid, "name": cat.loc[g, "display_name"] if g in cat.index else ""}
    fails = []
    w = store.read_json(rid, "water_now"); c = store.read_json(rid, "catchment")
    lake = shape(w["geojson"]).buffer(0) if w and w.get("geojson") else None
    lat = lake.centroid.y if lake is not None else 20
    if lake is None: fails.append("no_outline")
    else:
        sa = area_km2(lake, lat); r["outline_area"] = round(sa / w["area_km2"], 3) if w.get("area_km2") else None
        if r["outline_area"] and not 0.9 <= r["outline_area"] <= 1.1: fails.append("outline_area")
    z = (store.read_json(rid, "zone") or {}).get("geojson")
    full = shape(z).buffer(0) if z else lake  # rivers end and walls sit at the FULL-level edge, not today's water
    catch = shape(c["geojson"]).buffer(0) if c and c.get("geojson") else None
    if catch is None: fails.append("no_catchment")
    elif lake is not None:
        r["lake_in_catch"] = round(lake.intersection(catch).area / lake.area, 3)
        if r["lake_in_catch"] < 0.98: fails.append("lake_in_catch")
        cc = cat.loc[g].get("catch_skm") if g in cat.index else None
        try:
            cc = float(cc)
            if cc > 0:
                r["catch_vs_cat"] = round(c["area_km2"] / cc, 2)
                if not 0.5 <= r["catch_vs_cat"] <= 2: fails.append("catch_vs_cat")
        except (TypeError, ValueError): pass
    rv = store.read_json(rid, "rivers")
    lines = [x for x in (rv or []) if x.get("geometry")]
    r["rivers"] = len(lines)
    if not lines: fails.append("no_rivers")
    elif lake is not None:
        big = max(lines, key=lambda x: x.get("share") or 0)
        r["river_gap_km"] = round(gap_km(shape(big["geometry"]), full, lat), 2)
        if r["river_gap_km"] > 2: fails.append("river_gap")
    inl = store.read_json(rid, "inlets") or []
    if inl and lake is not None:
        r["inlet_gap_km"] = round(max(gap_km(Point(i["lon"], i["lat"]), full, lat) for i in inl), 2)
        if r["inlet_gap_km"] > 3: fails.append("inlet_gap")
    dw = (store.read_json(rid, "dam_wall") or {}).get("geojson")
    if dw and dw.get("features") and lake is not None:
        r["wall_gap_km"] = round(min(gap_km(shape(f["geometry"]), full, lat) for f in dw["features"]), 2)
        if r["wall_gap_km"] > 1.5: fails.append("wall_gap")
    elif lake is not None: fails.append("no_wall")
    r["fails"] = " ".join(fails); rows.append(r)
keys = ["rid", "name", "fails", "lake_in_catch", "catch_vs_cat", "rivers", "river_gap_km", "inlet_gap_km", "wall_gap_km", "outline_area"]
with open(a.out, "w", newline="", encoding="utf-8") as f:
    wr = csv.DictWriter(f, keys); wr.writeheader(); [wr.writerow({k: x.get(k) for k in keys}) for x in rows]
from collections import Counter
cnt = Counter(t for x in rows for t in x["fails"].split())
print(len(rows), "reservoirs;", sum(1 for x in rows if not x["fails"]), "clean"); print(dict(cnt))
