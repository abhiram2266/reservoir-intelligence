"""Catchment, river inlets and feeding rivers from local HydroSHEDS files (no Earth Engine, no network).

  * HydroBASINS v1c level 12, Asia (data/raw/hydrobasins12/hybas_as_lev12_v1c.zip): the same basins and IDs
    as the Earth Engine table WWF/HydroSHEDS/v1/Basins/hybas_12, so saved basin lists stay valid.
  * HydroRIVERS v1.0, Asia (data/raw/hydrorivers/HydroRIVERS_v10_as_shp.zip): river lines with upstream
    area (UPLAND_SKM) and downstream links (NEXT_DOWN).

Catchment rule (whole lake): every level-12 basin holding a real share of the lake at full level, plus the
dam's own basin when the dam point sits at the lake, but never a basin downstream of the dam; the
catchment is everything upstream of those. A lake held by several dams or fed by two valleys (Idukki,
Tandula) spans more than one basin, and a single-outlet rule cut such lakes in two.

Inlets: where the biggest rivers cross into the lake at full level (HydroRIVERS segments crossing the
lake edge, away from the dam, smaller than the river at the dam). Rivers: each inlet's main stem traced
upstream (always the bigger branch) to the catchment edge.
"""
from __future__ import annotations

import math
from collections import defaultdict, deque
from functools import lru_cache

import numpy as np
import pandas as pd
from shapely.geometry import Point, mapping
from shapely.ops import unary_union

from .config import ROOT

BASINS = ROOT / "data" / "raw" / "hydrobasins12" / "hybas_as_lev12_v1c.zip"
RIVERS = ROOT / "data" / "raw" / "hydrorivers" / "HydroRIVERS_v10_as_shp.zip"
CACHE = ROOT / "data" / "raw" / "hydrobasins12" / "links.parquet"
BASINS_GPKG = ROOT / "data" / "raw" / "hydrobasins12" / "basins_india.gpkg"    # cut to 66-99 E, 5-38 N once
RIVERS_GPKG = ROOT / "data" / "raw" / "hydrorivers" / "rivers_india.gpkg"
LAKE_SHARE = 0.02            # a basin must hold >= 2 % of the lake (and >= 0.2 km2) to count
DAM_NEAR_KM = 1.5
INLET_BAND_KM = 1.5
DAM_KEEP_OUT_KM = 3.0
MIN_INLET_SHARE = 0.02


def available() -> bool:
    return BASINS.exists() and RIVERS.exists() and BASINS.stat().st_size >= 80_000_000 \
        and RIVERS.stat().st_size >= 90_000_000


def _km2(g, lat: float) -> float:
    return g.area * 111.32 * 110.57 * math.cos(math.radians(lat))


@lru_cache(1)
def links() -> pd.DataFrame:
    """HYBAS_ID, NEXT_DOWN, SUB_AREA, UP_AREA for all Asian level-12 basins (cached as parquet)."""
    if CACHE.exists():
        return pd.read_parquet(CACHE)
    import pyogrio
    df = pyogrio.read_dataframe(f"zip://{BASINS}!hybas_as_lev12_v1c.shp", columns=["HYBAS_ID", "NEXT_DOWN", "SUB_AREA", "UP_AREA"],
                                read_geometry=False)
    df = pd.DataFrame(df).astype({"HYBAS_ID": "int64", "NEXT_DOWN": "int64"})
    df.to_parquet(CACHE)
    return df


def basins_in(bbox) -> "pd.DataFrame":
    import pyogrio
    return pyogrio.read_dataframe(BASINS_GPKG, bbox=tuple(bbox), columns=["HYBAS_ID", "NEXT_DOWN", "UP_AREA"])


def basin_shapes(ids: list[int]):
    """Geometries of the given basins (read by bounding box around them, then filtered)."""
    import pyogrio
    ids = set(int(i) for i in ids)
    gdf = pyogrio.read_dataframe(BASINS_GPKG, columns=["HYBAS_ID"])
    gdf = gdf[gdf.HYBAS_ID.astype("int64").isin(ids)]
    return list(gdf.geometry)


