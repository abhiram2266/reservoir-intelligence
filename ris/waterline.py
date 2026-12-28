"""Historical water levels from shorelines on stable banks (no gauge needed).

Why: free satellite altimetry starts in 2023 (SWOT) and official Indian records online start in 2017,
but Landsat images go back to 1984. On a given day, the shoreline in an image is a contour line: every
point on it sits at the water level. If we know the ground elevation under the shoreline, we know the
level.

The catch: where sediment settles, the ground of the 1990s is lower than today's, so today's
elevations would read the old level too high. We therefore only use shoreline points on *stable
banks*: steep slopes (sediment slides off and does not build up), away from river inlets, and on
ground that is not flagged as a potential deposition zone.

Steps
1. Reference surface R: today's bed in the drawdown zone (bedmap, built with modern levels), the
   Copernicus DEM above the highest modern level.
2. Stable mask S: slope of R > MIN_SLOPE_DEG, more than INLET_EXCLUSION_M from inlets, potential
   deposition index below the reservoir's median.
3. For each image: land pixels touching water (the shoreline), inside S. Level = median R there.
4. Calibrate (constant bias) and test on days with official levels; report RMSE.

R and S are exported once to an Earth Engine asset (in the user's own cloud project) so that the
per-image step does not recompute the bed map every time.
"""
from __future__ import annotations

import os

import time

import ee
import numpy as np
import pandas as pd

from . import gee
from .bedmap import F_MAX, F_MIN, era_bed_unmasked
from .catalog import Reservoir
from .config import GEE_PROJECT
from .water import JRC, SENSORS, collection, daily_mosaics, geo_for, water_bands

DEM = "COPERNICUS/DEM/GLO30_2024_1"
MIN_SLOPE_DEG = 6.0
INLET_EXCLUSION_M = 4000
JRC_LOSS_PCT = 10
MIN_SHORE_PIXELS = 25
# reconstructed levels are only used when they pass this check against observed levels
MAX_MEDIAN_ERROR_M = 1.0
MIN_SHARE_WITHIN_1M = 0.6
ASSET_ROOT = f"projects/{GEE_PROJECT}/assets" if GEE_PROJECT else None


def asset_id(res: Reservoir) -> str:
    return f"{ASSET_ROOT}/ris_{res.id.replace('-', '_')}_shore_ref"


def reference_image(res: Reservoir, pairs: pd.DataFrame, inlets: list[dict], potential: ee.Image | None) -> ee.Image:
    """Bands: ref (elevation m), stable (0/1)."""
    geo = geo_for(res)
    bed = era_bed_unmasked(geo, pairs)
    f = bed.select("f").unmask(0)
    z = bed.select("z").focalMedian(1.5, "circle", "pixels")
    draw = geo.zone.unmask(0).eq(1).And(f.gt(F_MIN)).And(f.lt(F_MAX)).And(bed.select("n").gte(8))
    dem = ee.ImageCollection(DEM).select("DEM").mosaic()
    z_hi = float(pairs.level_m.quantile(0.98))
    dry_above = dem.gt(z_hi)
    ref = dem.updateMask(dry_above).unmask(z.updateMask(draw)).updateMask(draw.Or(dry_above)).rename("ref")
    slope = ee.Terrain.slope(ref.unmask(dem).reproject("EPSG:4326", None, 30)).rename("slope")
    keep = ee.Image(1)
    if inlets:
        pts = ee.FeatureCollection([ee.Feature(ee.Geometry.Point(i["lon"], i["lat"])) for i in inlets])
        keep = keep.And(pts.distance(INLET_EXCLUSION_M * 2).gt(INLET_EXCLUSION_M).unmask(1))
    # Exclude ground with evidence of build-up: water occurrence fell by more than JRC_LOSS_PCT points
    # between 1984-99 and 2000-21 (land creeping into the lake). Shallowness alone is NOT a reason to
    # exclude: the whole upper rim is shallow, and without it high levels cannot be measured.
    change = ee.Image(JRC).select("change_abs")
    keep = keep.And(change.gt(-JRC_LOSS_PCT).unmask(1))
    stable = slope.gt(MIN_SLOPE_DEG).And(keep)
    return ee.Image.cat([ref, stable.rename("stable").unmask(0).toByte(), slope,
                         keep.rename("keep").unmask(0).toByte()]).clip(geo.region)


