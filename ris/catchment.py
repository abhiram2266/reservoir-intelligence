"""Catchment (all land draining into the reservoir) from HydroBASINS level 12, sub-basins for
ranking, river inlets from MERIT Hydro, and dams upstream that trap sediment before it arrives."""
from __future__ import annotations

import math
from collections import defaultdict, deque

import ee
import numpy as np
import pandas as pd
from shapely.geometry import Point, shape

from . import gee
from .catalog import Reservoir, load_catalog
from .water import geo_for

HYBAS = "WWF/HydroSHEDS/v1/Basins/hybas_{level}"
MERIT = "MERIT/Hydro/v1_0_1"


def _lake_shape(res: Reservoir):
    """The lake as drawn on the map: catalogue polygon joined with the latest water outline and the
    possible-water zone (full level), whichever exist."""
    from shapely.ops import unary_union
    from . import store
    parts = [res.polygon] if res.polygon is not None else []
    for key in ("water_now", "zone"):
        g = (store.read_json(res.id, key) or {}).get("geojson")
        if g:
            try:
                parts.append(shape(g).buffer(0))
            except Exception:  # noqa: BLE001
                pass
    return unary_union(parts).buffer(0) if parts else None


def _links(box: ee.Geometry) -> list[list]:
    return (ee.FeatureCollection(HYBAS.format(level=12)).filterBounds(box)
            .reduceColumns(ee.Reducer.toList(4), ["HYBAS_ID", "NEXT_DOWN", "SUB_AREA", "UP_AREA"]).getInfo()["list"])


def outlet_basins(res: Reservoir) -> list[int]:
    """Level-12 basins whose land drains into the lake: every basin holding a real share of the lake (a lake
    fed by two valleys, or held by several dams, spans more than one: Idukki, Tandula) plus the dam's own
    basin, but never a basin downstream of the dam (water drawn below the wall must not pull in the
    whole river basin). The catchment is everything upstream of these."""
    gee.init()
    hb = ee.FeatureCollection(HYBAS.format(level=12))
    dam = ee.Geometry.Point(res.lon, res.lat)
    dam_id = res.attrs.get("hybas_l12")
    dam_id = int(dam_id) if dam_id else int(hb.filterBounds(dam).first().get("HYBAS_ID").getInfo())
    lake = _lake_shape(res)
    if lake is None or lake.is_empty:
        return [dam_id]
    lake_km2 = lake.area * (111.32 ** 2) * math.cos(math.radians(res.lat))
    g = ee.Geometry(lake.simplify(0.0005).__geo_interface__)
    fc = hb.filterBounds(g).map(lambda f: f.set("in_lake", f.geometry().intersection(g, 50).area(50).divide(1e6)))
    rows = fc.reduceColumns(ee.Reducer.toList(2), ["HYBAS_ID", "in_lake"]).getInfo()["list"]
    held = [int(h) for h, km2 in rows if km2 >= max(0.02 * lake_km2, 0.2)]
    b = lake.bounds
    links = _links(ee.Geometry.Rectangle([b[0] - 0.5, b[1] - 0.5, b[2] + 0.5, b[3] + 0.5]))
    down = {int(h): int(n) for h, n, _, _ in links}
    below, h = set(), down.get(dam_id)
    while h and h in down and len(below) < 500:
        below.add(h)
        h = down.get(h)
    # The dam's basin counts only when the dam point sits at the lake (a misplaced point would add a valley).
    near = lake.distance(Point(res.lon, res.lat)) * 111.0 < 1.5
    out = ([dam_id] if near or not held else []) + [h for h in held if h != dam_id and h not in below]
    return out


def upstream_basin_ids(res: Reservoir) -> tuple[list[int], dict]:
    """All level-12 basins draining to any outlet basin (breadth-first search over NEXT_DOWN links).
    Fetches basin links inside a box that is enlarged until the found area matches HydroBASINS' UP_AREA."""
    gee.init()
    outlets = outlet_basins(res)
    hb = ee.FeatureCollection(HYBAS.format(level=12))
    ups = dict(hb.filter(ee.Filter.inList("HYBAS_ID", outlets)).reduceColumns(ee.Reducer.toList(2), ["HYBAS_ID", "UP_AREA"])
               .getInfo()["list"])
    ups = {int(k): float(v) for k, v in ups.items()}
    half_km = max(50.0, 1.6 * math.sqrt(sum(ups.values())))
    for _ in range(5):
        dlat = half_km / 111.0
        dlon = half_km / (111.0 * math.cos(math.radians(res.lat)))
        rows = _links(ee.Geometry.Rectangle([res.lon - dlon, res.lat - dlat, res.lon + dlon, res.lat + dlat]))
        children: dict[int, list[int]] = defaultdict(list)
        sub_area: dict[int, float] = {}
        for hid, nxt, sa, _ in rows:
            children[int(nxt)].append(int(hid))
            sub_area[int(hid)] = float(sa)
        found_all: set[int] = set()
        complete = True
        for o in outlets:
            found, q = [o], deque([o])
            while q:
                for c in children.get(q.popleft(), []):
                    found.append(c)
                    q.append(c)
            if sum(sub_area.get(i, 0) for i in found) < 0.97 * ups.get(o, 0):
                complete = False
            found_all.update(found)
        total = sum(sub_area.get(i, 0) for i in found_all)
        if complete:
            return sorted(found_all), {"up_area_km2": round(total, 1), "found_area_km2": total,
                                       "basins": len(found_all), "outlets": outlets}
        half_km *= 2
    return sorted(found_all), {"up_area_km2": round(total, 1), "found_area_km2": total, "basins": len(found_all),
                               "outlets": outlets, "incomplete": True}


