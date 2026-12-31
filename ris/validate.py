"""Independent checks that say how far each result can be trusted.

icesat2_bed  - NASA ICESat-2 laser ground heights (ATL08) on the exposed reservoir bed (dry season, water
               below the point) against our depth map. A fully independent instrument: the bed map is
               built from optical images x water levels, ICESat-2 measures height directly (~0.5 m).
model_check  - the modelled sediment pattern against the bed change actually measured from satellite
               images between two eras (drawdown zone only, see ris.bedmap).
trust        - one table per reservoir: each result, its evidence, and a plain grade.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import store

DATA = store.RESULTS_DIR.parent / "icesat2"
MAX_H_UNC = 3.0        # ATL08 terrain height uncertainty (m); worse segments are dropped
DRY_MARGIN = 0.3       # the water level must be this far below a point for it to count as exposed bed
MIN_POINTS = 30


def _sample(g: dict, lon: np.ndarray, lat: np.ndarray, arr: np.ndarray) -> np.ndarray:
    r = ((g["bbox"][3] - lat) / g["step"]).astype(int)
    c = ((lon - g["bbox"][0]) / g["step"]).astype(int)
    ok = (r >= 0) & (r < arr.shape[0]) & (c >= 0) & (c < arr.shape[1])
    out = np.full(len(lon), np.nan)
    out[ok] = arr[r[ok], c[ok]]
    return out


def laser_built(rid: str) -> bool:
    """True when this reservoir's levels came from the ICESat-2 heights themselves (ris/laserlevels.py):
    then comparing the laser with the curve or depth map is not an independent check."""
    from . import laserlevels
    src = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get(laserlevels.SOURCE) or {}
    return src.get("status") == "ok" and (src.get("points") or 0) > 0


NOT_INDEPENDENT = {"usable": False, "reason": "levels were built from these laser heights, so this is not an independent check"}


def icesat2_bed(res) -> dict | None:
    """Bed heights from ICESat-2 vs the depth map; saved as validation_icesat2.json."""
    from . import bathy3d, depthmap
    rid = res.id
    if laser_built(rid):
        store.write_json(rid, "validation_icesat2", NOT_INDEPENDENT)
        return NOT_INDEPENDENT
    p = DATA / f"{rid}.parquet"
    g = depthmap.load(rid)
    if g is None or not p.exists():
        return None
    pts = pd.read_parquet(p)
    pts = pts[(pts.h_te_uncertainty < MAX_H_UNC) & (pts.segment_watermask == 0)]
    if not len(pts):
        return None
    lon, lat = pts.lon.to_numpy(), pts.lat.to_numpy()
    depth = _sample(g, lon, lat, g["depth_base"])            # the map before laser fixes: an independent check
    meas = _sample(g, lon, lat, g["measured"].astype(float))
    inside = ~np.isnan(depth)
    pts, depth, meas = pts[inside], depth[inside], meas[inside]
    if len(pts) < MIN_POINTS:
        return {"points": int(len(pts)), "usable": False, "reason": "too few ICESat-2 points on the bed"}
    n = bathy3d.geoid_height(round(res.lon, 3), round(res.lat, 3))
    laser = (store.read_json(rid, "validation_icesat2_curve") or {}).get("datum") or {}
    dz = laser.get("offset_m", (store.read_json(rid, "datum") or {}).get("offset_m", 0.0))
    h = pts.h_te_m.to_numpy() - n - dz                     # gauge datum, like the depth map
    frl = float(g["full_level_m"])
    bed_map = frl - depth
    # keep points that were dry: the water level that day was below them
    lv = store.read_df(rid, "levels", ["date"])
    dry = np.ones(len(pts), bool)
    if lv is not None and len(lv):
        day = pd.to_datetime(pts.time).dt.tz_localize(None).dt.normalize()
        lvd = lv.assign(date=lv.date.dt.normalize()).groupby("date").level_m.mean()
        wl = lvd.reindex(day.to_numpy(), method="nearest", tolerance=pd.Timedelta(days=3)).to_numpy()
        dry = ~(np.isfinite(wl) & (wl > h - DRY_MARGIN))
    d = (h - bed_map)[dry]
    m = meas[dry] > 0.5
    if len(d) < MIN_POINTS:
        return {"points": int(len(d)), "usable": False, "reason": "too few dry-bed points"}

    def stats(x: np.ndarray) -> dict | None:
        x = x[np.isfinite(x)]
        if len(x) < 10:
            return None
        return {"points": int(len(x)), "bias_m": round(float(np.median(x)), 2),
                "median_abs_error_m": round(float(np.median(np.abs(x - np.median(x)))), 2),
                "rmse_m": round(float(np.sqrt(np.mean(x ** 2))), 2),
                "share_within_1m": round(float(np.mean(np.abs(x) <= 1.0)), 3),
                "share_within_2m": round(float(np.mean(np.abs(x) <= 2.0)), 3)}
    out = {"usable": True, "passes": int(pts.granule[dry].nunique()), "geoid_m": round(n, 2),
           "all": stats(d), "measured_part": stats(d[m]), "modelled_part": stats(d[~m]),
           "note": "ICESat-2 minus depth-map bed height on dry exposed bed (positive = map too low)"}
    store.write_json(rid, "validation_icesat2", out)
    return out


def _gauge_heights(res, pts: pd.DataFrame) -> np.ndarray:
    """ICESat-2 ellipsoid heights -> heights above the EGM2008 geoid (mean sea level)."""
    from . import bathy3d
    n = bathy3d.geoid_height(round(res.lon, 3), round(res.lat, 3))
    return pts.h_te_m.to_numpy() - n


def _daily_levels(lv: pd.DataFrame) -> pd.Series:
    return lv.assign(date=lv.date.dt.normalize()).groupby("date").level_m.mean().sort_index()


def _level_on(lvd: pd.Series, days) -> np.ndarray:
    return lvd.reindex(pd.DatetimeIndex(days), method="nearest", tolerance=pd.Timedelta(days=3)).to_numpy()


def laser_datum(res, pts: pd.DataFrame, lvd: pd.Series) -> dict | None:
    """Gap between the gauge's height reference and mean sea level, from laser returns on the water itself.

    On the day of a pass the open water stands at the gauge reading; ICESat-2 measures that same surface
    against the EGM2008 geoid. The robust centre of (laser - gauge) over water is the datum offset. Gauges in
    India use local or older survey references, so offsets of a few metres are normal.
    """
    offs, n_pts = [], 0
    for _, d in pts.groupby("granule"):
        wl = _level_on(lvd, [d.day.iloc[0]])[0]
        if not np.isfinite(wl):
            continue
        flat = d[(d.segment_watermask == 1) & (d.terrain_slope.abs() < 0.005)]
        x = flat.h.to_numpy() - wl
        x = x[np.abs(x) < 8]
        if len(x) < 15:
            continue
        hist, edges = np.histogram(x, bins=np.arange(-8, 8.01, 0.25))
        if hist.max() < 10 or hist.max() < 0.25 * len(x):          # no clear flat surface on this pass
            continue
        peak = edges[hist.argmax()] + 0.125
        near = x[np.abs(x - peak) < 0.5]
        offs.append(float(np.median(near)))
        n_pts += len(near)
    if len(offs) < 3:
        return None
    o = np.array(offs)
    return {"offset_m": round(float(np.median(o)), 2), "passes": len(o), "points": n_pts,
            "spread_m": round(float(np.median(np.abs(o - np.median(o)))), 2),
            "note": "ICESat-2 water surface (EGM2008) minus the gauge reading the same day, median over passes"}


def _outline(res, zone: dict):
    """Full-level outline: the catalogue polygon joined with the measured drawdown zone."""
    from shapely.geometry import shape
    geoms = [g for g in (res.polygon, shape(zone["geojson"]) if zone.get("geojson") else None) if g is not None]
    if not geoms:
        return None
    from shapely.ops import unary_union
    return unary_union([g.buffer(0) for g in geoms]).buffer(0.001)


def icesat2_curve(res) -> dict | None:
    """Check the area-level curve with ICESat-2 laser heights on the exposed bed; no depth map needed.

    On a pass where the water stands at L, the dry bed inside the full-level outline spans L..FRL.
    Taking the track as a sample of that ring, a point whose height is exceeded by a share q of the
    dry points should sit where the curve puts q: (A(FRL) - A(z)) / (A(FRL) - A(L)) = q. The gap between
    the laser height and that z, pooled over every pass, is the curve's height error in metres.
    Laser heights are first moved onto the gauge datum with the offset measured on the water (laser_datum).
    """
    import shapely
    rid = res.id
    if laser_built(rid):
        store.write_json(rid, "validation_icesat2_curve", NOT_INDEPENDENT)
        return NOT_INDEPENDENT
    p = DATA / f"{rid}.parquet"
    curves = store.read_json(rid, "curves")
    zone = store.read_json(rid, "zone") or {}
    lv = store.read_df(rid, "levels", ["date"])
    poly = _outline(res, zone)
    if not p.exists() or not curves or lv is None or not len(lv) or poly is None:
        return None
    # zone.top_m is on the DEM's sea-level reference; the curve and levels are on the gauge's
    frl = float(zone["top_m"] - zone.get("datum_offset_m", 0.0)) if zone.get("top_m") else max(c["zmax"] for c in curves)
    # No height-uncertainty filter here: it drops mostly steep, wooded upper shore, which would under-sample
    # the top of the ring and bias the check low. Per-point noise averages out over thousands of points.
    pts = pd.read_parquet(p)
    pts = pts[shapely.contains_xy(poly, pts.lon.to_numpy(), pts.lat.to_numpy())]
    if len(pts) < MIN_POINTS:
        return {"usable": False, "points": int(len(pts)), "reason": "too few ICESat-2 points over the reservoir"}
    pts = pts.assign(h=_gauge_heights(res, pts), day=pd.to_datetime(pts.time).dt.tz_localize(None).dt.normalize())
    lvd = _daily_levels(lv)
    lake = shapely.contains_xy(res.polygon, pts.lon.to_numpy(), pts.lat.to_numpy()) if res.polygon is not None else True
    datum = laser_datum(res, pts[lake], lvd)
    if datum:
        pts = pts.assign(h=pts.h - datum["offset_m"])
    gaps, levels, n_pass = [], [], 0
    for g, d in pts.groupby("granule"):
        day = d.day.iloc[0]
        wl = _level_on(lvd, [day])[0]
        if not np.isfinite(wl):
            continue
        year = day.year
        c = min(curves, key=lambda c: 0 if c["start"] <= year <= c["end"] else min(abs(year - c["start"]), abs(year - c["end"])))
        lo, top = max(wl, c["zmin"]), min(frl, c["zmax"])          # test only where the curve was fitted
        if top - lo < 1.5:                                          # nearly full: hardly any bed exposed
            continue
        dry = d[(d.h > lo + DRY_MARGIN) & (d.h < top)]
        if len(dry) < 8:
            continue
        zz = np.linspace(lo, top, 300)
        a = np.polyval(c["coef"], zz)
        q_curve = (a[-1] - a) / max(a[-1] - a[0], 1e-6)            # share of the dry ring above zz
        h = np.sort(dry.h.to_numpy())[::-1]
        q = (np.arange(len(h)) + 0.5) / len(h)
        z_pred = np.interp(q, q_curve[::-1], zz[::-1])
        gaps.append(h - z_pred)
        levels.append(wl)
        n_pass += 1
    if n_pass < 3:
        return {"usable": False, "passes": n_pass, "reason": "too few laser passes over dry bed"}
    x = np.concatenate(gaps)
    out = {"usable": True, "passes": n_pass, "points": int(len(x)), "datum": datum,
           "bias_m": round(float(np.median(x)), 2),
           "median_abs_error_m": round(float(np.median(np.abs(x))), 2),
           "share_within_1m": round(float(np.mean(np.abs(x) <= 1.0)), 3),
           "levels_m": [round(float(min(levels)), 2), round(float(max(levels)), 2)],
           "range_m": round(float(frl - np.median(levels)), 2),          # height of the exposed ring tested
           "note": "laser bed height minus the height the area-level curve predicts, exposed bed only "
                   "(positive = curve puts the bed too low)"}
    store.write_json(rid, "validation_icesat2_curve", out)
    return out


def laser_points(res, max_points: int = 4000) -> pd.DataFrame | None:
    """ICESat-2 points on dry reservoir bed (lon, lat, height on the gauge datum, date), for maps."""
    import shapely
    rid = res.id
    p = DATA / f"{rid}.parquet"
    zone = store.read_json(rid, "zone") or {}
    lv = store.read_df(rid, "levels", ["date"])
    poly = _outline(res, zone)
    if not p.exists() or lv is None or not len(lv) or poly is None:
        return None
    pts = pd.read_parquet(p, columns=["lon", "lat", "h_te_m", "time"])
    pts = pts[shapely.contains_xy(poly, pts.lon.to_numpy(), pts.lat.to_numpy())]
    if not len(pts):
        return None
    dz = ((store.read_json(rid, "validation_icesat2_curve") or {}).get("datum") or {}).get("offset_m", 0.0)
    pts = pts.assign(h=_gauge_heights(res, pts) - dz, date=pd.to_datetime(pts.time).dt.tz_localize(None).dt.normalize())
    wl = _level_on(_daily_levels(lv), pts.date)
    top = float(zone["top_m"] - zone.get("datum_offset_m", 0.0)) if zone.get("top_m") else np.inf
    pts = pts[np.isfinite(wl) & (pts.h.to_numpy() > wl + DRY_MARGIN) & (pts.h.to_numpy() < top + 0.5)]
    out = pts[["lon", "lat", "h", "date"]].reset_index(drop=True)
    out.attrs["total"] = len(out)
    if len(out) > max_points:                                  # thinned for the map; attrs keeps the true count
        out = out.sample(max_points, random_state=0).reset_index(drop=True)
        out.attrs["total"] = len(pts)
    return out


FIX_SIGMA_M = 500.0    # reach of one laser point into the modelled bed (gaussian sigma)
FIX_MIN_POINTS = 10
FIX_MAX_SCALE = 1.5    # deep part would need more than this to keep its volume: laser and curve disagree


def laser_fix(res) -> dict | None:
    """Correct the modelled (always-wet, unseen) part of the depth map where ICESat-2 saw dry ground.

    A laser point on dry ground inside the reservoir is the bed height there, measured. Where such points fall
    in the modelled part (typically a silted delta at the head of the lake, which the shape model cannot know
    about), the gap to the map is spread smoothly over nearby modelled cells (gaussian, FIX_SIGMA_M) and fades
    to nothing away from the tracks. The measured drawdown zone is left alone. The uncorrected map is kept as
    depth_base, and icesat2_bed keeps checking that, so the published check stays independent of the fix.
    """
    from scipy import ndimage

    from . import depthmap
    rid = res.id
    p = DATA / f"{rid}.parquet"
    g = depthmap.load(rid)
    lv = store.read_df(rid, "levels", ["date"])
    if g is None or not p.exists() or lv is None or not len(lv):
        return None
    base = g["depth_base"].astype(float)
    modelled = np.isfinite(base) & (g["measured"] == 0)
    pts = pd.read_parquet(p)
    pts = pts[pts.h_te_uncertainty < MAX_H_UNC]
    if not len(pts):
        return None
    laser = (store.read_json(rid, "validation_icesat2_curve") or {}).get("datum") or {}
    dz = laser.get("offset_m", (store.read_json(rid, "datum") or {}).get("offset_m", 0.0))
    pts = pts.assign(h=_gauge_heights(res, pts) - dz, day=pd.to_datetime(pts.time).dt.tz_localize(None).dt.normalize())
    wl = _level_on(_daily_levels(lv), pts.day)
    pts = pts[np.isfinite(wl) & (pts.h.to_numpy() > wl + DRY_MARGIN)]       # dry that day: ground, not water
    s, bx = g["step"], g["bbox"]
    r = ((bx[3] - pts.lat.to_numpy()) / s).astype(int)
    c = ((pts.lon.to_numpy() - bx[0]) / s).astype(int)
    inside = (r >= 0) & (r < base.shape[0]) & (c >= 0) & (c < base.shape[1])
    r, c, h = r[inside], c[inside], pts.h.to_numpy()[inside]
    on = modelled[r, c]
    r, c, h, passes = r[on], c[on], h[on], pts.granule.to_numpy()[inside][on]
    frl = float(g["full_level_m"])
    if len(h) < FIX_MIN_POINTS:
        info = {"applied": False, "points": int(len(h)), "reason": "too few dry laser points on the modelled bed"}
        store.write_json(rid, "depth_info", {**{k: v for k, v in g.items() if k not in
                                                ("depth", "measured", "bbox", "step", "depth_base")}, "laser_fix": info})
        return info
    gap = h - (frl - base[r, c])                                         # + : real bed higher than the map
    S = np.zeros(base.shape); W = np.zeros(base.shape)
    np.add.at(S, (r, c), gap); np.add.at(W, (r, c), 1.0)
    lat = (bx[1] + bx[3]) / 2
    px_m = s * 111_320 * np.sqrt(np.cos(np.radians(lat)))
    sig = FIX_SIGMA_M / px_m
    Sg, Wg = ndimage.gaussian_filter(S, sig), ndimage.gaussian_filter(W, sig)
    one = 1.0 / (2 * np.pi * sig ** 2)                                   # peak weight of a single point
    corr = np.where(modelled, Sg / (Wg + 0.5 * one), 0.0)               # shrinks to 0 away from points
    depth = np.where(modelled, np.clip(base - corr, 0, None), base)
    # The deep part's total comes from the lake's measured area-level shape and checks out against CWC
    # resurveys (median 11% off; dropping what the laser "moves" made it 17% off and biased low). So the laser
    # says *where* the bed is shallower or deeper, not that the lake holds less: the whole modelled bed is
    # scaled by one factor until it holds its old total again, with no cell deeper than the model's own
    # deepest cell (the old rule put it all into the few untouched cells: +10,000% at Rihand).
    px_km2 = (s * 111.32) ** 2 * np.cos(np.radians(lat))
    moved = float(np.nansum(base) - np.nansum(depth))
    cap = float(np.nanmax(base))
    target = float(np.nansum(base[modelled]))
    dm = depth[modelled]
    fill = lambda k: float(np.nansum(np.minimum(dm * k, cap)))  # noqa: E731
    lo, hi = 0.0, 1.0
    while fill(hi) < target and hi < 1e3 and fill(hi * 2) > fill(hi) + 1e-6:
        hi *= 2
    if fill(hi) >= target:
        for _ in range(60):                                       # the factor that restores the total
            k = (lo + hi) / 2
            lo, hi = (k, hi) if fill(k) < target else (lo, k)
    factor = hi
    if factor > FIX_MAX_SCALE or fill(hi) < target - 1e-6:
        # the laser's dry ground and the curve's volume cannot both hold: keep the uncorrected map (the curve's
        # volume is the one CWC resurveys confirm) and say so on the trust card
        info = {"applied": False, "points": int(len(h)), "passes": int(len(set(passes))),
                "median_gap_m": round(float(np.median(gap)), 2), "needed_scale": round(float(factor), 2),
                "reason": "ICESat-2 dry-ground heights and the area-level curve disagree about the deep part "
                          f"(keeping the volume would deepen it {factor:.1f}x); the uncorrected map is kept"}
        np.savez_compressed(store.folder(rid) / "depth.npz", depth=base.astype(np.float32), measured=g["measured"],
                            bbox=np.array(bx), step=s, depth_base=g["depth_base"])
        di = store.read_json(rid, "depth_info") or {}
        ok = np.isfinite(base)
        di |= {"laser_fix": info, "max_depth_m": round(float(np.nanmax(base)), 1),
               "mean_depth_m": round(float(np.nanmean(base)), 1),
               "volume_mcm": round(float(np.nansum(base[ok]) * px_km2), 1)}
        store.write_json(rid, "depth_info", di)
        return info
    depth[modelled] = np.minimum(dm * hi, cap)
    kept = float(np.nansum(depth[modelled]) - np.nansum(dm))
    depth = depth.astype(np.float32)
    info = {"applied": True, "points": int(len(h)), "passes": int(len(set(passes))),
            "median_gap_m": round(float(np.median(gap)), 2),
            "cells_changed_share": round(float((np.abs(corr) > 0.5)[modelled].mean()), 4),
            "volume_moved_mcm": round(float(moved * px_km2), 1),
            "volume_put_back_mcm": round(float(kept * px_km2), 1),
            "volume_dropped_mcm": round(float((moved - kept) * px_km2), 1),
            "deep_scaled_by": round(float(factor), 3),
            "note": "modelled deep bed shaped by the dry-ground heights ICESat-2 measured near its tracks, then "
                    "scaled to keep the volume the area-level curve gives (no cell deeper than the model's deepest)"}
    np.savez_compressed(store.folder(rid) / "depth.npz", depth=depth, measured=g["measured"], bbox=np.array(bx),
                        step=s, depth_base=g["depth_base"])
    di = store.read_json(rid, "depth_info") or {}
    di["laser_fix"] = info
    ok = np.isfinite(depth)
    di |= {"max_depth_m": round(float(np.nanmax(depth)), 1), "mean_depth_m": round(float(np.nanmean(depth)), 1),
           "volume_mcm": round(float(np.nansum(depth[ok]) * px_km2), 1),
           "max_depth_before_laser_m": round(float(np.nanmax(base)), 1)}
    store.write_json(rid, "depth_info", di)
    return info


def model_check(res, sed: dict) -> dict | None:
    """Modelled sediment change vs measured bed change in the drawdown zone, between the same eras."""
    from . import depthmap, scene
    rid = res.id
    bc, cells = store.read_json(rid, "bed_change"), store.read_df(rid, "bed_cells")
    g = depthmap.load(rid)
    if not bc or cells is None or not len(cells) or g is None:
        return None
    cells = cells.dropna(subset=["dz_m"])
    if len(cells) < 20:
        return None

    def mid(era: str) -> float:
        a, b = (int(x) for x in str(era).split("-")[:2])
        return (a + b) / 2
    y0, y1 = mid(bc["old_era"]), mid(bc["new_era"])
    change = scene.thickness(rid, sed, y1) - scene.thickness(rid, sed, y0)
    model = _sample(g, cells.lon.to_numpy(), cells.lat.to_numpy(), change)
    ok = np.isfinite(model)
    meas, model = cells.dz_m.to_numpy()[ok], model[ok]
    if len(meas) < 20:
        return None
    rho = float(pd.Series(meas).corr(pd.Series(model), method="spearman"))
    out = {"eras": [bc["old_era"], bc["new_era"]], "cells": int(len(meas)),
           "measured_mean_dz_m": round(float(np.mean(meas)), 2), "modelled_mean_dz_m": round(float(np.mean(model)), 2),
           "rank_correlation": round(rho, 2),
           "verdict": ("pattern agrees" if rho >= 0.4 else "pattern partly agrees" if rho >= 0.15
                       else "pattern does not match the measurement")}
    sed = dict(sed, check=out)
    store.write_json(rid, "sediment", sed)
    return out


# ------------------------------------------------------------------------------------------ trust table
def _grade(ok: bool | None, fair: bool | None = None) -> str:
    return "Good" if ok else ("Fair" if fair else "Weak")


def trust(rid: str) -> list[dict]:
    """Rows: {"result", "evidence", "grade" (Good / Fair / Weak / Not checked)}."""
    rows = []
    vs = store.read_json(rid, "validation_survey") or {}
    cmp_ = vs.get("comparison") or {}
    sat = vs.get("satellite") or {}
    if cmp_.get("difference_pct") is not None:
        e = abs(cmp_["difference_pct"])
        ev = (f"{cmp_['difference_pct']:+.1f}% vs CWC survey {cmp_.get('survey_year')}; "
              f"{100 * (sat.get('measured_share') or 0):.0f}% of the range seen by satellite")
        off = store.read_df(rid, "official_daily")
        cea = float(off.live_cap_frl_mcm.dropna().iloc[-1]) if off is not None and "live_cap_frl_mcm" in off \
            and off.live_cap_frl_mcm.notna().any() else None
        sv = cmp_.get("survey_live_now_mcm")
        if cea and sv and abs(sv / cea - 1) > 0.15:
            # the references disagree: say so, and grade against the nearer one
            e = min(e, abs(100 * (sat.get("live_mcm", sv) / cea - 1)))
            ev += (f". Official figures disagree: the survey gives {sv:,.0f} MCM, the CEA's current table "
                   f"{cea:,.0f} MCM ({100 * (sat.get('live_mcm', sv) / cea - 1):+.0f}% from ours)")
        rows.append({"result": "Live storage today", "evidence": ev, "grade": _grade(e <= 5, e <= 10)})
    elif ((vs.get("deep") or {}).get("gross_comparison") or {}).get("difference_pct") is not None:
        gc = vs["deep"]["gross_comparison"]
        e = abs(gc["difference_pct"])
        rows.append({"result": "Total storage today",
                     "evidence": f"{gc['difference_pct']:+.1f}% vs CWC survey {gc.get('survey_year')} (gross storage; "
                                 f"the survey gives no live figure); {100 * (sat.get('measured_share') or 0):.0f}% of the "
                                 f"live range seen by satellite",
                     "grade": _grade(e <= 5, e <= 10)})
    else:
        rows.append({"result": "Live storage today", "evidence": "no official survey to compare with",
                     "grade": "Not checked"})
    vo = store.read_json(rid, "validation_official") or {}
    if vo.get("difference_pct") is not None:
        d = abs(vo["difference_pct"])
        lo, hi = vo.get("level_range_m") or [None, None]
        rows.append({"result": "Storage at each day's level",
                     "evidence": f"{vo['difference_pct']:+.1f}% vs the official daily live storage (CEA bulletin) over "
                                 f"{vo['days']:,} days, levels {lo:.1f}-{hi:.1f} m; a second, independent reference",
                     "grade": _grade(d <= 5, d <= 12)})
    sl = store.read_json(rid, "shore_levels_check") or {}
    if sl.get("median_abs_error_m") is not None:
        e = sl["median_abs_error_m"]
        rows.append({"result": "Water levels before gauges (1988 on)",
                     "evidence": f"typical error {e:.2f} m over {sl.get('matched_days')} days with gauge readings",
                     "grade": _grade(e <= 0.6, e <= 1.0)})
    lc = store.read_json(rid, "validation_icesat2_curve") or {}
    if lc.get("usable"):
        b, e = lc["bias_m"], lc["median_abs_error_m"]
        rng = lc.get("range_m")
        rel = e / rng if rng and rng > 0 else None          # a 3 m gap means little on a 50 m drawdown, a lot on 8 m
        ev = (f"NASA ICESat-2 laser on the exposed bed, {lc['passes']} passes: typical gap {e:.1f} m"
              + (f" over a {rng:.0f} m drop ({100 * rel:.0f}%)" if rel is not None else "")
              + f", bias {b:+.1f} m. Steep wooded shore is thinly sampled, so a small negative bias is expected")
        rel_ = rel if rel is not None else 1.0
        grade = _grade(e <= 1.0 or rel_ <= 0.08, e <= 2.5 or rel_ <= 0.15)   # close in metres or in proportion
        rows.append({"result": "Area at each level (storage curve)", "evidence": ev, "grade": grade})
        dat = lc.get("datum")
        if dat:
            rows.append({"result": "Gauge height reference",
                         "evidence": f"gauge readings sit {abs(dat['offset_m']):.2f} m {'below' if dat['offset_m'] > 0 else 'above'} "
                                     f"true sea-level height (laser on the open water, {dat['passes']} passes, "
                                     f"spread {dat['spread_m']:.2f} m). Heights here use the gauge's reference",
                         "grade": "Good" if dat["spread_m"] <= 0.3 else "Fair"})
    elif lc:
        rows.append({"result": "Area at each level (storage curve)",
                     "evidence": f"ICESat-2 laser check not possible: {lc.get('reason', 'no data')}", "grade": "Not checked"})
    if laser_built(rid):
        from . import laserlevels
        src = (store.read_json(rid, "levels_info") or {}).get("sources", {}).get(laserlevels.SOURCE, {})
        rows.append({"result": "Water levels (no gauge or altimeter here)",
                     "evidence": f"from NASA ICESat-2 laser ground heights ({src.get('passes')} passes over open water, "
                                 f"{src.get('laser_points', 0):,} points on the exposed bed) matched to how often each spot "
                                 "is under water. On 20 gauged reservoirs this method gave volumes within a median 5% "
                                 "of the gauge-based curves (slightly low)",
                     "grade": "Fair" if (src.get("passes") or 0) >= 8 else "Weak"})
    di = store.read_json(rid, "depth_info") or {}
    ic = store.read_json(rid, "validation_icesat2") or {}
    if di:
        share = di.get("measured_share") or 0
        ev = f"{100 * share:.0f}% of the area measured (drawdown zone), rest modelled"
        part = (ic.get("measured_part") or ic.get("all")) if ic.get("usable") else None
        if part:
            ev += f"; ICESat-2 laser: {part['median_abs_error_m']:.1f} m typical error, bias {part['bias_m']:+.1f} m " \
                  f"({part['points']} points)"
            ok = part["median_abs_error_m"] <= 1.0 and abs(part["bias_m"]) <= 1.0
            fair = part["median_abs_error_m"] <= 2.0 and abs(part["bias_m"]) <= 2.0
        else:
            ev += "; no independent check yet"
            ok, fair = False, share >= 0.5
        fx = di.get("laser_fix") or {}
        if fx.get("applied"):
            ev += (f". Deep part corrected where the laser saw dry ground ({fx['points']} points, {fx['passes']} passes,"
                   f" bed {fx['median_gap_m']:+.0f} m there; volume kept); the check above is on the map before that fix")
        elif fx.get("needed_scale"):
            ev += (f". ICESat-2 saw dry ground {fx['median_gap_m']:+.0f} m off the modelled deep bed ({fx['points']} "
                   "points), which the lake's measured volume does not allow; the deep part is left as modelled")
            ok = False
        rows.append({"result": "Bed shape (depth map)", "evidence": ev, "grade": _grade(ok, fair)})
        gross = ((vs.get("deep") or {}).get("gross_comparison") or {}).get("survey_gross_now_mcm")
        if gross and di.get("volume_mcm"):
            diff = 100 * (di["volume_mcm"] / gross - 1)
            rows.append({"result": "Deep part (always under water)",
                         "evidence": f"depth-map volume {diff:+.0f}% vs CWC gross storage"
                                     + ("; its total is set by our own capacity answer, not measured there" if di.get("capacity_goal_mcm") else ""),
                         "grade": _grade(abs(diff) <= 10, abs(diff) <= 25)})
        else:
            rows.append({"result": "Deep part (always under water)",
                         "evidence": "modelled; satellites cannot see it and there is no survey to check",
                         "grade": "Weak"})
    sed = store.read_json(rid, "sediment") or {}
    if sed:
        if sed.get("kind") == "observed":
            rows.append({"result": "Sediment amount", "evidence": sed["source"], "grade": "Good"})
        else:
            lo, hi = sed.get("loss_now_lo_mcm"), sed.get("loss_now_hi_mcm")
            rng = f" (likely {lo:,.0f}-{hi:,.0f} MCM)" if lo is not None and hi is not None else ""
            rows.append({"result": "Sediment amount", "evidence": "typical Indian rate, no survey" + rng,
                         "grade": "Weak"})
        chk = sed.get("check")
        if chk:
            rows.append({"result": "Where sediment settles",
                         "evidence": f"model vs measured bed change {chk['eras'][0]} → {chk['eras'][1]}: "
                                     f"{chk['verdict']} (rank correlation {chk['rank_correlation']:+.2f}, "
                                     f"{chk['cells']} cells)",
                         "grade": _grade(chk["rank_correlation"] >= 0.4, chk["rank_correlation"] >= 0.15)})
        else:
            rows.append({"result": "Where sediment settles",
                         "evidence": "modelled pattern (USBR reservoir-type curves); not yet checked against a "
                                     "measurement", "grade": "Weak"})
    return rows


def grade_colour(g: str) -> str:
    return {"Good": "#53c556", "Fair": "#f0b44b", "Weak": "#eb6263"}.get(g, "#9aa4ad")

