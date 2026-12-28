"""Silt from the lake's own shape over time (no survey, no gauge).

Input: per-scene table from waterline.py (date, edge level z, lake area). For each era, fit a smooth, rising
area-level curve; over the level band both eras saw, the water the lake holds is the area integrated over level.
Less water held between the same two levels later = space filled by silt in that band.
Uncertainty by bootstrap over scenes.
"""
import sys

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

ERA_YEARS = 10
MIN_SCENES = 12


def srtm_flat_level(d: pd.DataFrame) -> float | None:
    """Levels at/below the Feb-2000 water surface read SRTM's flattened lake, not the bank; the edge level then
    sticks at one value. Return that value (mode of the rounded levels when a clear pile-up exists)."""
    z = d["z"].round(0)
    top = z.value_counts()
    if len(top) and top.iloc[0] >= max(5, 0.15 * len(z)):
        return float(top.index[0])
    return None


def curve(d: pd.DataFrame):
    iso = IsotonicRegression(increasing=True, out_of_bounds="clip")
    iso.fit(d.z.values, d.area_km2.values)
    return iso


def volume(iso, z0, z1, n=200):
    zz = np.linspace(z0, z1, n)
    return float(np.trapezoid(iso.predict(zz), zz))   # km2 x m = million m3


def eras(d: pd.DataFrame, years=ERA_YEARS):
    y0 = d.date.dt.year.min()
    d = d.assign(era=((d.date.dt.year - y0) // years))
    return {k: g for k, g in d.groupby("era") if len(g) >= MIN_SCENES}


def compare(d: pd.DataFrame, boot=300, seed=1):
    d = d.dropna(subset=["z", "area_km2"]).copy()
    d["date"] = pd.to_datetime(d.date)
    flat = srtm_flat_level(d)
    if flat is not None:
        d = d[d.z > flat + 0.5]
    E = eras(d)
    if len(E) < 2:
        return None, flat
    keys = sorted(E)
    a, b = E[keys[0]], E[keys[-1]]
    # common band: levels both eras saw well (10th-90th percentile overlap)
    lo = max(a.z.quantile(0.1), b.z.quantile(0.1))
    hi = min(a.z.quantile(0.9), b.z.quantile(0.9))
    if hi - lo < 1.0:
        return None, flat
    va, vb = volume(curve(a), lo, hi), volume(curve(b), lo, hi)
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(boot):
        aa = a.sample(len(a), replace=True, random_state=rng.integers(1e9))
        bb = b.sample(len(b), replace=True, random_state=rng.integers(1e9))
        diffs.append(volume(curve(aa), lo, hi) - volume(curve(bb), lo, hi))
    yrs = b.date.dt.year.mean() - a.date.dt.year.mean()
    out = {"era_old": f"{a.date.dt.year.min()}-{a.date.dt.year.max()}", "era_new": f"{b.date.dt.year.min()}-{b.date.dt.year.max()}",
           "n_old": len(a), "n_new": len(b), "band_m": [round(lo, 2), round(hi, 2)],
           "vol_old_mcm": round(va, 1), "vol_new_mcm": round(vb, 1), "lost_mcm": round(va - vb, 1),
           "lost_lo_mcm": round(float(np.percentile(diffs, 5)), 1), "lost_hi_mcm": round(float(np.percentile(diffs, 95)), 1),
           "years": round(float(yrs), 1), "rate_mcm_yr": round((va - vb) / yrs, 3) if yrs > 0 else None,
           "lost_pct_of_band": round(100 * (va - vb) / va, 2) if va else None}
    return out, flat


if __name__ == "__main__":
    for p in sys.argv[1:]:
        d = pd.read_csv(p)
        zcol = "z_b10" if "z_b10" in d else "z_p10"
        d = d.rename(columns={zcol: "z"})
        r, flat = compare(d)
        print(p.split("\\")[-1].split("/")[-1], "SRTM flat level:", flat, r)