def catchment_geometry(ids: list[int]) -> ee.Geometry:
    return (ee.FeatureCollection(HYBAS.format(level=12)).filter(ee.Filter.inList("HYBAS_ID", ids))
            .union(maxError=200).geometry())


def sub_basins(catch: ee.Geometry, catch_km2: float) -> tuple[ee.FeatureCollection, int]:
    """Pick the HydroBASINS level giving roughly 8-40 sub-basins inside the catchment."""
    for level in range(5, 13):
        typical = {5: 50000, 6: 15000, 7: 5000, 8: 1800, 9: 700, 10: 300, 11: 150, 12: 120}[level]
        if catch_km2 / typical < 8 and level < 12:
            continue
        fc = ee.FeatureCollection(HYBAS.format(level=level)).filterBounds(catch)

        def frac(f):
            inter = f.geometry().intersection(catch, 200).area(200)
            return f.set("frac", inter.divide(f.geometry().area(200)))
        fc = fc.map(frac).filter(ee.Filter.gte("frac", 0.5)).map(
            lambda f: f.setGeometry(f.geometry().intersection(catch, 200)))
        return fc, level
    raise RuntimeError("no sub-basin level found")


INLET_BAND_M = 1500          # inlets are looked for within this distance outside the full-level lake


def find_inlets(res: Reservoir, n: int = 3) -> list[dict]:
    """Main rivers entering the reservoir: the highest upstream-area MERIT Hydro pixels in a thin band just
    outside the lake at full level (where each river meets the water), away from the dam, and never the
    river below the dam (its upstream area is the whole dam's)."""
    gee.init()
    from shapely.geometry import Point as P
    lake = _lake_shape(res)
    if lake is None or lake.is_empty:
        lake = P(res.lon, res.lat).buffer(0.02)
    lake = lake.simplify(0.0005)
    upa = ee.Image(MERIT).select("upa")
    dam = ee.Geometry.Point(res.lon, res.lat)
    dam_upa = upa.reduceRegion(ee.Reducer.max(), dam.buffer(3000), 90).get("upa").getInfo() or 0
    lk = ee.Geometry(lake.__geo_interface__)
    ring = lk.buffer(INLET_BAND_M, 30).difference(lk, 30).difference(dam.buffer(3000), 30)
    img = upa.updateMask(upa.lt(0.95 * dam_upa)) if dam_upa else upa
    stack = img.addBands(ee.Image.pixelLonLat())
    inlets: list[dict] = []
    for _ in range(n):
        r = stack.reduceRegion(ee.Reducer.max(3).setOutputs(["upa", "lon", "lat"]), ring, 90,
                               maxPixels=1e10).getInfo()
        if not r or r.get("upa") is None:
            break
        if inlets and r["upa"] < 0.02 * max(dam_upa, inlets[0]["upstream_km2"]):
            break
        inlets.append({"lon": r["lon"], "lat": r["lat"], "upstream_km2": round(r["upa"], 1),
                       "share_of_dam_catchment": round(r["upa"] / dam_upa, 3) if dam_upa else None})
        ring = ring.difference(ee.Geometry.Point(r["lon"], r["lat"]).buffer(8000), 50)
    return inlets


def upstream_dams(res: Reservoir, catch_geojson: dict) -> pd.DataFrame:
    """Dams inside the catchment (they trap part of the sediment before it reaches this reservoir)."""
    poly = shape(catch_geojson)
    cat = load_catalog()
    minx, miny, maxx, maxy = poly.bounds
    box = cat[(cat.lon.between(minx, maxx)) & (cat.lat.between(miny, maxy)) & (cat.gdw_id != int(
        res.id.split("-")[1]) if res.id.startswith("gdw-") else True)]
    mask = np.array([poly.contains(Point(x, y)) for x, y in zip(box.lon, box.lat)], dtype=bool)
    inside = box[mask] if len(box) else box     # an empty list would select no *columns*
    return inside.sort_values("cap_mcm", ascending=False)[
        ["gdw_id", "display_name", "cap_mcm", "year_dam", "lon", "lat"]].reset_index(drop=True)


def compute(res: Reservoir) -> dict:
    ids, meta = upstream_basin_ids(res)
    geom = catchment_geometry(ids)
    simple = geom.simplify(500)
    gj = simple.getInfo()
    km2 = meta["found_area_km2"]
    return {"basin_ids": ids, "meta": meta, "geojson": gj, "area_km2": km2}