def export_reference(res: Reservoir, img: ee.Image, wait: bool = True) -> str:
    """Export the reference surface to the user's Earth Engine assets (once per reservoir)."""
    gee.init()
    aid = asset_id(res)
    try:
        ee.data.deleteAsset(aid)
    except ee.EEException:
        pass
    geo = geo_for(res)
    task = ee.batch.Export.image.toAsset(image=img.toFloat(), description=f"ris_shore_{res.id}", assetId=aid,
                                         region=geo.region, scale=30, maxPixels=1e10)
    task.start()
    while wait:
        st = task.status()["state"]
        if st in ("COMPLETED", "FAILED", "CANCELLED"):
            if st != "COMPLETED":
                raise RuntimeError(f"Export {st}: {task.status().get('error_message')}")
            break
        time.sleep(15)
    return aid


def levels_from_shorelines(res: Reservoir, start_year: int = 1985, end_year: int | None = None,
                           sensors: list[str] | None = None, ref: ee.Image | None = None) -> pd.DataFrame:
    """One level per clear image date: median reference elevation along the stable shoreline.
    `ref` is the reference image; if not given, the exported asset is used."""
    gee.init()
    geo = geo_for(res)
    ref = ref if ref is not None else ee.Image(asset_id(res))
    stable = ref.select("stable").eq(1)
    elev = ref.select("ref")
    end_year = end_year or pd.Timestamp.today().year
    jobs = []
    for s in sensors or list(SENSORS):
        y0, y1 = SENSORS[s][2], SENSORS[s][3]
        jobs += [(s, y) for y in range(max(start_year, y0), min(end_year, y1) + 1)]

    def chunk(job):
        sensor, year = job
        col = daily_mosaics(collection(sensor, geo, f"{year}-01-01", f"{year + 1}-01-01"))

        def per(im):
            wb = water_bands(im, geo)
            water = wb.select("water").unmask(0)
            valid = wb.select("valid").unmask(0)
            land = water.Not().And(valid)
            near_water = water.focalMax(1, "square", "pixels")
            shore = land.And(near_water).And(stable).And(
                valid.focalMin(1, "square", "pixels"))          # both sides of the edge must be clear
            vals = elev.updateMask(shore)
            r = vals.reduceRegion(ee.Reducer.percentile([25, 50, 75]).combine(ee.Reducer.count(), "", True),
                                  geo.region, 30, maxPixels=1e9, tileScale=2)
            return ee.Feature(None, r).set("date", im.get("date"), "sensor", sensor)
        return ee.FeatureCollection(col.map(per))

    rows = []
    for fc in gee.getinfo_parallel(chunk, jobs, workers=3):
        rows += [f["properties"] for f in fc["features"]]
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["date", "sensor", "level_m", "iqr_m", "shore_px"])
    df = df.rename(columns={"ref_p50": "level_m", "ref_count": "shore_px"})
    df["iqr_m"] = df.get("ref_p75") - df.get("ref_p25")
    df = df.dropna(subset=["level_m"])
    df = df[df.shore_px >= MIN_SHORE_PIXELS]
    df["date"] = pd.to_datetime(df.date)
    return df[["date", "sensor", "level_m", "iqr_m", "shore_px"]].sort_values("date").reset_index(drop=True)


def calibrate(shore: pd.DataFrame, official: pd.DataFrame, max_iqr_m: float = 6.0) -> tuple[dict, pd.DataFrame]:
    """Bias-correct shoreline levels against official levels on the same day; report accuracy.
    Uses only images whose shoreline heights agree (small spread)."""
    s = shore[shore.iqr_m <= max_iqr_m].copy()
    m = s.merge(official[["date", "level_m"]].rename(columns={"level_m": "official_m"}), on="date", how="inner")
    if len(m) < 10:
        return {"matched_days": int(len(m)), "usable": False}, s.assign(level_cal_m=np.nan)
    bias = float(np.median(m.level_m - m.official_m))
    err = (m.level_m - bias) - m.official_m
    # robust: drop gross misses (wrong shoreline) before reporting
    good = np.abs(err - err.median()) <= 4 * 1.4826 * np.median(np.abs(err - err.median())) + 0.5
    summary = {"matched_days": int(len(m)), "bias_m": round(bias, 2),
               "rmse_m": round(float(np.sqrt((err[good] ** 2).mean())), 2),
               "mae_m": round(float(np.abs(err[good]).mean()), 2),
               "share_within_1m": round(float((np.abs(err) <= 1).mean()), 2),
               "rejected_share": round(float(1 - good.mean()), 2), "usable": True}
    s["level_cal_m"] = s.level_m - bias
    return summary, s


