"""Exposed-bed elevation maps and measured bed change in the drawdown zone, plus a satellite-only
"potential deposition" index for reservoirs (or areas) without levels.

Bed elevation (waterline / occurrence method): within one era we have N images with known water levels.
A pixel at bed elevation z is wet whenever the water level L is above z, so the fraction of images in
which it is wet is f = P(L > z). Hence z = the (1 - f) quantile of that era's levels. This only works in
the drawdown zone (pixels sometimes wet, sometimes dry); permanently wet/dry pixels are left blank.
Comparing two eras gives bed change dz = z_new - z_old (positive = bed rose = deposition).
"""
from __future__ import annotations

import math

import ee
import numpy as np
import pandas as pd

from . import gee
from .catalog import Reservoir
from .config import GRID_CELL_M
from .water import Geo, collection, daily_mosaics, geo_for, water_bands

MIN_IMAGES_PER_ERA = 40         # fewer images place bed heights too coarsely
F_MIN, F_MAX = 0.03, 0.97
STABLE_BAND_M = 0.5            # |dz| below this is treated as "no detectable change"
CLASS_BREAKS = [(-1e9, -STABLE_BAND_M, "Possible erosion"), (-STABLE_BAND_M, STABLE_BAND_M, "Stable"),
                (STABLE_BAND_M, 1.0, "Low deposition"), (1.0, 2.0, "Moderate deposition"),
                (2.0, 1e9, "High deposition")]


