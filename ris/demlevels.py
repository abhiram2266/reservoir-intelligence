"""Water levels from terrain, for reservoirs that no altimeter passes over.

Measured, not modelled: the Copernicus GLO-30 DEM (TanDEM-X, 2011-2015) records the ground around each
lake. Its water-body mask (WBM) marks what was water when the DEM was made; there the DEM is a flattened
water surface at h0 and says nothing about the bed. Above h0 every DEM pixel is real ground.

For an image whose water area A is larger than the DEM's own water area A0, the lake's edge lies on
mapped ground, and the level is the height h at which the possible-water zone holds exactly A:
    C(h) = A0 + area{ zone land pixels with DEM <= h },   level = C^-1(A)
Images with A <= A0 (+ a margin for mask noise) get no level: below h0 nothing was measured, and nothing
is filled in. The zone is the same connected, level-capped possible-water zone the area series uses, so
area and hypsometry count the same ground.

Uncertainty per level: DEM vertical error (DEM_ERR_M) combined with the water mask's edge error (one
pixel around the shoreline) turned into height through the local slope dA/dh."""
from __future__ import annotations

import math
from typing import Any

import ee
import numpy as np
import pandas as pd
from shapely.geometry import shape

from ris import gee, store
from ris.catalog import Reservoir

DEM = "COPERNICUS/DEM/GLO30_2024_1"
NASADEM = "NASA/NASADEM_HGT/001"
SOURCE = "Terrain shoreline (Copernicus DEM + NASADEM)"
BIN_M = 0.25
DEM_ERR_M = 2.0          # GLO-30 absolute vertical error in this terrain class is ~2 m (LE90 < 4 m)
PIX_M = 30.0
A0_MARGIN = 1.05         # image area must exceed the DEM water area by 5 % to count as "above h0"
RULE = "dem-hypso-v2"


def hypsometry(res: Reservoir) -> dict[str, Any]:
    """One Earth Engine call: DEM histogram over the zone's land, and the DEM water surface (h0, A0)."""
    old = store.read_json(res.id, "dem_hypso")
    if old and old.get("rule") == RULE:
        return old
    zone = store.read_json(res.id, "zone")
    if not zone or not zone.get("geojson"):
        raise ValueError("no possible-water zone yet (run the water step first)")
    gee.init()
    geom = gee.to_ee(shape(zone["geojson"]))
    col = ee.ImageCollection(DEM).filterBounds(geom)
    cop = col.select("DEM").mosaic()
    cop_w = col.select("WBM").mosaic().gt(0)
    nas = ee.Image(NASADEM)
    nas_w = nas.select("swb").gt(0)
    # ground seen dry by either survey: Copernicus (2011-15) first, else NASADEM (Feb 2000, often lower water
    # and, for dams built after 2000, the valley before it flooded)
    land = cop.updateMask(cop_w.Not()).unmask(nas.select("elevation").updateMask(nas_w.Not()).toFloat()).rename("land")
    water = cop_w.And(nas_w)
    land = land.updateMask(water.Not())
    px = ee.Image.pixelArea()
    hist = gee.getinfo_retry(land.reduceRegion(ee.Reducer.histogram(maxBuckets=4096, minBucketWidth=BIN_M), geom, PIX_M,
                                               maxPixels=1e10, bestEffort=True))
    wat = gee.getinfo_retry(ee.Dictionary({
        "h0_cop": cop.updateMask(water).reduceRegion(ee.Reducer.median(), geom, PIX_M, maxPixels=1e10, bestEffort=True).get("DEM"),
        "h0_nas": nas.select("elevation").updateMask(water).reduceRegion(ee.Reducer.median(), geom, PIX_M, maxPixels=1e10, bestEffort=True).get("elevation"),
        "a0": px.updateMask(water).reduceRegion(ee.Reducer.sum(), geom, PIX_M, maxPixels=1e10, bestEffort=True).get("area"),
        "a_nas_only": px.updateMask(cop_w.And(nas_w.Not())).reduceRegion(ee.Reducer.sum(), geom, PIX_M, maxPixels=1e10, bestEffort=True).get("area"),
    }))
    land = hist
    h0s = [v for v in (wat.get("h0_cop"), wat.get("h0_nas")) if v is not None]
    wat["h0"] = min(h0s) if h0s else None
    h = (land or {}).get("land") or {}
    out = {"rule": RULE, "dem": DEM, "bin_m": h.get("bucketWidth"), "min_m": h.get("bucketMin"),
           "counts": h.get("histogram") or [], "pixel_km2": (PIX_M ** 2) / 1e6,
           "h0_m": wat.get("h0"), "a0_km2": (wat.get("a0") or 0) / 1e6,
           "nasadem_extra_km2": round((wat.get("a_nas_only") or 0) / 1e6, 3)}
    store.write_json(res.id, "dem_hypso", out)
    return out


