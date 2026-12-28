"""Drop the parts of a dam's water zone (and today's outline) that lie on a much bigger river next to it: a river
with more than 2x the dam's own upstream area (HydroRIVERS) is not this lake (it is the river the dam's river
flows into). Only the zone part touching the dam is kept. The old zone stays in zone.json as "geojson_uncut".

    python scripts/audit/trim_big_river.py [gdw ids ...]      (default: every dam; prints only the ones changed)
"""
import math, sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2])); warnings.filterwarnings("ignore")
from shapely.geometry import Point, mapping, shape  # noqa: E402
from ris import catalog, hydro_local as hl, store  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fix_catchments import reference  # noqa: E402

CUT_KM = 1.5


def one(rid):
    res = catalog.get_reservoir(int(rid[4:]))
    zz = store.read_json(rid, "zone") or {}
    if not zz.get("geojson"):
        return None
    z = shape(zz.get("geojson_uncut") or zz["geojson"]).buffer(0)
    kx = 111.32 * math.cos(math.radians(z.centroid.y))
    ref = reference(res, z)
    rv = hl.rivers_near(z.buffer(0.03).bounds)
    big = rv[(rv.UPLAND_SKM > 2 * ref) & rv.geometry.intersects(z)] if ref else rv.iloc[:0]
    if not len(big):
        return None
    cut = z.difference(big.geometry.union_all().buffer(CUT_KM / kx))
    parts = list(getattr(cut, "geoms", [cut]))
    dam = Point(res.lon, res.lat)
    keep = min(parts, key=lambda g: g.distance(dam))
    if keep.distance(dam) * kx > 2:
        return f"SKIP {rid}: nothing left near the dam"
    keep = keep.buffer(CUT_KM / kx).intersection(z).buffer(0)     # give back the edge cut off next to the dam
    keep = max(getattr(keep, "geoms", [keep]), key=lambda g: -g.distance(dam))
    a0, a1 = z.area * kx * 110.57, keep.area * kx * 110.57
    zz.setdefault("geojson_uncut", zz["geojson"])
    zz.update(geojson=mapping(keep), zone_km2=round(a1, 1), big_river_cut=f"{a0 - a1:.1f} km2 on a river > 2x this dam's ({ref:.0f} km2) removed")
    store.write_json(rid, "zone", zz)
    w = store.read_json(rid, "water_now") or {}
    if w.get("geojson"):
        ww = shape(w["geojson"]).buffer(0).intersection(keep)
        w.update(geojson=mapping(ww), seen_km2=round(ww.area * kx * 110.57, 2), big_river_cut=True)
        store.write_json(rid, "water_now", w)
    return f"CUT {rid} {res.name[:28]}: zone {a0:.0f} -> {a1:.0f} km2"


if __name__ == "__main__":
    ids = [f"gdw-{i}" for i in sys.argv[1:]] or sorted(r for r in store.processed_ids() if r.startswith("gdw-") and store.read_json(r, "summary"))
    for rid in ids:
        try:
            m = one(rid)
        except Exception as e:  # noqa: BLE001
            m = f"FAIL {rid} {type(e).__name__}: {str(e)[:120]}"
        if m:
            print(m, flush=True)