# ------------------------------------------------------------------ wet/dry split on stable points
# Faster and more robust than following the edge line: every stable-bank point with known elevation z is
# either wet (level > z) or dry (level < z) in an image. The level is the height that best separates the
# wet points from the dry ones. Reference heights are computed once and stored locally (shore_ref.npz),
# then sent to Earth Engine as points, so no Earth Engine asset folder is needed.
HIST_LO, HIST_HI, HIST_BINS = 200.0, 260.0, 240          # 0.25 m bins (shifted per reservoir below)


MAX_GRID_PIXELS = 4_000_000     # ~32 MB per reservoir as int16 x 4 bands; coarser grid for very large lakes
TILE_PX = 1024
REF_OFFSET_DM = 20_000   # int16 decimetres shifted so heights from about -1,200 m to 5,270 m fit


def reference_grid(res: Reservoir, img: ee.Image, step_m: float = 30.0) -> dict:
    """Download the ref / stable / slope / keep bands once as numpy arrays.

    Packed as int16 (ref in decimetres) and fetched in tiles so that large reservoirs stay under Earth
    Engine's per-request limit. The grid is coarsened above MAX_GRID_PIXELS (large lakes need fewer
    pixels to find thousands of bank points)."""
    minx, miny, maxx, maxy = res.polygon.buffer(0.01).bounds
    step = step_m / 111_320
    npx = ((maxx - minx) / step) * ((maxy - miny) / step)
    if npx > MAX_GRID_PIXELS:
        step *= float(np.sqrt(npx / MAX_GRID_PIXELS))
    w, h = int((maxx - minx) / step) + 1, int((maxy - miny) / step) + 1
    packed = ee.Image.cat([img.select("ref").multiply(10).subtract(REF_OFFSET_DM).round(), img.select("stable"),
                           img.select("slope").round(), img.select("keep")]).unmask(-32000).toInt16()
    out = {b: np.full((h, w), -32000, np.int16) for b in ("ref", "stable", "slope", "keep")}

    def tile(job):
        r0, c0 = job
        tw, th = min(TILE_PX, w - c0), min(TILE_PX, h - r0)
        arr = gee.call_retry(lambda: ee.data.computePixels({
            "expression": packed, "fileFormat": "NUMPY_NDARRAY",
            "grid": {"dimensions": {"width": tw, "height": th}, "crsCode": "EPSG:4326",
                     "affineTransform": {"scaleX": step, "shearX": 0, "translateX": minx + c0 * step,
                                         "shearY": 0, "scaleY": -step, "translateY": maxy - r0 * step}}}))
        return r0, c0, arr

    jobs = [(r, c) for r in range(0, h, TILE_PX) for c in range(0, w, TILE_PX)]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as ex:
        for r0, c0, arr in ex.map(tile, jobs):
            for b in out:
                a = np.asarray(arr[b])
                out[b][r0:r0 + a.shape[0], c0:c0 + a.shape[1]] = a
    ref = np.where(out["ref"] > -32000, (out["ref"].astype(np.float64) + REF_OFFSET_DM) / 10.0, -9999.0).astype(np.float32)
    clean = lambda a: np.where(a > -32000, a, 0).astype(np.float32)  # noqa: E731
    return {"ref": ref, "stable": clean(out["stable"]), "slope": clean(out["slope"]), "keep": clean(out["keep"]),
            "minx": minx, "maxy": maxy, "step": step}


