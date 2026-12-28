"""Survey-free silt from ICESat-2 laser ground points on the exposed lake bed vs SRTM (Feb 2000). Any reservoir.

For every ATL08 ground point (2018-2026) inside the lake's high-water outline (JRC GSW occurrence >= 1 %):
  - drop points on water that day: below that pass's water level + 1 m (water level = median laser height over
    the always-wet core, GSW > 90 %, on the same pass);
  - keep points on bed that SRTM saw dry in Feb 2000 (laser height > SRTM flat lake surface + 4 m);
  - deposit = laser height - SRTM height - land offset, where the land offset (geoid/ellipsoid, radar bias)
    is the median of the same difference on never-flooded land nearby, by slope bin.
Mean deposit x zone area = volume since 2000; / years = rate. Block bootstrap by 1 km cells for the CI.

usage: python laser_silt.py <rid> [...]
"""
import sys
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
ROOT = Path(r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence")
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
from ris import depthmap  # noqa: E402
from dem_diff import srtm_grid, onto, mode  # noqa: E402
from rasterio.warp import Resampling  # noqa: E402


def sample(grid, tr, lon, lat):
    c = np.floor((lon - tr.c) / tr.a).astype(int); r = np.floor((lat - tr.f) / tr.e).astype(int)
    ok = (r >= 0) & (r < grid.shape[0]) & (c >= 0) & (c < grid.shape[1])
    out = np.full(lon.shape, np.nan); out[ok] = grid[r[ok], c[ok]]
    return out


def run(rid, boot=500, seed=0):
    # the "before" map is SRTM, February 2000: a lake built after 1999 may not have filled yet, so the map shows
    # pre-lake land (Almatti, built 2001, read a 0.9 m FALL). No silt estimate for those; they need a later map.
    sed = ROOT / "data" / "results" / rid / "sediment.json"
    yb = json.loads(sed.read_text()).get("year_built") if sed.exists() else None
    if yb and yb > 1999:
        return {"rid": rid, "skipped": f"built {int(yb)}: after the Feb-2000 map"}
    p = ROOT / "data" / "icesat2" / f"{rid}.parquet"
    if not p.exists():
        print(rid, "no ICESat-2 file"); return None
    pts = pd.read_parquet(p)
    pts = pts[(pts.cloud_flag_atm <= 1) & (pts.h_te_uncertainty < 5) & (pts.n_te_photons >= 5)].copy()
    gm = depthmap.load(rid); b = gm["bbox"]; pad = 0.03
    bbox = (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)
    srtm, tr, shape, lat = srtm_grid(bbox)
    import os as _os
    if _os.environ.get("LASER_DEM", "srtm") == "nasadem":   # NASA's 2020 reprocessing of the same Feb-2000 radar
        nd = onto("nasadem", "elevation", bbox, tr, shape, Resampling.nearest)
        nd[nd < -1000] = np.nan
        srtm = np.where(np.isfinite(nd), nd, srtm)
    occ = onto("jrc-gsw", "occurrence", bbox, tr, shape, Resampling.nearest); occ[occ > 100] = np.nan
    fs = mode(srtm[occ > 50])
    lo, la = pts.lon.values.astype(float), pts.lat.values.astype(float)
    from scipy import ndimage as _nd
    _z = np.nan_to_num(srtm)
    flat = (_nd.maximum_filter(_z, 3) - _nd.minimum_filter(_z, 3)) == 0   # SRTM's flattened water: not ground
    pts["srtm"] = sample(srtm, tr, lo, la); pts["occ"] = sample(occ, tr, lo, la)
    pts["flat"] = sample(flat.astype(float), tr, lo, la)
    # land cover (ESA WorldCover 2021): SRTM reads treetops but the laser reads the ground under trees, so the
    # land offset must come from open land like the bare/grassy lake bed (grass 30, crop 40, bare 60)
    import os
    if os.environ.get("LASER_LC", "0") == "1":
        lc = onto("esa-worldcover", "map", bbox, tr, shape, Resampling.nearest)
        pts["lc"] = sample(lc, tr, lo, la)
    else:
        pts["lc"] = 30.0
    pts = pts.dropna(subset=["srtm", "occ"])
    pts["pass"] = pts.granule + pts.beam
    pts["d"] = pts.h_te_m - pts.srtm
    # water level of each pass from the always-wet core, in the laser's own height system
    core = pts[pts.occ > 90]
    wl = core.groupby("pass").h_te_m.median()
    top_h = None
    lake = pts[pts.occ >= 1].copy()
    # a second water test per pass: water is flat, so the most common 0.5 m height bin among the pass's lake
    # points (>= 8 points) is that day's water surface
    def flat_level(h):
        v, c = np.unique(np.round(h * 2) / 2, return_counts=True)
        return float(v[np.argmax(c)]) if c.max() >= 8 else np.nan
    wl2 = lake.groupby("pass").h_te_m.apply(flat_level)
    lake["wl"] = pd.concat([lake["pass"].map(wl), lake["pass"].map(wl2)], axis=1).max(axis=1)
    # land offset from never-flooded points nearby; the laser height system differs from SRTM's by the geoid
    land = pts[(pts.occ == 0) & (pts.terrain_slope.abs() < 0.3) & pts.lc.isin([30, 40, 60])]
    if len(land) < 200:                              # little open land nearby: fall back to all land
        land = pts[(pts.occ == 0) & (pts.terrain_slope.abs() < 0.3)]
    off = land.d.median()
    # SRTM's flat 2000 lake, expressed in laser heights
    fs_l = fs + off
    # rim: highest water mark from GSW 1-10 % points
    rim_px = (occ >= 1) & (occ <= 10) & (srtm > fs + 1)
    top_l = float(np.nanmedian(srtm[rim_px])) + 2 + off
    # bed that is dry at least half the time (GSW <= 50 %), never SRTM-flattened water
    keep = lake[(lake.occ <= 50) & (lake.flat == 0) & (lake.lc != 10) &
                (lake.h_te_m > fs_l + 4) & (lake.h_te_m <= top_l) & (lake.terrain_slope.abs() < 0.3)
                & ((lake.wl.isna()) | (lake.h_te_m > lake.wl + 1))]
    print(f"  {rid}: pts {len(pts)}, lake {len(lake)}, core passes {len(wl)}, land {len(land)}, offset {off:.2f}, "
          f"flat {fs} -> {fs_l:.1f}, top {top_l:.1f}; occ hist {np.histogram(pts.occ, [0, 1, 10, 50, 90, 101])[0].tolist()}", flush=True)
    land_band = land[(land.h_te_m > fs_l + 4) & (land.h_te_m <= top_l + 30)]
    if len(keep) < 50 or len(land_band) < 200:
        print(f"{rid}: too few bed points ({len(keep)}) or land points ({len(land_band)})"); return None
    # land offset by slope bin, using the band's own land
    bins = np.quantile(keep.terrain_slope.abs(), [0, .25, .5, .75, 1.0]); bins[0], bins[-1] = 0, 1
    def offset(s):
        m = land_band[(land_band.terrain_slope.abs() >= s[0]) & (land_band.terrain_slope.abs() < s[1])]
        return (m if len(m) >= 100 else land_band).d.median()
    keep = keep.copy()
    keep["off"] = np.nan
    for a, c in zip(bins[:-1], bins[1:]):
        m = (keep.terrain_slope.abs() >= a) & (keep.terrain_slope.abs() < c)
        keep.loc[m, "off"] = offset((a, c))
    keep["dep"] = keep.d - keep.off
    # per-lake map error from the lake's own top edge (flooded <= 5 % of the time: almost no silt, same ground
    # cover and same SRTM error as the bed below): silt = bed change minus edge change
    edge = lake[(lake.occ >= 1) & (lake.occ <= 5) & (lake.flat == 0) & (lake.h_te_m <= top_l + 3)
                & (lake.terrain_slope.abs() < 0.3) & ((lake.wl.isna()) | (lake.h_te_m > lake.wl + 1))]
    edge_off = float((edge.d - off).median()) if len(edge) >= 30 else np.nan
    if os.environ.get("LASER_POINTS_DIR"):          # per-point deposits, for the where-does-silt-sit study
        _d = Path(os.environ["LASER_POINTS_DIR"]); _d.mkdir(parents=True, exist_ok=True)
        keep.assign(edge_off=edge_off, wl_pass=keep.wl)[["lon", "lat", "h_te_m", "occ", "dep", "edge_off", "time",
                                                         "pass", "terrain_slope"]].to_parquet(_d / f"{rid}.parquet")
    keep_r = keep[keep.occ > 10]
    rim_dep = float((keep_r.dep - edge_off).mean()) if np.isfinite(edge_off) and len(keep_r) >= 30 else np.nan
    yrs = (keep.time.dt.year + keep.time.dt.dayofyear / 365.25).mean() - 2000.1
    # zone area: GSW >= 1 % pixels whose SRTM height is in the same band (in SRTM heights)
    band_lo, band_hi = fs + 4, top_l - off
    px = (30.87 ** 2) * np.cos(np.radians(lat))[:, None] * np.ones(shape)
    zone = (occ >= 1) & (occ <= 50) & ~flat & (srtm > band_lo) & (srtm <= band_hi)
    area = float(px[zone].sum() / 1e6)
    # block bootstrap by ~1 km cells (points along a track are not independent)
    keep["cell"] = (keep.lat // 0.01).astype(int).astype(str) + "_" + (keep.lon // 0.01).astype(int).astype(str)
    land_band = land_band.assign(cell=(land_band.lat // 0.01).astype(int).astype(str) + "_" + (land_band.lon // 0.01).astype(int).astype(str))
    # resample bed cells (corrected deposits) and land cells (uncertainty of the land offset) together
    cm = keep.groupby("cell").dep.agg(["sum", "count"]); lm = land_band.groupby("cell").d.median()
    rng = np.random.default_rng(seed); means = []
    for _ in range(boot):
        z = cm.iloc[rng.integers(0, len(cm), len(cm))]; l = lm.iloc[rng.integers(0, len(lm), len(lm))]
        means.append(z["sum"].sum() / z["count"].sum() - (np.median(l) - np.median(lm)))
    dep = float(keep.dep.mean()); lo_, hi_ = np.percentile(means, [5, 95])
    # deposit by height (silt piles low/upstream; a bias would not follow height this way)
    hb = np.linspace(fs_l + 4, top_l, 5)
    byh = [round(float(keep.dep[(keep.h_te_m >= a) & (keep.h_te_m < c)].median()), 2)
           if ((keep.h_te_m >= a) & (keep.h_te_m < c)).sum() > 30 else None for a, c in zip(hb[:-1], hb[1:])]
    res = {"rid": rid, "srtm_flat": fs, "band_srtm_m": [round(band_lo, 1), round(float(band_hi), 1)],
           "bed_points": int(len(keep)), "passes": int(keep["pass"].nunique()), "cells": int(len(cm)),
           "land_points": int(len(land_band)), "land_spread_m": round(float(1.4826 * (land_band.d - land_band.d.median()).abs().median()), 2),
           "years": round(float(yrs), 1), "deposit_m": round(dep, 2), "deposit_ci90_m": [round(float(lo_), 2), round(float(hi_), 2)],
           "deposit_median_m": round(float(keep.dep.median()), 2), "zone_km2": round(area, 1),
           "vol_mcm": round(dep * area, 1), "rate_mcm_yr": round(float(dep * area / yrs), 2),
           "rate_ci90": [round(float(lo_ * area / yrs), 2), round(float(hi_ * area / yrs), 2)], "deposit_by_height_m": byh}
    res["detected"] = bool(lo_ > 0 or hi_ < 0)
    res.update({"edge_points": int(len(edge)), "edge_offset_m": round(edge_off, 2) if np.isfinite(edge_off) else None,
                "rim_deposit_m": round(rim_dep, 2) if np.isfinite(rim_dep) else None,
                "rim_rate_mcm_yr": round(rim_dep * area / yrs, 2) if np.isfinite(rim_dep) else None})
    # whole lake (deep part is never seen): empirical area-reduction curves, shape from satellite full area +
    # register dam height + design capacity
    try:
        import ear
        from scipy import ndimage
        from ris import catalog
        a = catalog.get_reservoir(int(rid.split("-")[1])); a = a.attrs if hasattr(a, "attrs") else a
        lab, _ = ndimage.label(np.nan_to_num(occ) >= 1)
        core, _ = ndimage.label(np.nan_to_num(occ) > 50)
        big = np.argmax(np.bincount(core.ravel())[1:]) + 1
        keep_l = np.unique(lab[core == big]); keep_l = keep_l[keep_l > 0]
        a_full = float(px[np.isin(lab, keep_l)].sum() / 1e6)
        full = float(band_hi) - 2
        h, cap = a.get("dam_hgt_m"), a.get("cap_mcm")
        res.update({"a_full_km2": round(a_full, 1), "full_srtm": round(full, 1), "dam_h": h, "cap_mcm": cap})
        if h and cap and h == h and cap == cap:
            floor = full + 3 - float(h)
            M = ear.shape_from_design(a_full, full - floor, cap)
            t = ear.total_from_band(res["vol_mcm"], band_lo, band_hi, floor, full, M)
            if t and t["band_share"] < 0.02:      # the seen band holds <2 % of the silt: no whole-lake figure
                res.update({"type": t.get("type"), "M": round(M, 2), "band_share": t["band_share"], "whole_rate": None})
            elif t:
                sh = t["band_share"]
                res.update({"type": t.get("type"), "M": round(M, 2), "band_share": round(sh, 3),
                            "whole_rate": round(res["rate_mcm_yr"] / sh, 2),
                            "whole_ci90": [round(v / sh, 2) for v in res["rate_ci90"]]})
    except Exception as e:  # noqa: BLE001
        res["whole_err"] = f"{type(e).__name__}: {str(e)[:80]}"
    print(res, flush=True)
    return res


if __name__ == "__main__":
    out = []
    for rid in sys.argv[1:]:
        try:
            r = run(rid)
            if r: out.append(r)
        except Exception as e:  # noqa: BLE001
            import traceback; traceback.print_exc()
    (HERE / "laser_silt.json").write_text(json.dumps(out, indent=1))
