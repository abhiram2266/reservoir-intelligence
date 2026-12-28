"""Rivers that stop short of the lake, or dams with no river drawn: find where rivers enter the lake at FULL level
(the water zone, not today's lower water) with HydroRIVERS, and trace each up its main stem with its big side
rivers. Names already found (OpenStreetMap / dam catalogue) are kept by size order. Offline.

    python scripts/audit/fix_river_gaps.py [gdw ids ...]
"""
import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import warnings; warnings.filterwarnings("ignore")
from shapely.geometry import mapping, shape  # noqa: E402
from ris import catalog, hydro_local as hl, store  # noqa: E402

GAP_KM = 1.0


def full_lake(rid):
    z = (store.read_json(rid, "zone") or {}).get("geojson") or (store.read_json(rid, "water_now") or {}).get("geojson")
    return shape(z).buffer(0) if z else None


def gap_km(rv, lake):
    lines = [r for r in rv if r.get("geometry")]
    if not lines:
        return None
    big = shape(max(lines, key=lambda r: r.get("share") or 0)["geometry"])
    return big.distance(lake) * 111.32 * math.cos(math.radians(lake.centroid.y))


def through_river(lake, catch):
    """Small lakes: the one river runs right down to the dam, so hl.inlets (which skips rivers near the dam and as
    big as the dam's own) finds none. Take the biggest HydroRIVERS line touching the lake and use the point where
    its main stem meets the lake edge as the inlet."""
    from shapely.ops import nearest_points
    kx = 111.32 * math.cos(math.radians(lake.centroid.y))
    r = hl.rivers_near(lake.buffer(0.03).bounds)
    on = r[r.geometry.intersects(lake.buffer(0.3 / kx))]
    if not len(on):
        return []
    s = on.sort_values("UPLAND_SKM", ascending=False).iloc[0]
    line = hl.main_stem(int(s.HYRIV_ID), catch, lake)
    if line is None:
        return []
    p = nearest_points(line, lake)[0]
    return [{"lon": round(p.x, 5), "lat": round(p.y, 5), "upstream_km2": round(float(s.UPLAND_SKM), 1),
             "share_of_dam_catchment": 1.0, "hyriv_id": int(s.HYRIV_ID), "through": True}]


def one(rid, force=False):
    res = catalog.get_reservoir(int(rid[4:]))
    lake = full_lake(rid); c = (store.read_json(rid, "catchment") or {}).get("geojson")
    if lake is None or not c:
        return f"SKIP {rid} no lake zone or catchment"
    rv = store.read_json(rid, "rivers") or []
    g = gap_km(rv, lake)
    if not force and g is not None and g <= GAP_KM:
        return None
    catch = shape(c).buffer(0)
    inl = hl.inlets(lake, (res.lon, res.lat)) or through_river(lake, catch)
    if not inl:
        return f"NONE {rid} no river crosses the full-level lake edge (gap was {g})"
    names = [r.get("name") for r in sorted(rv, key=lambda r: -(r.get("share") or 0)) if r.get("name")]
    if not names and isinstance(res.river, str) and res.river.strip():
        names = [res.river.strip()]
    out = []
    for k, i in enumerate(inl, 1):
        line = hl.main_stem(i["hyriv_id"], catch, lake)
        out.append({"index": k, "name": names[k - 1] if k <= len(names) else None, "share": i["share_of_dam_catchment"],
                    "upstream_km2": i["upstream_km2"], "inlet": [i["lon"], i["lat"]], "cell": [i["lon"], i["lat"]],
                    "geometry": mapping(line) if line is not None else None,
                    "branches": [{"upstream_km2": round(a, 1), "geometry": mapping(b)} for a, b in hl.branches(i["hyriv_id"], catch, lake)],
                    "line_source": "HydroRIVERS v1.0, inlets at the full-level lake edge (scripts/audit/fix_river_gaps.py)"})
    store.write_json(rid, "rivers", out)
    store.write_json(rid, "inlets", inl)
    return f"FIXED {rid} gap {('none' if g is None else f'{g:.1f} km')} -> {gap_km(out, lake)} km, rivers {len(out)}"


if __name__ == "__main__":
    ids = [f"gdw-{i}" for i in sys.argv[1:]] or sorted(r for r in store.processed_ids() if r.startswith("gdw-") and store.read_json(r, "summary"))
    for rid in ids:
        try:
            m = one(rid, force=len(sys.argv) > 1)
            if m: print(m, flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"FAIL {rid} {type(e).__name__}: {str(e)[:150]}", flush=True)
