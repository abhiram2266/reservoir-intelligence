"""Where does silt sit? Feasibility check against MEASURED bed rise (ICESat-2 2018-26 minus SRTM 2000).

Input: data/benchmark/silt_map/points/<rid>.parquet (per-point deposits from laser_silt.py, LASER_POINTS_DIR).
Points are grouped into ~1 km cells (SRTM errors are correlated over that distance, so cells - not points -
are the honest unit). For each lake, the Spearman rank correlation between cell deposit and each clue:
  occ        how often the spot is under water (JRC GSW occurrence, %)
  relh       height within the lake's exposed band (0 = lowest seen, 1 = top)
  d_inlet    distance to the main river inlet / sqrt(lake area)
  d_dam      distance to the dam / sqrt(lake area)
  ear        the map method in the app today (USBR area-reduction curve + inlet weight), sampled at the cell
Signal test: is the sign of rho consistent across lakes (binomial test)? Repeatability: cells split at random
into two halves; rho on each half, correlated across lakes.

usage: python pattern_check.py
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ris import depthmap, store  # noqa: E402

PTS = ROOT / "data" / "benchmark" / "silt_map" / "points"
OUT = ROOT / "data" / "benchmark" / "silt_map"
MIN_CELLS = 8
CELL_DEG = 0.01


def km(lon1, lat1, lon2, lat2):
    return np.hypot((lon1 - lon2) * 111.32 * math.cos(math.radians(lat2)), (lat1 - lat2) * 110.57)


def grid_sample(g, arr, lon, lat):
    b = g["bbox"]; s = g["step"]
    r = ((b[3] - lat) / s).astype(int); c = ((lon - b[0]) / s).astype(int)
    ok = (r >= 0) & (r < arr.shape[0]) & (c >= 0) & (c < arr.shape[1])
    out = np.full(lon.shape, np.nan); out[ok] = arr[r[ok], c[ok]]
    return out


def lake_cells(rid):
    p = PTS / f"{rid}.parquet"
    pts = pd.read_parquet(p)
    if len(pts) < 30:
        return None
    res = store.read_json(rid, "reservoir") or {}
    g = depthmap.load(rid)
    wet = ~np.isnan(g["depth"]) if g is not None else None
    lat0 = res.get("lat"); lon0 = res.get("lon")
    area_km2 = float(wet.sum()) * (g["step"] * 111.32) ** 2 * math.cos(math.radians(lat0)) if g is not None else None
    L = math.sqrt(area_km2) if area_km2 else 1.0
    inl = [i for i in (store.read_json(rid, "inlets") or []) if (i.get("share_of_dam_catchment") or 0) >= 0.05]
    main = max(inl, key=lambda i: i["share_of_dam_catchment"]) if inl else None
    lo, la = pts.lon.to_numpy(float), pts.lat.to_numpy(float)
    pts["d_dam"] = km(lo, la, lon0, lat0) / L
    pts["d_inlet"] = km(lo, la, main["lon"], main["lat"]) / L if main else np.nan
    allin = store.read_json(rid, "inlets") or []
    pts["d_any_inlet"] = (np.min([km(lo, la, i["lon"], i["lat"]) for i in allin], axis=0) / L) if allin else np.nan
    pts["slope"] = pts.terrain_slope.abs()
    if g is not None:                                   # original depth below full level from the depth map
        pts["depth0"] = grid_sample(g, g.get("depth_base", g["depth"]), lo, la) / max(float(g.get("max_depth_m") or 1), 1)
    else:
        pts["depth0"] = np.nan
    pts["year"] = pd.to_datetime(pts.time).dt.year + pd.to_datetime(pts.time).dt.dayofyear / 365.25
    h = pts.h_te_m
    pts["relh"] = (h - h.quantile(0.02)) / max(h.quantile(0.98) - h.quantile(0.02), 1e-6)
    sp = store.folder(rid) / "sediment.npz"
    if g is not None and sp.exists():
        pts["ear"] = grid_sample(g, np.load(sp)["shape"], lo, la)
    else:
        pts["ear"] = np.nan
    pts["cell"] = (pts.lat // CELL_DEG).astype(int).astype(str) + "_" + (pts.lon // CELL_DEG).astype(int).astype(str)
    cols = ["dep", "occ", "relh", "d_inlet", "d_dam", "ear", "lon", "lat", "d_any_inlet", "slope", "depth0", "year"]
    c = pts.groupby("cell")[cols].mean()
    c["n"] = pts.groupby("cell").size()
    c["rid"] = rid
    return c.reset_index()


def main():
    rows, cells = [], []
    rng = np.random.default_rng(2026)
    for p in sorted(PTS.glob("*.parquet")):
        rid = p.stem
        try:
            c = lake_cells(rid)
        except Exception as e:  # noqa: BLE001
            print(rid, "error", e); continue
        if c is None or len(c) < MIN_CELLS:
            continue
        cells.append(c)
        r = {"rid": rid, "cells": len(c), "dep_mean": round(float(c.dep.mean()), 2), "L_km": None}
        half = rng.random(len(c)) < 0.5
        for f in ["occ", "relh", "d_inlet", "d_dam", "ear", "d_any_inlet", "slope", "depth0"]:
            ok = c[f].notna()
            if ok.sum() >= MIN_CELLS and c.loc[ok, f].nunique() > 2:
                r[f] = stats.spearmanr(c.loc[ok, f], c.loc[ok, "dep"])[0]
                for nm, m in (("A", half), ("B", ~half)):
                    mm = ok & m
                    r[f + nm] = stats.spearmanr(c.loc[mm, f], c.loc[mm, "dep"])[0] if mm.sum() >= 4 else np.nan
        rows.append(r)
    t = pd.DataFrame(rows)
    pd.concat(cells).to_csv(OUT / "cells.csv", index=False)
    t.to_csv(OUT / "pattern_by_lake.csv", index=False)
    print(f"lakes: {len(t)}, cells: {int(t.cells.sum())}, median cells/lake {t.cells.median():.0f}")
    for f in ["occ", "relh", "d_inlet", "d_dam", "ear", "d_any_inlet", "slope", "depth0"]:
        v = t[f].dropna()
        pos = int((v > 0).sum())
        bp = stats.binomtest(pos, len(v)).pvalue if len(v) else np.nan
        ab = t[[f + "A", f + "B"]].dropna()
        rep = stats.spearmanr(ab.iloc[:, 0], ab.iloc[:, 1])[0] if len(ab) > 5 else np.nan
        print(f"  {f:8s} median rho {v.median():+.2f}  positive in {pos}/{len(v)} lakes (sign p={bp:.3f})  "
              f"split-half repeatability {rep:+.2f}")


if __name__ == "__main__":
    main()