def _era_collection(geo: Geo, pairs: pd.DataFrame) -> ee.ImageCollection:
    cols = []
    for sensor, g in pairs.groupby("sensor"):
        dates = sorted(g.date.dt.strftime("%Y-%m-%d").unique().tolist())
        start = dates[0]
        end = (pd.Timestamp(dates[-1]) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        cols.append(daily_mosaics(collection(sensor, geo, start, end)).filter(ee.Filter.inList("date", dates)))
    out = cols[0]
    for c in cols[1:]:
        out = out.merge(c)
    return out


def era_bed(geo: Geo, pairs: pd.DataFrame) -> ee.Image:
    """Bands: z (bed elevation, m), f (wet fraction), n (valid observations). Masked outside the
    drawdown zone (pixels that are always wet or always dry have no measurable bed)."""
    full = era_bed_unmasked(geo, pairs)
    f, n = full.select("f"), full.select("n")
    ok = n.gte(5).And(f.gt(F_MIN)).And(f.lt(F_MAX)).And(geo.zone.unmask(0))
    return full.updateMask(ok)


def era_bed_unmasked(geo: Geo, pairs: pd.DataFrame) -> ee.Image:
    """Same bands as era_bed, without the drawdown-zone mask (used for 3D views)."""
    wb = _era_collection(geo, pairs).map(lambda im: water_bands(im, geo).select(["water", "valid"]))
    n = wb.select("valid").sum()
    wet = wb.select("water").sum()
    f = wet.divide(n.max(1)).rename("f")
    levels = np.sort(pairs.level_m.to_numpy(float))
    xs = np.linspace(0, 1, 51)
    ys = np.quantile(levels, xs)
    z = ee.Image(1).subtract(f).interpolate(xs.tolist(), ys.tolist(), "clamp").rename("z")
    return ee.Image.cat([z, f, n.rename("n")])


def choose_eras(pairs_with_era: pd.DataFrame) -> tuple[str, str] | None:
    """Oldest and newest eras with enough images to map the bed."""
    counts = pairs_with_era.groupby("era").size()
    ok = sorted([e for e, c in counts.items() if c >= MIN_IMAGES_PER_ERA])
    return (ok[0], ok[-1]) if len(ok) >= 2 else None


def _grid_scale(region_km2: float) -> float:
    cells = region_km2 * 1e6 / GRID_CELL_M ** 2
    return GRID_CELL_M if cells <= 6000 else round(GRID_CELL_M * math.sqrt(cells / 6000))


def classify(dz: float) -> str:
    for lo, hi, name in CLASS_BREAKS:
        if lo <= dz < hi:
            return name
    return "No data"


def corrected_dz(geo: Geo, old: ee.Image, new: ee.Image) -> tuple[ee.Image, ee.Number]:
    """Bed change new - old, corrected with stable banks: steep banks with no loss of water frequency
    should not change, so their median change is a measurement offset between the eras (level datum,
    image sampling) and is removed everywhere."""
    dz_raw = new.select("z").subtract(old.select("z")).rename("dz")
    p30 = ee.Projection("EPSG:4326").atScale(30)
    slope = ee.Terrain.slope(ee.ImageCollection("COPERNICUS/DEM/GLO30_2024_1").select("DEM").mosaic()
                             .setDefaultProjection(p30))
    no_loss = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("change_abs").gt(-10).unmask(1)
    off = dz_raw.updateMask(slope.gt(6).And(no_loss)).reduceRegion(
        ee.Reducer.median(), geo.region, geo.scale, maxPixels=1e10, tileScale=4).get("dz")
    offset = ee.Number(ee.Algorithms.If(off, off, 0))
    return dz_raw.subtract(offset).rename("dz"), offset


def bed_change(res: Reservoir, pairs_with_era: pd.DataFrame) -> tuple[dict, pd.DataFrame] | None:
    """Measured bed change between the oldest and newest eras in the drawdown zone.
    Returns (summary, grid cells) or None when there are not enough level-matched images."""
    eras = choose_eras(pairs_with_era)
    if not eras:
        return None
    geo = geo_for(res)
    old = era_bed(geo, pairs_with_era[pairs_with_era.era == eras[0]])
    new = era_bed(geo, pairs_with_era[pairs_with_era.era == eras[1]])
    dz, offset = corrected_dz(geo, old, new)
    pa = ee.Image.pixelArea()
    stats = ee.Image.cat([
        dz.max(0).multiply(pa).rename("dep_m3"),
        dz.min(0).multiply(pa).rename("ero_m3"),
        dz.mask().multiply(pa).divide(1e6).rename("area_km2"),
    ]).reduceRegion(ee.Reducer.sum(), geo.region, geo.scale, maxPixels=1e10, tileScale=4).getInfo()
    mean_dz = dz.reduceRegion(ee.Reducer.mean(), geo.region, geo.scale, maxPixels=1e10, tileScale=4).getInfo()
    cell = _grid_scale(geo.region_km2)
    proj = ee.Projection("EPSG:3857").atScale(cell)
    p30 = ee.Projection("EPSG:4326").atScale(30)     # composites of many images have no projection of their own
    zone = geo.zone.unmask(0).setDefaultProjection(p30)
    grid = (ee.Image.cat([dz, dz.mask().rename("cover")]).unmask(0, False).setDefaultProjection(p30)
            .updateMask(zone.reduceResolution(ee.Reducer.max(), maxPixels=4096).reproject(proj))
            .reduceResolution(ee.Reducer.mean(), maxPixels=4096).reproject(proj))
    pts = grid.sample(region=geo.region, projection=proj, geometries=True, dropNulls=True).getInfo()
    rows = []
    for ftr in pts["features"]:
        p = ftr["properties"]
        lon, lat = ftr["geometry"]["coordinates"]
        cover = p.get("cover", 0)
        mean_dz_cell = p["dz"] / cover if cover > 0.05 else None
        rows.append({"lon": lon, "lat": lat, "cover": round(cover, 3),
                     "dz_m": None if mean_dz_cell is None else round(mean_dz_cell, 3),
                     "class": "No data" if mean_dz_cell is None else classify(mean_dz_cell)})
    cells = pd.DataFrame(rows)
    if len(cells):
        cells.insert(0, "cell_id", [f"{res.id}-{i:05d}" for i in range(len(cells))])
    summary = {
        "old_era": eras[0], "new_era": eras[1], "cell_size_m": cell,
        "mapped_area_km2": stats.get("area_km2"),
        "deposition_mcm": (stats.get("dep_m3") or 0) / 1e6,
        "erosion_mcm": (stats.get("ero_m3") or 0) / 1e6,
        "net_change_mcm": ((stats.get("dep_m3") or 0) + (stats.get("ero_m3") or 0)) / 1e6,
        "mean_dz_m": mean_dz.get("dz"),
        "images_old": int((pairs_with_era.era == eras[0]).sum()),
        "images_new": int((pairs_with_era.era == eras[1]).sum()),
        "stable_band_m": STABLE_BAND_M,
        "stable_bank_offset_m": offset.getInfo(),
    }
    return summary, cells


def bed_layers(res: Reservoir, pairs_with_era: pd.DataFrame, old_era: str, new_era: str) -> dict[str, str]:
    geo = geo_for(res)
    old = era_bed(geo, pairs_with_era[pairs_with_era.era == old_era])
    new = era_bed(geo, pairs_with_era[pairs_with_era.era == new_era])
    dz, _ = corrected_dz(geo, old, new)
    lv = pairs_with_era.level_m
    zvis = {"min": float(lv.quantile(.02)), "max": float(lv.quantile(.98)),
            "palette": ["5e3c99", "b2abd2", "f7f7f7", "fdb863", "e66101"]}
    return {
        "bed_old": gee.tile_url(old.select("z"), zvis),
        "bed_new": gee.tile_url(new.select("z"), zvis),
        "dz": gee.tile_url(dz, {"min": -3, "max": 3, "palette": ["2166ac", "92c5de", "f7f7f7", "f4a582", "b2182b"]}),
    }


# ------------------------------------------------------------------ satellite-only potential zones
def potential_deposition(res: Reservoir, inlets: list[dict]) -> tuple[ee.Image, dict]:
    """Heuristic index 0..1 of where deposition is LIKELY (Modelled - not a measurement):
       50 % long-term loss of water frequency (JRC change 1984-99 -> 2000-21, i.e. land creeping in)
       30 % closeness to river inlets (coarse sediment drops first where rivers slow down)
       20 % shallowness (part of the drawdown zone rather than permanently deep water)."""
    geo = geo_for(res)
    jrc = ee.Image("JRC/GSW1_4/GlobalSurfaceWater")
    loss = jrc.select("change_abs").unmask(0).mask(ee.Image(1)).multiply(-1).max(0).divide(100).min(1)
    shallow = ee.Image(100).subtract(geo.occ).divide(100).clamp(0, 1)
    length_m = max(3000.0, math.sqrt(geo.region_km2) * 1000 * 0.3)
    if inlets:
        pts = ee.FeatureCollection([ee.Feature(ee.Geometry.Point(i["lon"], i["lat"])) for i in inlets])
        dist = pts.distance(searchRadius=length_m * 6, maxError=50)
        near = dist.divide(length_m).multiply(-1).exp().unmask(0)
    else:
        near = ee.Image(0)
    idx = (loss.multiply(0.5).add(near.multiply(0.3)).add(shallow.multiply(0.2))
           .updateMask(geo.zone.unmask(0)).clip(geo.region).rename("potential"))
    q = idx.reduceRegion(ee.Reducer.percentile([50, 90]), geo.region, geo.scale, maxPixels=1e10,
                         tileScale=4).getInfo()
    return idx, {"p50": q.get("potential_p50"), "p90": q.get("potential_p90"),
                 "weights": {"water_frequency_loss": .5, "inlet_proximity": .3, "shallowness": .2},
                 "inlet_scale_m": length_m}


def potential_cells(res: Reservoir, idx: ee.Image, thresholds: dict) -> pd.DataFrame:
    geo = geo_for(res)
    cell = _grid_scale(geo.region_km2)
    proj = ee.Projection("EPSG:3857").atScale(cell)
    grid = idx.reduceResolution(ee.Reducer.mean(), maxPixels=4096).reproject(proj)
    pts = grid.sample(region=geo.region, projection=proj, geometries=True, dropNulls=True).getInfo()
    p50, p90 = thresholds.get("p50") or 0, thresholds.get("p90") or 1
    rows = []
    for f in pts["features"]:
        v = f["properties"]["potential"]
        lon, lat = f["geometry"]["coordinates"]
        rows.append({"lon": lon, "lat": lat, "potential": round(v, 3),
                     "class": "High potential" if v >= p90 else ("Medium potential" if v >= p50 else "Low potential")})
    return pd.DataFrame(rows)


def potential_layer(idx: ee.Image) -> str:
    return gee.tile_url(idx, {"min": 0, "max": 0.7, "palette": ["ffffcc", "fed976", "fd8d3c", "e31a1c", "800026"]})


def cell_polygon(lon: float, lat: float, size_m: float) -> list[list[float]]:
    """Square around a cell centre (EPSG:3857 grid -> approx. lon/lat square)."""
    half = size_m / 2
    dlat = half / 111_320
    dlon = half / (111_320 * math.cos(math.radians(lat)))
    # EPSG:3857 cells are size_m in projected metres -> on the ground they are size_m*cos(lat)
    dlat *= math.cos(math.radians(lat))
    dlon *= math.cos(math.radians(lat))
    return [[lon - dlon, lat - dlat], [lon + dlon, lat - dlat], [lon + dlon, lat + dlat],
            [lon - dlon, lat + dlat], [lon - dlon, lat - dlat]]
