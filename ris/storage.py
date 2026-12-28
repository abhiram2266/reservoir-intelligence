"""Area-elevation curves per era and storage (capacity) loss between eras.

Idea in plain words: at the same water level, a reservoir that has filled with mud spreads over a
smaller area. So for each era (e.g. 2003-2012) we fit "area vs level". Integrating area over level
gives volume (km² x m = million m³ = MCM). The volume between two eras' curves, over the range of
levels both eras actually observed, is storage lost (or gained) between them. A bootstrap (resampling
the image/level pairs) gives the uncertainty range.

Only the observed level range is compared - we never extrapolate below the lowest level seen.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import ERA_LENGTH_YEARS

MIN_PAIRS_PER_ERA = 8
MIN_LEVEL_RANGE_M = 2.0


@dataclass
class Curve:
    era: str
    start: int
    end: int
    coef: np.ndarray          # polynomial area(level) coefficients (highest power first)
    zmin: float
    zmax: float
    n: int
    rmse_km2: float

    def area(self, z):
        return np.polyval(self.coef, z)

    def volume(self, z_lo: float, z_hi: float, n: int = 400) -> float:
        z = np.linspace(z_lo, z_hi, n)
        return float(np.trapezoid(self.area(z), z))

    def to_dict(self) -> dict:
        return {"era": self.era, "start": self.start, "end": self.end, "coef": self.coef.tolist(),
                "zmin": self.zmin, "zmax": self.zmax, "n": self.n, "rmse_km2": self.rmse_km2}


def fit_curve(z: np.ndarray, a: np.ndarray, era: str = "", start: int = 0, end: int = 0) -> Curve | None:
    """Robust monotonic fit: quadratic if it is increasing over the observed range, else linear.
    Points more than 3.5 robust SDs off the first fit are removed and the fit repeated."""
    z, a = np.asarray(z, float), np.asarray(a, float)
    ok = np.isfinite(z) & np.isfinite(a)
    z, a = z[ok], a[ok]
    if len(z) < MIN_PAIRS_PER_ERA or (z.max() - z.min()) < MIN_LEVEL_RANGE_M:
        return None
    zz = np.linspace(z.min(), z.max(), 200)
    tol = 1e-6 * max(1.0, float(np.abs(a).mean()))   # ignore rounding-level negative slopes
    for _ in range(2):
        best = None
        for deg in (2, 1):
            c = np.polyfit(z, a, deg)
            if deg == 2 and np.any(np.polyval(np.polyder(c), zz) < -tol):
                continue
            best = c
            break
        if best is None:
            return None
        resid = a - np.polyval(best, z)
        mad = np.median(np.abs(resid - np.median(resid))) * 1.4826
        keep = np.abs(resid) <= max(3.5 * mad, 1e-9)
        if keep.all() or keep.sum() < MIN_PAIRS_PER_ERA:
            break
        z, a = z[keep], a[keep]
    if len(best) == 2 and best[0] < -tol:   # area must grow with level
        return None
    rmse = float(np.sqrt(np.mean((a - np.polyval(best, z)) ** 2)))
    return Curve(era=era, start=start, end=end, coef=best, zmin=float(z.min()), zmax=float(z.max()),
                 n=int(len(z)), rmse_km2=rmse)


def assign_eras(pairs: pd.DataFrame, length: int = ERA_LENGTH_YEARS) -> pd.DataFrame:
    """Split pairs into consecutive eras of `length` years ending at the latest year, so the most
    recent era is always complete; merge an undersized oldest era into its neighbour."""
    p = pairs.copy()
    if p.empty:
        p["era"] = []
        return p
    last = p.date.dt.year.max()
    p["era_idx"] = (last - p.date.dt.year) // length
    counts = p.era_idx.value_counts()
    oldest = p.era_idx.max()
    if oldest > 0 and counts.get(oldest, 0) < MIN_PAIRS_PER_ERA:
        p.loc[p.era_idx == oldest, "era_idx"] = oldest - 1
    bounds = p.groupby("era_idx").date.agg(lambda d: (d.dt.year.min(), d.dt.year.max()))
    p["era"] = p.era_idx.map(lambda i: f"{bounds[i][0]}-{bounds[i][1]}")
    return p


def era_curves(pairs: pd.DataFrame, length: int = ERA_LENGTH_YEARS) -> list[Curve]:
    p = assign_eras(pairs, length)
    curves = []
    for era, g in p.groupby("era"):
        c = fit_curve(g.level_m.to_numpy(), g.area_km2.to_numpy(), era,
                      int(g.date.dt.year.min()), int(g.date.dt.year.max()))
        if c:
            curves.append(c)
    return sorted(curves, key=lambda c: c.start)


def capacity_change(old: Curve, new: Curve) -> dict | None:
    """Storage lost between two eras over their common level range (positive = lost)."""
    lo, hi = max(old.zmin, new.zmin), min(old.zmax, new.zmax)
    if hi - lo < MIN_LEVEL_RANGE_M:
        return None
    v_old, v_new = old.volume(lo, hi), new.volume(lo, hi)
    return {"from_era": old.era, "to_era": new.era, "level_lo_m": lo, "level_hi_m": hi,
            "volume_old_mcm": v_old, "volume_new_mcm": v_new, "loss_mcm": v_old - v_new,
            "loss_pct_of_range": 100 * (v_old - v_new) / v_old if v_old > 0 else None,
            "years_between": (new.start + new.end) / 2 - (old.start + old.end) / 2}


def bootstrap_change(pairs: pd.DataFrame, n_boot: int = 300, seed: int = 0,
                     length: int = ERA_LENGTH_YEARS) -> pd.DataFrame:
    """Capacity change of every era relative to the first era, with 5-95 % bootstrap range."""
    p = assign_eras(pairs, length)
    curves = era_curves(pairs, length)
    if len(curves) < 2:
        return pd.DataFrame()
    base = curves[0]
    rng = np.random.default_rng(seed)
    rows = []
    for c in curves[1:]:
        ch = capacity_change(base, c)
        if not ch:
            continue
        g0, g1 = p[p.era == base.era], p[p.era == c.era]
        sims = []
        for _ in range(n_boot):
            s0 = g0.iloc[rng.integers(0, len(g0), len(g0))]
            s1 = g1.iloc[rng.integers(0, len(g1), len(g1))]
            b0 = fit_curve(s0.level_m.to_numpy(), s0.area_km2.to_numpy())
            b1 = fit_curve(s1.level_m.to_numpy(), s1.area_km2.to_numpy())
            if b0 and b1:
                lo, hi = ch["level_lo_m"], ch["level_hi_m"]
                sims.append(b0.volume(lo, hi) - b1.volume(lo, hi))
        ch["loss_p05_mcm"] = float(np.percentile(sims, 5)) if len(sims) > 20 else None
        ch["loss_p95_mcm"] = float(np.percentile(sims, 95)) if len(sims) > 20 else None
        ch["mid_year"] = (c.start + c.end) / 2
        ch["base_mid_year"] = (base.start + base.end) / 2
        ch["loss_rate_mcm_per_year"] = ch["loss_mcm"] / ch["years_between"] if ch["years_between"] > 0 else None
        rows.append(ch)
    return pd.DataFrame(rows)


def storage_series(levels: pd.DataFrame, curve: Curve) -> pd.DataFrame:
    """Water stored above the lowest observed level of `curve`, for every level reading (MCM)."""
    if levels is None or levels.empty:
        return pd.DataFrame(columns=["date", "level_m", "storage_mcm"])
    z = levels.level_m.clip(curve.zmin, curve.zmax)
    vol = [curve.volume(curve.zmin, zi) if zi > curve.zmin else 0.0 for zi in z]
    return pd.DataFrame({"date": levels.date, "level_m": levels.level_m, "storage_mcm": vol})


def validate_official(curve: Curve, official: pd.DataFrame) -> tuple[dict, pd.DataFrame] | None:
    """Compare satellite storage with official live storage on the same days.

    Both are compared as 'storage above z0', where z0 is the lowest level covered by both the curve
    and the official level-storage records:
        official(L) - official(z0)   vs   integral of satellite area from z0 to L.
    Only days within the curve's own years are used, so sediment deposited between periods does not
    leak into the comparison."""
    if official is None or official.empty or "live_storage_mcm" not in official:
        return None
    o = official.dropna(subset=["level_m", "live_storage_mcm"])
    o = o[o.live_storage_mcm > 0]
    if curve.start and curve.end:
        o = o[(o.date.dt.year >= curve.start) & (o.date.dt.year <= curve.end)]
    rel = o.groupby("level_m").live_storage_mcm.median().sort_index()
    if len(rel) < 10:
        return None
    z0 = max(curve.zmin, float(rel.index.min()))
    z1 = min(curve.zmax, float(rel.index.max()))
    o = o[(o.level_m >= z0) & (o.level_m <= z1)]
    if len(o) < 10 or z1 - z0 < MIN_LEVEL_RANGE_M:
        return None
    v0 = float(np.interp(z0, rel.index.to_numpy(), rel.to_numpy()))
    o = o.assign(official_mcm=o.live_storage_mcm - v0,
                 satellite_mcm=[curve.volume(z0, z) for z in o.level_m])
    o["diff_mcm"] = o.satellite_mcm - o.official_mcm
    top = float(np.interp(z1, rel.index.to_numpy(), rel.to_numpy())) - v0
    rmse = float(np.sqrt((o.diff_mcm ** 2).mean()))
    summary = {
        "days": int(len(o)), "level_range_m": [round(z0, 2), round(z1, 2)],
        "official_storage_in_range_mcm": round(top, 1),
        "satellite_storage_in_range_mcm": round(curve.volume(z0, z1), 1),
        "difference_pct": round(100 * (curve.volume(z0, z1) - top) / max(top, 1e-6), 1),
        "bias_mcm": round(float(o.diff_mcm.median()), 1),
        "rmse_mcm": round(rmse, 1),
        "error_pct_of_range": round(100 * rmse / max(top, 1e-6), 1),
    }
    return summary, o[["date", "level_m", "official_mcm", "satellite_mcm", "diff_mcm"]].reset_index(drop=True)


def _tangent_volume(c: Curve, z0: float, z1: float, at: float) -> float:
    """Volume between z0 and z1 with the area extended along the curve's tangent at `at` (never < 0).
    Used only to bridge short gaps outside the observed levels."""
    slope = float(np.polyval(np.polyder(c.coef), at))
    z = np.linspace(z0, z1, 200)
    a = np.clip(c.area(at) + slope * (z - at), 0, None)
    return float(np.trapezoid(a, z))


def _split_volume(c: Curve, z_lo: float, z_hi: float, o_lo: float, o_hi: float) -> tuple[float, float]:
    """(measured, extended) volume between z_lo and z_hi when the curve is observed on [o_lo, o_hi]."""
    m_lo, m_hi = max(z_lo, o_lo), min(z_hi, o_hi)
    measured = c.volume(m_lo, m_hi) if m_hi > m_lo else 0.0
    ext = 0.0
    if z_lo < o_lo:
        ext += _tangent_volume(c, z_lo, min(o_lo, z_hi), o_lo)
    if z_hi > o_hi:
        ext += _tangent_volume(c, max(o_hi, z_lo), z_hi, o_hi)
    return measured, ext


MAX_GAP_SHARE = 0.5   # refuse when more than half of the level range would be extended rather than measured


def live_capacity(pairs: pd.DataFrame, z_lo: float, z_hi: float, n_boot: int = 300, seed: int = 0) -> dict | None:
    """Live storage between two levels (e.g. minimum drawdown level and full reservoir level) from the
    area-level pairs, with a bootstrap 5-95 % range.

    The part of the range the satellite record covers is *measured*. Short gaps above the highest or below
    the lowest observed level are bridged along the curve's tangent (*modelled*); their volume gets a
    +/-30 % allowance in the range, and `measured_share` says how much of the answer was measured."""
    if pairs is None or len(pairs) < MIN_PAIRS_PER_ERA or not (z_hi > z_lo):
        return None
    z, a = pairs.level_m.to_numpy(float), pairs.area_km2.to_numpy(float)
    o_lo, o_hi = float(np.nanpercentile(z, 1)), float(np.nanpercentile(z, 99))
    covered = max(0.0, min(z_hi, o_hi) - max(z_lo, o_lo))
    if covered / (z_hi - z_lo) < 1 - MAX_GAP_SHARE:
        return None
    c = fit_curve(z, a)
    if c is None:
        return None
    meas, ext = _split_volume(c, z_lo, z_hi, o_lo, o_hi)
    rng = np.random.default_rng(seed)
    vs = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(pairs), len(pairs))
        b = fit_curve(z[idx], a[idx])
        if b is not None:
            m, e = _split_volume(b, z_lo, z_hi, o_lo, o_hi)
            vs.append(m + e * rng.uniform(0.7, 1.3))
    lo, hi = (np.percentile(vs, [5, 95]) if vs else (np.nan, np.nan))
    total = meas + ext
    return {"level_lo_m": z_lo, "level_hi_m": z_hi, "live_mcm": round(total, 1),
            "live_p05_mcm": round(float(lo), 1), "live_p95_mcm": round(float(hi), 1),
            "measured_mcm": round(meas, 1), "extended_mcm": round(ext, 1),
            "measured_share": round(meas / total, 3) if total > 0 else None,
            "observed_levels_m": [round(o_lo, 2), round(o_hi, 2)],
            "years": [int(pairs.date.dt.year.min()), int(pairs.date.dt.year.max())], "pairs": int(len(pairs))}
