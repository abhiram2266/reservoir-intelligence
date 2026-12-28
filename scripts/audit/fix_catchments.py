"""Check every dam's catchment against the river network and fix the wrong ones.

Reference: HydroRIVERS area upstream of the dam = the smaller of (biggest river segment touching the lake within
1.5 km of the dam) and (biggest segment touching the lake anywhere). Taking the smaller stops a bigger river that
only brushes the lake outline from counting.
  - our catchment within 0.67-1.5 x reference: kept;
  - otherwise redrawn from the SRTM height map (ris.dem_catch); kept only if that lands within 0.5-2 x reference,
    else the old one stays and the dam is logged as UNSURE;
  - in every case the full-level lake is added to the catchment shape (a lake is part of its own catchment),
    so the lake never pokes out of its catchment line.
No dam survey is used. Logs to data/benchmark/fix_catchments.log.

    python scripts/audit/fix_catchments.py [gdw ids ...]
"""
import math
import sys
import time
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
warnings.filterwarnings("ignore")
from shapely.geometry import Point, mapping, shape  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from ris import catalog, dem_catch, hydro_local as hl, store  # noqa: E402

LOG = Path("data/benchmark/fix_catchments.log")


def lake_of(rid):
    """Full-level zone; today's water (+ the catalogue outline) when the zone is an unfinished one 5x the lake."""
    from ris import scene
    res = catalog.get_reservoir(int(rid[4:]))
    zz = store.read_json(rid, "zone") or {}
    if zz.get("geojson") and scene._zone_shape(res).area < 0.5 * shape(zz["geojson"]).area:
        parts = [shape(g).buffer(0) for g in [(store.read_json(rid, "water_now") or {}).get("geojson")] if g]
        parts += [res.polygon] if res.polygon is not None else []
        return unary_union(parts).buffer(0) if parts else None
    z = zz.get("geojson") or (store.read_json(rid, "water_now") or {}).get("geojson")
    return shape(z).buffer(0) if z else None


def reference(res, lake):
    kx = 111.32 * math.cos(math.radians(lake.centroid.y))
    rv = hl.rivers_near(lake.buffer(0.03).bounds)
    on = rv[rv.geometry.intersects(lake.buffer(0.3 / kx))]
    if not len(on):
        return None
    near = on[on.geometry.distance(Point(res.lon, res.lat)) * kx < 1.5]
    vals = [float(on.UPLAND_SKM.max())] + ([float(near.UPLAND_SKM.max())] if len(near) else [])
    return min(vals)


def river_basins(res, lake, ref):
    """Level-12 basins upstream of a point on the dam's own river (the HydroRIVERS segment near the dam whose
    upstream area is closest to the reference). For dams whose point falls in a bigger river's basin piece."""
    kx = 111.32 * math.cos(math.radians(lake.centroid.y))
    rv = hl.rivers_near(lake.buffer(0.03).bounds)
    seg = rv[rv.geometry.distance(Point(res.lon, res.lat)) * kx < 1.5]
    if not len(seg):
        return None
    seg = seg.iloc[(seg.UPLAND_SKM - ref).abs().argsort()].iloc[0]
    p = seg.geometry.interpolate(0.25, normalized=True)
    b = hl.basins_in(p.buffer(0.01).bounds)
    hit = b[b.geometry.contains(p)]
    if not len(hit):
        return None
    ids = hl.upstream([int(hit.HYBAS_ID.iloc[0])])
    km2 = float(hl.links().set_index("HYBAS_ID").loc[ids, "SUB_AREA"].sum())
    shp = unary_union(hl.basin_shapes(ids)).buffer(0).simplify(0.0045, preserve_topology=True)
    return {"geojson": mapping(shp), "area_km2": km2,
            "meta": {"source": "HydroBASINS v1c level 12 (local), upstream of the dam's own river (HydroRIVERS)",
                     "outlets": [int(hit.HYBAS_ID.iloc[0])], "basins": len(ids), "up_area_km2": km2, "found_area_km2": km2}}


def one(rid):
    res = catalog.get_reservoir(int(rid[4:]))
    lake = lake_of(rid)
    c = store.read_json(rid, "catchment")
    if lake is None or not c or not c.get("geojson"):
        return f"SKIP {rid} no lake or catchment"
    ref = reference(res, lake)
    old = float(c["area_km2"])
    kx = 111.32 * math.cos(math.radians(lake.centroid.y))
    msg, new = "KEPT", c
    if ref and not 0.67 <= old / ref <= 1.5:
        t = time.time()
        d = dem_catch.catchment(lake, ref)
        if d and 0.5 <= d["area_km2"] / ref <= 2:
            d["meta"]["replaced"] = {"area_km2": round(old, 1), "source": (c.get("meta") or {}).get("source"),
                                     "why": f"{old:.0f} km2 vs river network {ref:.0f} km2"}
            d["meta"]["river_network_km2"] = round(ref, 1)
            new, msg = d, f"TERRAIN ({time.time() - t:.0f}s)"
        else:
            h = hl.catchment(lake, (res.lon, res.lat))          # too big for the terrain: basins from the right lake
            rb = river_basins(res, lake, ref)
            if rb and abs(math.log(rb["area_km2"] / ref)) < abs(math.log(h["area_km2"] / ref)):
                h = rb
            if not d and 0.5 <= h["area_km2"] / ref <= 2 and abs(math.log(h["area_km2"] / ref)) < abs(math.log(old / ref)):
                h["meta"]["replaced"] = {"area_km2": round(old, 1), "why": f"{old:.0f} km2 vs river network {ref:.0f} km2"}
                new, msg = {"geojson": h["geojson"], "meta": h["meta"], "area_km2": h["area_km2"]}, "BASINS"
            else:
                msg = f"UNSURE terrain gave {d and d['area_km2']}, basins {h['area_km2']:.0f}"
    g = shape(new["geojson"]).buffer(0)
    out_km2 = lake.difference(g).area * kx * 110.57
    if out_km2 > 0.01:
        g = g.union(lake.buffer(0.0003)).buffer(0)
        new = {**new, "geojson": mapping(g.simplify(0.0005, preserve_topology=True))}
        new["meta"] = {**(new.get("meta") or {}), "lake_added_km2": round(out_km2, 2)}
        new["area_km2"] = round(float(new["area_km2"]) + out_km2, 1)
        msg += f" +lake {out_km2:.2f} km2"
    if new is not c or msg != "KEPT":
        store.write_json(rid, "catchment", new)
    return f"{msg} {rid} {res.name[:30]}: was {old:.0f}, river network {ref and round(ref)}, now {float(new['area_km2']):.0f} km2"


if __name__ == "__main__":
    ids = [f"gdw-{i}" for i in sys.argv[1:]] or sorted(r for r in store.processed_ids() if r.startswith("gdw-") and store.read_json(r, "summary"))
    with LOG.open("a", encoding="utf-8") as f:
        for rid in ids:
            try:
                m = one(rid)
            except Exception as e:  # noqa: BLE001
                m = f"FAIL {rid} {type(e).__name__}: {str(e)[:150]}"
            if not m.startswith("KEPT") or "+lake" in m:
                print(m, flush=True)
            f.write(m + "\n")