def stable_points(grid: dict, z_lo: float, z_hi: float, max_points: int = 12000, band_m: float = 1.0,
                  flat_band_share: float = 0.4, seed: int = 0) -> pd.DataFrame:
    """Stable-bank points, chosen per 1 m height band so that every level can be pinned down:
    in each band keep points steeper than MIN_SLOPE_DEG, or - where the whole band is gentle (typical near
    full level) - the steepest `flat_band_share` of the band. Inlets and likely deposition zones are always
    excluded."""
    ref = grid["ref"]
    if "slope" in grid:
        cand = (ref > -9000) & (grid["keep"] > 0) & (ref >= z_lo) & (ref <= z_hi)
        r, c = np.nonzero(cand)
        z, sl = ref[r, c], grid["slope"][r, c]
        sel = np.zeros(len(z), bool)
        for b0 in np.arange(np.floor(z_lo), z_hi, band_m):
            inb = (z >= b0) & (z < b0 + band_m)
            if not inb.any():
                continue
            thr = min(MIN_SLOPE_DEG, float(np.quantile(sl[inb], 1 - flat_band_share)))
            sel |= inb & (sl >= thr)
        r, c = r[sel], c[sel]
    else:                                       # older reference files: binary stable mask only
        ok = (ref > -9000) & (grid["stable"] > 0) & (ref >= z_lo) & (ref <= z_hi)
        r, c = np.nonzero(ok)
    if len(r) > max_points:
        keep = np.random.default_rng(seed).choice(len(r), max_points, replace=False)
        r, c = r[keep], c[keep]
    lon = grid["minx"] + (c + 0.5) * grid["step"]
    lat = grid["maxy"] - (r + 0.5) * grid["step"]
    return pd.DataFrame({"lon": lon, "lat": lat, "z": ref[r, c]})


def split_levels(res: Reservoir, pts: pd.DataFrame, start_year: int = 1985, end_year: int | None = None,
                 sensors: list[str] | None = None) -> pd.DataFrame:
    """Per clear image: histograms of the heights of wet and of dry stable points (Earth Engine), then the
    level that best separates them (here). Returns one row per image date."""
    gee.init()
    geo = geo_for(res)
    lo = float(np.floor(pts.z.min() - 2))
    nb = int(np.ceil((pts.z.max() + 2 - lo) / 0.25))
    hi = lo + nb * 0.25
    fc = ee.FeatureCollection([ee.Feature(ee.Geometry.Point([float(x), float(y)]), {"z": float(z)})
                               for x, y, z in pts[["lon", "lat", "z"]].itertuples(index=False)])
    zimg = ee.Image().float().paint(fc, "z").rename("z")
    end_year = end_year or pd.Timestamp.today().year
    jobs = []
    for s in sensors or list(SENSORS):
        y0, y1 = SENSORS[s][2], SENSORS[s][3]
        jobs += [(s, y) for y in range(max(start_year, y0), min(end_year, y1) + 1)]
    hist = ee.Reducer.fixedHistogram(lo, hi, nb)

    def chunk(job):
        sensor, year = job
        col = daily_mosaics(collection(sensor, geo, f"{year}-01-01", f"{year + 1}-01-01"))

        def per(im):
            wb = water_bands(im, geo)
            water, valid = wb.select("water"), wb.select("valid").eq(1)
            wet = zimg.updateMask(valid.And(water.eq(1))).rename("wet")
            dry = zimg.updateMask(valid.And(water.eq(0))).rename("dry")
            r = wet.addBands(dry).reduceRegion(hist, geo.region, 30, crs="EPSG:4326", maxPixels=1e9)
            return ee.Feature(None, r).set("date", im.get("date"), "sensor", sensor)
        return ee.FeatureCollection(col.map(per))

    rows = []
    for fc_out in gee.getinfo_parallel(chunk, jobs, workers=3):
        for f in fc_out["features"]:
            p = f["properties"]
            rows.append({"date": p["date"], "sensor": p["sensor"], **_best_split(p.get("wet"), p.get("dry"), lo)})
    df = pd.DataFrame(rows).dropna(subset=["level_m"]) if rows else pd.DataFrame()
    if df.empty:
        return pd.DataFrame(columns=["date", "sensor", "level_m", "level_lo_m", "level_hi_m", "error_share", "points"])
    df["date"] = pd.to_datetime(df.date)
    return df.sort_values("date").reset_index(drop=True)


def _counts(h, nb_lo: float) -> np.ndarray | None:
    if not h:
        return None
    return np.array([c for _, c in h], float)