def outlets(lake, dam: tuple[float, float]) -> tuple[list[int], dict]:
    lat = lake.centroid.y
    lake_km2 = _km2(lake, lat)
    b = basins_in(lake.buffer(0.02).bounds)
    b["in_lake"] = [_km2(g.intersection(lake), lat) for g in b.geometry]
    dam_pt = Point(*dam)
    hit = b[b.geometry.contains(dam_pt)]
    dam_id = int(hit.HYBAS_ID.iloc[0]) if len(hit) else None
    held = [int(h) for h, km2 in zip(b.HYBAS_ID, b.in_lake) if km2 >= max(LAKE_SHARE * lake_km2, 0.2)]
    down = dict(zip(links().HYBAS_ID, links().NEXT_DOWN))
    below, h = set(), down.get(dam_id) if dam_id else None
    while h and len(below) < 1000:
        below.add(int(h))
        h = down.get(int(h))
    near = lake.distance(dam_pt) * 111.0 < DAM_NEAR_KM
    out = ([dam_id] if dam_id and (near or not held) else []) + [x for x in held if x != dam_id and x not in below]
    return out, {"dam_basin": dam_id, "dam_at_lake": bool(near), "lake_km2": round(lake_km2, 2),
                 "dropped_below_dam": [x for x in held if x in below]}


def upstream(outs: list[int]) -> list[int]:
    L = links()
    children: dict[int, list[int]] = defaultdict(list)
    for hid, nxt in zip(L.HYBAS_ID, L.NEXT_DOWN):
        children[int(nxt)].append(int(hid))
    found, q = set(outs), deque(outs)
    while q:
        for c in children.get(q.popleft(), []):
            if c not in found:
                found.add(c)
                q.append(c)
    return sorted(found)


def catchment(lake, dam: tuple[float, float]) -> dict:
    """{"basin_ids", "geojson", "area_km2", "meta"} for the lake (shapely, lon/lat) and dam point."""
    outs, meta = outlets(lake, dam)
    ids = upstream(outs)
    L = links().set_index("HYBAS_ID")
    km2 = float(L.loc[ids, "SUB_AREA"].sum())
    shp = unary_union(basin_shapes(ids)).buffer(0)
    shp = shp.simplify(0.0045, preserve_topology=True)        # ~500 m, as before
    meta.update(outlets=outs, basins=len(ids), source="HydroBASINS v1c level 12 (local), whole-lake rule")
    return {"basin_ids": ids, "geojson": mapping(shp), "area_km2": km2,
            "meta": {**meta, "up_area_km2": km2, "found_area_km2": km2}}


def rivers_near(bbox):
    import pyogrio
    return pyogrio.read_dataframe(RIVERS_GPKG, bbox=tuple(bbox),
                                  columns=["HYRIV_ID", "NEXT_DOWN", "MAIN_RIV", "UPLAND_SKM", "ORD_STRA"])