def curve(hy: dict[str, Any]) -> pd.DataFrame | None:
    """Cumulative area C(h) above the DEM water surface, from the land histogram."""
    if not hy.get("counts") or hy.get("min_m") is None:
        return None
    n = np.asarray(hy["counts"], float)
    z = hy["min_m"] + hy["bin_m"] * (np.arange(len(n)) + 1)       # upper edge of each bucket
    h0 = hy.get("h0_m")
    a0 = float(hy.get("a0_km2") or 0)
    if h0 is not None:
        keep = z > h0
        below = n[~keep].sum() * hy["pixel_km2"]                   # land lower than the water surface: not connected
        n, z = n[keep], z[keep]
    else:
        below = 0.0
    area = a0 + np.cumsum(n) * hy["pixel_km2"]
    return pd.DataFrame({"level_m": z, "area_km2": area}).assign(land_below_h0_km2=below)


def levels_from_areas(res: Reservoir, water: pd.DataFrame, min_clear: float = 0.8) -> tuple[pd.DataFrame, dict]:
    """Levels for every clear image whose lake is bigger than the DEM's own water body."""
    hy = hypsometry(res)
    c = curve(hy)
    info = {"rule": RULE, "h0_m": hy.get("h0_m"), "a0_km2": round(hy.get("a0_km2") or 0, 3), "dem_error_m": DEM_ERR_M}
    if c is None or len(c) < 4:
        info["status"] = "no terrain above the DEM water surface in the zone"
        return pd.DataFrame(columns=["date", "area_km2", "level_m", "level_unc_m", "sensor", "clear_frac"]), info
    w = water[(water.get("usable", True) == True) & (water.clear_frac >= min_clear)].copy()  # noqa: E712
    if "outlier" in w:
        w = w[w.outlier != True]  # noqa: E712
    a_lo = max(info["a0_km2"] * A0_MARGIN, float(c.area_km2.iloc[0]))
    a_hi = float(c.area_km2.iloc[-1])
    w = w[(w.area_km2 > a_lo) & (w.area_km2 <= a_hi)]
    lv = np.interp(w.area_km2, c.area_km2, c.level_m)
    # edge error: one pixel all round the shoreline; perimeter of an equal-area circle is a lower bound,
    # lakes are dendritic, so x3
    per_km = 3 * 2 * np.sqrt(np.pi * w.area_km2.to_numpy())
    da_km2 = per_km * PIX_M / 1000
    slope = np.gradient(c.area_km2.to_numpy(), c.level_m.to_numpy())    # km2 per m
    s = np.interp(lv, c.level_m, np.maximum(slope, 1e-3))
    unc = np.sqrt(DEM_ERR_M ** 2 + (da_km2 / s) ** 2)
    out = pd.DataFrame({"date": pd.to_datetime(w.date), "area_km2": w.area_km2.to_numpy(), "level_m": lv,
                        "level_unc_m": unc, "sensor": w.sensor.to_numpy(), "clear_frac": w.clear_frac.to_numpy()})
    info.update(status="ok", images=int(len(out)), range_m=[round(float(lv.min()), 2), round(float(lv.max()), 2)] if len(out) else None,
                measured_above_m=hy.get("h0_m"))
    return out.sort_values("date").reset_index(drop=True), info