def _best_split(wet_h, dry_h, lo: float) -> dict:
    """Level minimising (wet points above it + dry points below it). Returns the level, the interval of
    equally good levels, and the share of points on the wrong side."""
    w, d = _counts(wet_h, lo), _counts(dry_h, lo)
    if w is None or d is None:
        return {"level_m": np.nan}
    n = w.sum() + d.sum()
    if w.sum() < 30 or d.sum() < 30 or n < 100:
        return {"level_m": np.nan}
    # cost of putting the level at the lower edge of bin k: wet points in bins >= k + dry points in bins < k
    wet_above = np.concatenate([np.cumsum(w[::-1])[::-1], [0]])
    dry_below = np.concatenate([[0], np.cumsum(d)])
    cost = wet_above + dry_below
    best = cost.min()
    ks = np.nonzero(cost <= best + max(2, 0.005 * n))[0]
    edges = lo + 0.25 * np.arange(len(cost))
    return {"level_m": float(np.median(edges[ks])), "level_lo_m": float(edges[ks].min()),
            "level_hi_m": float(edges[ks].max()), "error_share": float(best / n), "points": int(n)}


def calibrate_split(split: pd.DataFrame, official: pd.DataFrame, max_error_share: float = 0.15,
                    max_interval_m: float = 3.0, tolerance_days: int = 1) -> tuple[dict, pd.DataFrame]:
    """Calibrate wet/dry split levels against observed levels (official gauge, SWOT, altimetry) and report
    the accuracy on matched days. `official` needs date and level_m columns."""
    s = split[(split.error_share <= max_error_share) & ((split.level_hi_m - split.level_lo_m) <= max_interval_m)].copy()
    s = s.assign(date=s.date.astype("datetime64[ns]"))
    o = official[["date", "level_m"]].rename(columns={"level_m": "official_m"}).dropna()
    o = o.assign(date=pd.to_datetime(o.date).astype("datetime64[ns]")).sort_values("date")
    o = o.groupby("date", as_index=False).official_m.median()
    # nearest observed level within a day: exact for daily gauges, still usable for sparse altimetry
    m = pd.merge_asof(s.sort_values("date"), o, on="date", direction="nearest",
                      tolerance=pd.Timedelta(days=tolerance_days)).dropna(subset=["official_m"])
    if len(m) < 10:
        return {"matched_days": int(len(m)), "usable": False}, s.assign(level_cal_m=s.level_m)
    bias = float(np.median(m.level_m - m.official_m))
    err = (m.level_m - bias) - m.official_m
    summary = {"matched_days": int(len(m)), "bias_m": round(bias, 2),
               "rmse_m": round(float(np.sqrt((err ** 2).mean())), 2),
               "median_abs_error_m": round(float(err.abs().median()), 2),
               "p90_abs_error_m": round(float(err.abs().quantile(0.9)), 2),
               "share_within_1m": round(float((err.abs() <= 1).mean()), 2),
               "usable": bool(err.abs().median() <= MAX_MEDIAN_ERROR_M and (err.abs() <= 1).mean() >= MIN_SHARE_WITHIN_1M),
               "by_sensor": {k: round(float(g.abs().median()), 2) for k, g in err.groupby(m.sensor)}}
    s["level_cal_m"] = s.level_m - bias
    return summary, s


def reconstruct(res: Reservoir, pairs: pd.DataFrame, inlets: list[dict], truth: pd.DataFrame,
                cache: str | None = None, start_year: int = 1985) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """Full historical-level reconstruction for any reservoir: reference surface from the latest decade,
    stable-bank points, wet/dry split per image, calibration against `truth` (observed levels).
    Returns (check summary, calibrated levels, raw split)."""
    gee.init()
    grid = None
    if cache and os.path.exists(cache):
        g = np.load(cache)
        t = g["transform"]
        grid = {k: g[k] for k in g.files if k != "transform"} | {"minx": t[0], "maxy": t[1], "step": t[2]}
    if grid is None:
        recent = pairs[pairs.date.dt.year >= pairs.date.dt.year.max() - 9]
        grid = reference_grid(res, reference_image(res, recent, inlets, None))
        if cache:
            np.savez_compressed(cache, ref=grid["ref"], stable=grid["stable"], slope=grid["slope"],
                                keep=grid["keep"], transform=np.array([grid["minx"], grid["maxy"], grid["step"]]))
    pts = stable_points(grid, pairs.level_m.min() - 2, pairs.level_m.max() + 4)
    if len(pts) < 200:
        return {"usable": False, "reason": f"only {len(pts)} stable-bank points"}, pd.DataFrame(), pd.DataFrame()
    split = split_levels(res, pts, start_year)
    summary, cal = calibrate_split(split, truth)
    summary["stable_points"] = int(len(pts))
    return summary, cal, split