def inlets(lake, dam: tuple[float, float], n: int = 3) -> list[dict]:
    """Biggest rivers entering the lake: [{lon, lat, upstream_km2, share_of_dam_catchment}]."""
    lat = lake.centroid.y
    kx = 111.32 * math.cos(math.radians(lat))
    dam_pt = Point(*dam)
    r = rivers_near(lake.buffer(0.05).bounds)
    near_dam = r[r.geometry.distance(dam_pt) * kx < DAM_KEEP_OUT_KM]
    dam_up = float(near_dam.UPLAND_SKM.max()) if len(near_dam) else float(r.UPLAND_SKM.max())
    edge = lake.boundary
    band = lake.buffer(INLET_BAND_KM / kx).difference(lake)
    c = r[r.geometry.intersects(edge) | r.geometry.intersects(band)]
    c = c[(c.geometry.distance(dam_pt) * kx >= DAM_KEEP_OUT_KM) & (c.UPLAND_SKM < 0.95 * dam_up)]
    # One crossing per river: a river that winds in and out of the lake edge crosses it several times; a
    # candidate on the same stream as an inlet already taken (one drains into the other) is skipped.
    down = dict(zip(r.HYRIV_ID.astype(int), r.NEXT_DOWN.astype(int)))

    def chain(h, n=400):
        out_ = []
        while h and h in down and len(out_) < n:
            out_.append(h)
            h = down[h]
        return out_
    taken: list[tuple] = []
    out: list[dict] = []
    for _, s in c.sort_values("UPLAND_SKM", ascending=False).iterrows():
        if out and s.UPLAND_SKM < MIN_INLET_SHARE * max(dam_up, out[0]["upstream_km2"]):
            break
        x = s.geometry.intersection(edge)
        p = (x.representative_point() if not x.is_empty else
             s.geometry.interpolate(s.geometry.project(lake.centroid)))
        if not x.is_empty and x.geom_type.startswith("Multi"):
            p = min(x.geoms, key=lambda g: g.distance(Point(s.geometry.coords[0])))
        if any(Point(o["lon"], o["lat"]).distance(p) * kx < 8 for o in out):
            continue
        me = int(s.HYRIV_ID)
        ch = chain(me)
        # same stream: this crossing lies downstream of one taken, or one taken lies downstream of it (two
        # rivers that only meet inside the lake share their lower course but are different rivers)
        if any(me in t_ch or t_id in ch for t_id, t_ch in taken):
            continue
        taken.append((me, set(ch)))
        out.append({"lon": round(p.x, 5), "lat": round(p.y, 5), "upstream_km2": round(float(s.UPLAND_SKM), 1),
                    "share_of_dam_catchment": round(float(s.UPLAND_SKM) / dam_up, 3) if dam_up else None,
                    "hyriv_id": int(s.HYRIV_ID)})
        if len(out) >= n:
            break
    return out


def main_stem(hyriv_id: int, catch, lake, max_segments: int = 4000):
    """The river line from the lake edge up the main stem (bigger branch at every fork) to the catchment
    edge, as a shapely line (lon/lat) clipped to the catchment and with the part inside the lake removed."""
    from shapely.ops import linemerge
    r = rivers_near(catch.bounds)
    up: dict[int, list] = defaultdict(list)
    geom, area = {}, {}
    for hid, nxt, ua, g in zip(r.HYRIV_ID, r.NEXT_DOWN, r.UPLAND_SKM, r.geometry):
        up[int(nxt)].append(int(hid))
        geom[int(hid)], area[int(hid)] = g, float(ua)
    if hyriv_id not in geom:
        return None
    chain, h = [hyriv_id], hyriv_id
    while up.get(h) and len(chain) < max_segments:
        h = max(up[h], key=lambda k: area.get(k, 0))
        chain.append(h)
    u = unary_union([geom[k] for k in chain])
    line = linemerge(u) if u.geom_type == "MultiLineString" else u
    line = line.intersection(catch.buffer(0.002)).difference(lake.buffer(-0.0005))
    return None if line.is_empty else line.simplify(0.0005)


def branches(hyriv_id: int, catch, lake, min_share: float = 0.08, max_n: int = 6):
    """Big side rivers of an inlet's main stem: every river joining the main stem whose own upstream area is at
    least min_share of the inlet's, each traced up its own main stem. [(upstream_km2, shapely line)], biggest first.
    Drawn thinner than the main river so a big basin (Sutlej: Spiti, Baspa) reads as a river system."""
    r = rivers_near(catch.bounds)
    up: dict[int, list] = defaultdict(list)
    geom, area = {}, {}
    for hid, nxt, ua, g in zip(r.HYRIV_ID, r.NEXT_DOWN, r.UPLAND_SKM, r.geometry):
        up[int(nxt)].append(int(hid))
        geom[int(hid)], area[int(hid)] = g, float(ua)
    if hyriv_id not in geom:
        return []
    total = area[hyriv_id]
    side, h, n = [], hyriv_id, 0
    while up.get(h) and n < 4000:
        kids = sorted(up[h], key=lambda k: -area.get(k, 0))
        side += [k for k in kids[1:] if area.get(k, 0) >= min_share * total]
        h, n = kids[0], n + 1
    out = []
    for s in sorted(side, key=lambda k: -area[k])[:max_n]:
        g = main_stem(s, catch, lake)
        if g is not None:
            out.append((area[s], g))
    return out
