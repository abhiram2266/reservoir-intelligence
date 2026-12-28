"""Water levels from ICESat-2 laser heights, for reservoirs with no gauge and no altimeter target.

Measured, not modelled. Two things are measured independently:
  * how often each pixel was water (wet fraction f, every clear Landsat/Sentinel image, ris.depthmap grid);
  * the height of the ground itself (ICESat-2 ATL08, dry-season passes, ~0.5 m per 20 m segment).
Lower ground is under water more often, so ground height falls as f rises. Binning the laser points by f
gives that height-frequency relation z(f) directly; the area wet at least f often is counted on the grid.
Together they are the area-level curve, without any gauge.

Exposed ground only: on each pass the water surface is the median laser height over always-wet pixels
(f >= ALWAYS_WET); ground counts as exposed only where the current z(f) estimate stands at least
EXPOSED_M above that pass's water. The choice is made by f alone, never by a point's own height, which
would bias the low bins high. Three rounds settle it.

Each image with water area A then gets the level z(f_A), where the grid holds A at f >= f_A. Only inside
the f range the laser measured; nothing is extrapolated.

Checked against the 20 reservoirs that have gauge or altimeter curves (scratch test, 2026-12-10): the
volume between the lowest and highest laser-measured levels agreed to a median 5.2 % (shape error 0.33 m).
Per-pass laser water levels matched the gauges with a median scatter of 0.2 m (after the datum offset).
Heights are above the EGM2008 geoid, like the DEM terrain levels (ris.demlevels)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ris import store
from ris.catalog import Reservoir

SOURCE = "ICESat-2 laser + water frequency"
ALWAYS_WET = 950        # per mille: pixels this often wet are open water on a dry-season pass
EXPOSED_M = 1.0         # ground this far above the pass's water counts as exposed bed
BIN = 50                # per mille
MIN_BIN_POINTS = 20
MIN_PASS_WATER = 10     # laser points on always-wet pixels needed to read a pass's water level
MIN_BINS = 6
UNC_M = 0.5             # per-level uncertainty: ATL08 terrain height (~0.5 m) and the curve shape error


def _pava_dec(y: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted least-squares fit that never rises (pool adjacent violators)."""
    blocks: list[list[float]] = []
    for v, ww in zip(y, w):
        blocks.append([v * ww, ww, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] < blocks[-1][0] / blocks[-1][1]:
            s, ww2, n = blocks.pop()
            blocks[-1][0] += s; blocks[-1][1] += ww2; blocks[-1][2] += n
    out: list[float] = []
    for s, ww, n in blocks:
        out += [s / ww] * int(n)
    return np.array(out)


def _points(res: Reservoir, g: dict) -> pd.DataFrame | None:
    from ris import validate
    p = validate.DATA / f"{res.id}.parquet"
    if not p.exists():
        return None
    pts = pd.read_parquet(p)
    pts = pts.assign(h=validate._gauge_heights(res, pts))
    lon, lat = pts.lon.to_numpy(), pts.lat.to_numpy()
    pts["f"] = validate._sample(g, lon, lat, np.asarray(g["f"], float))
    pts["zone"] = validate._sample(g, lon, lat, np.asarray(g["zone"], float))
    return pts[(pts.zone > 0) & (pts.f > 0)]


def height_frequency(res: Reservoir, g: dict) -> dict:
    """z(f) from laser points: {usable, f (bin centres, per mille), z (m), n (points per bin), passes,
    pass_levels (DataFrame of per-pass water levels)} or {usable: False, reason}."""
    pts = _points(res, g)
    if pts is None:
        return {"usable": False, "reason": "no ICESat-2 laser data for this reservoir"}
    passes, rows = [], []
    for _, q in pts.groupby("granule"):
        w = q[q.f >= ALWAYS_WET]
        if len(w) < MIN_PASS_WATER:
            continue
        lvl = float(w.h.median())
        passes.append((q[q.f < 1000], lvl))
        rows.append({"date": pd.Timestamp(q.time.iloc[0]).tz_localize(None).normalize(), "level_m": lvl,
                     "spread_m": float(w.h.quantile(0.75) - w.h.quantile(0.25)), "points": int(len(w))})
    if len(passes) < 3:
        return {"usable": False, "reason": f"only {len(passes)} laser passes cross open water"}
    sel = pd.concat([q[q.h > lvl + 0.5] for q, lvl in passes])      # first guess only
    cen = z = n = np.array([])
    for _ in range(3):
        cen, med, cnt = [], [], []
        for lo in range(0, 1000, BIN):
            b = sel[(sel.f >= lo) & (sel.f < lo + BIN)]
            if len(b) >= MIN_BIN_POINTS:
                cen.append(lo + BIN / 2); med.append(float(b.h.median())); cnt.append(len(b))
        if len(cen) < MIN_BINS:
            return {"usable": False, "reason": f"laser covers only {len(cen)} wet-frequency bands"}
        cen, n = np.array(cen), np.array(cnt, float)
        z = _pava_dec(np.array(med), n)
        parts = []
        for q, lvl in passes:
            exposed = cen[z > lvl + EXPOSED_M]
            if len(exposed):
                parts.append(q[q.f < exposed.max() + BIN / 2])
        if not parts:
            return {"usable": False, "reason": "no exposed bed on any laser pass"}
        sel = pd.concat(parts)
    return {"usable": True, "f": cen, "z": z, "n": n, "passes": len(passes),
            "points": int(len(sel)), "pass_levels": pd.DataFrame(rows)}


def frequency_grid(res: Reservoir, water: pd.DataFrame, min_clear: float = 0.8) -> dict:
    """Wet-fraction grid for a reservoir with no levels yet (Earth Engine, cached as freq_raw.npz).
    The depth map's grid needs level-image pairs to pick its images; here the images are spread evenly
    over the water area instead, which orders them the same way (area rises with level). Only the
    wet fraction f and the zone are used; the z band of this grid is not a height and is not kept."""
    from ris import depthmap
    p = store.folder(res.id) / "freq_raw.npz"
    if p.exists():
        a = np.load(p)
        return {"f": a["f"], "zone": a["zone"], "bbox": a["bbox"].tolist(), "step": float(a["step"])}
    w = water[water.clear_frac >= min_clear]
    pseudo = w.assign(date=pd.to_datetime(w.date), level_m=w.area_km2)[["date", "sensor", "area_km2", "level_m"]]
    g = depthmap._local_grid(res, depthmap._spread_sample(pseudo, depthmap.MAX_IMAGES), 0.0)
    np.savez_compressed(p, f=g["f"], zone=g["zone"], bbox=np.array(g["bbox"]), step=g["step"])
    return {"f": g["f"], "zone": g["zone"], "bbox": list(g["bbox"]), "step": float(g["step"])}


def levels_from_areas(res: Reservoir, water: pd.DataFrame, g: dict, min_clear: float = 0.8) -> tuple[pd.DataFrame, dict]:
    """A level for every clear image whose water area falls inside the laser-measured range."""
    hf = height_frequency(res, g)
    if not hf["usable"]:
        return pd.DataFrame(), {"status": hf["reason"]}
    f = np.asarray(g["f"], float)
    zone = np.asarray(g["zone"]) > 0
    lat0 = (g["bbox"][1] + g["bbox"][3]) / 2
    px_km2 = (g["step"] * 111_320 * np.cos(np.radians(lat0))) * (g["step"] * 110_574) / 1e6
    fz = np.sort(f[zone])
    area_at = lambda F: (len(fz) - np.searchsorted(fz, F, side="left")) * px_km2   # noqa: E731  wet >= F
    fc, zc = hf["f"], hf["z"]
    a_c = np.array([area_at(F) for F in fc])            # falls as f rises
    w = water[water.clear_frac >= min_clear].copy()
    inside = (w.area_km2 >= a_c.min()) & (w.area_km2 <= a_c.max())
    w = w[inside]
    # area -> f -> z, both monotone; interpolate on rising area
    w["level_m"] = np.interp(w.area_km2.to_numpy(), a_c[::-1], zc[::-1])
    w["level_unc_m"] = UNC_M
    info = {"status": "ok", "passes": hf["passes"], "laser_points": hf["points"], "bands": int(len(fc)),
            "levels_m": [round(float(zc.min()), 2), round(float(zc.max()), 2)],
            "areas_km2": [round(float(a_c.min()), 1), round(float(a_c.max()), 1)],
            "images_outside_range": int((~inside).sum())}
    store.write_df(res.id, "laser_pass_levels", hf["pass_levels"])
    return w[["date", "area_km2", "sensor", "clear_frac", "level_m", "level_unc_m"]].reset_index(drop=True), info
