"""3D-LAKES (Huang et al. 2025, Scientific Data 12:1625): area-elevation curves for 505k lakes and 5,198
reservoirs from ICESat-2 laser heights + Landsat water areas.

    L1: the observed part of the curve.
    L2: L1 extended down to the lake bottom (modelled bathymetry).

Used here for two things:
  1. an independent check of our own area-level curve (different satellites, different method);
  2. the deep part that optical satellites never see: storage below the lowest observed level, i.e. down to
     the minimum drawdown level and the dead storage below it. That gives *gross* storage, which can be
     scored against CWC gross-storage surveys. Everything from L2 below observed levels is *Modelled*.

Heights in 3D-LAKES are above the WGS84 ellipsoid (ICESat-2). Official Indian levels are above mean sea
level, so they are converted with the EGM2008 geoid height at the dam (60-100 m over India). pyproj fetches
only the small geoid tile it needs.

Data: https://zenodo.org/records/13107867 (open). Files kept zipped in data/raw/3dlakes/.
"""
from __future__ import annotations

import io
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path(__file__).resolve().parent.parent / "data" / "raw" / "3dlakes"
ZIPS = {"L1": RAW / "L1_A-E_product.zip", "L2": RAW / "L2_A-E_product.zip"}


@lru_cache(maxsize=2)
def _members(product: str) -> frozenset[str]:
    p = ZIPS[product]
    if not p.exists():
        return frozenset()
    try:
        with zipfile.ZipFile(p) as z:
            return frozenset(z.namelist())
    except zipfile.BadZipFile:          # still downloading or damaged
        return frozenset()


def available(hylak_id) -> list[str]:
    if hylak_id is None or hylak_id != hylak_id:
        return []
    h = int(hylak_id)
    return [p for p in ("L1", "L2") if f"{h}_{p}.csv" in _members(p)]


def raw_curve(hylak_id, product: str = "L2") -> pd.DataFrame | None:
    """Ellipsoidal elevation (m) and area (km2), sorted by elevation."""
    name = f"{int(hylak_id)}_{product}.csv"
    if name not in _members(product):
        return None
    with zipfile.ZipFile(ZIPS[product]) as z:
        d = pd.read_csv(io.BytesIO(z.read(name)))
    d = d.iloc[:, :2].set_axis(["elev_ellipsoid_m", "area_km2"], axis=1)   # L2 adds a third "Flag" column
    d["area_km2"] = d.area_km2 / 1e6
    d = d.dropna().sort_values("elev_ellipsoid_m").drop_duplicates("elev_ellipsoid_m")
    # area must not fall with height (small numerical wiggles in the product)
    d["area_km2"] = np.maximum.accumulate(d.area_km2.to_numpy())
    return d.reset_index(drop=True)


@lru_cache(maxsize=4096)
def geoid_height(lon: float, lat: float) -> float:
    """EGM2008 geoid height N (m): ellipsoidal height = orthometric height + N."""
    import pyproj
    pyproj.network.set_network_enabled(True)
    t = pyproj.Transformer.from_crs("EPSG:4979", "EPSG:4326+3855", always_xy=True)
    _, _, h = t.transform(lon, lat, 0.0)
    if not np.isfinite(h) or abs(h) > 200:
        raise RuntimeError("EGM2008 geoid grid not available")
    return float(-h)


def curve(res, product: str = "L2") -> pd.DataFrame | None:
    """3D-LAKES curve on mean-sea-level heights (level_m, area_km2) for a reservoir, or None."""
    h = res.attrs.get("hylak_id")
    if product not in available(h):
        return None
    from . import store
    d = raw_curve(h, product)
    n = geoid_height(round(res.lon, 3), round(res.lat, 3))
    dz = (store.read_json(res.id, "datum") or {}).get("offset_m", 0.0)   # sea level -> the gauge's own datum
    d["level_m"] = d.elev_ellipsoid_m - n - dz
    d.attrs["geoid_m"] = n
    return d[["level_m", "area_km2"]]


def volume_between(d: pd.DataFrame, z_lo: float, z_hi: float) -> float:
    """MCM between two levels (area km2 x m = MCM); clipped to the curve's own range."""
    lo, hi = max(z_lo, d.level_m.min()), min(z_hi, d.level_m.max())
    if hi <= lo:
        return 0.0
    z = np.linspace(lo, hi, 400)
    return float(np.trapezoid(np.interp(z, d.level_m, d.area_km2), z))


def compare_with(d: pd.DataFrame, coef: list[float], zmin: float, zmax: float) -> dict | None:
    """Area agreement between a 3D-LAKES curve and our fitted curve over the levels both cover."""
    lo, hi = max(zmin, d.level_m.min()), min(zmax, d.level_m.max())
    if hi - lo < 1.0:
        return None
    z = np.linspace(lo, hi, 60)
    ours = np.polyval(coef, z)
    theirs = np.interp(z, d.level_m, d.area_km2)
    best = min(((float(np.sqrt(np.mean((np.interp(z + s, d.level_m, d.area_km2) - ours) ** 2))), s)
                for s in np.arange(-8, 8.01, 0.1)), key=lambda t: t[0])
    return {"levels_m": [round(lo, 2), round(hi, 2)],
            "area_diff_pct": round(100 * float(np.mean(theirs - ours) / np.mean(ours)), 1),
            "area_rmse_km2": round(float(np.sqrt(np.mean((theirs - ours) ** 2))), 2),
            "best_shift_m": round(best[1], 1), "rmse_at_best_shift_km2": round(best[0], 2)}


def deep_part(res, z_lowest_seen: float, mddl_m: float | None, frl_m: float | None,
              our_area_at_lowest: float | None = None, shift_m: float = 0.0) -> dict | None:
    """Storage the optical record cannot see, from the 3D-LAKES L2 curve (Modelled):
    below the lowest observed level down to the MDDL (part of live storage), and below the MDDL (dead
    storage). The curve is first shifted by `shift_m` (best vertical match with our curve over shared
    levels; official datums differ from EGM2008 by a few metres), then its areas are scaled to match our
    curve at the lowest observed level, so only the *shape* of 3D-LAKES is used down there."""
    d = curve(res, "L2")
    if d is None:
        return None
    d = d.assign(level_m=d.level_m + shift_m)
    bottom = float(d.level_m.min())
    out = {"product": "3D-LAKES L2", "geoid_m": round(d.attrs.get("geoid_m", np.nan), 2), "shift_m": shift_m,
           "bottom_level_m": round(bottom, 2), "top_level_m": round(float(d.level_m.max()), 2)}
    if mddl_m is not None:
        out["dead_mcm_raw"] = round(volume_between(d, bottom, mddl_m), 1)
        out["live_below_seen_mcm_raw"] = round(volume_between(d, mddl_m, z_lowest_seen), 1) \
            if z_lowest_seen > mddl_m else 0.0
    if frl_m is not None:
        out["gross_mcm_raw"] = round(volume_between(d, bottom, frl_m), 1)
        if mddl_m is not None:
            out["live_mcm_raw"] = round(volume_between(d, mddl_m, frl_m), 1)
    a3 = float(np.interp(z_lowest_seen, d.level_m, d.area_km2))
    scale = (our_area_at_lowest / a3) if (our_area_at_lowest and a3 > 0) else 1.0
    out["scale_to_ours"] = round(scale, 3)
    for k in ("dead_mcm", "live_below_seen_mcm"):
        if k + "_raw" in out:
            out[k] = round(out[k + "_raw"] * scale, 1)
    return out
