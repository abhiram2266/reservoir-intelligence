"""Where silt sits in a lake: our survey-free placement (no USBR area-reduction curves).

Two parts, both learned from measurements:
  * UP AND DOWN - how much of the silt lies below the lowest usable level (MDDL, the dead zone): always the Gap 1
    dead-zone model (ris.siltmodel, held-out fold for surveyed dams; locked test 29.7 % median error, 12.4 % in its
    reliable tier). The dam's own CWC survey is never used (scene._dead_split). Dead-zone silt goes on cells deeper than the MDDL depth, the rest on the others.
  * ACROSS THE LAKE - a gradient-boosted model trained on 71 lakes' laser-measured bed rise (ICESat-2 2018-26 minus
    SRTM 2000, 1 km cells; scripts/silt_map/). Clues every dam has: how often a spot is under water (JRC Global Surface
    Water occurrence), its depth on the pre-laser depth map, and its distances to the main river inlet, any inlet and
    the dam. It gives each cell a rank; ranks become thickness weights with the contrast the laser measured between
    the top and bottom 30 % of cells. Locked test on 21 unseen lakes: as good as the USBR curves, not better.
"""
from __future__ import annotations

import json
import math
import time
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import config, store

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "data" / "models" / "silt_place.joblib"
META = ROOT / "data" / "models" / "silt_place_meta.json"
SMOOTH_M = 400.0     # gaussian sigma (m) of the placement weights, ~ the 1 km training cells
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"


@lru_cache(maxsize=1)
def _models():
    import joblib
    if not MODEL.exists():
        return None
    return joblib.load(MODEL)


def meta() -> dict:
    return json.loads(META.read_text()) if META.exists() else {}


def _pc(coll: str, bbox: list[float]):
    import requests
    h = {"User-Agent": config.USER_AGENT}
    feats = requests.post(STAC, json={"collections": [coll], "bbox": bbox, "limit": 50}, headers=h, timeout=120).json()["features"]
    tok = requests.get(f"https://planetarycomputer.microsoft.com/api/sas/v1/token/{coll}", headers=h, timeout=60).json()["token"]
    return feats, tok


def occurrence(rid: str, g: dict, refresh: bool = False) -> np.ndarray | None:
    """JRC Global Surface Water occurrence (% of time under water, 1984-2021) on the depth-map grid; cached."""
    p = store.folder(rid) / "occurrence.npz"
    if p.exists() and not refresh:
        occ = np.load(p)["occ"]
        if occ.shape == g["depth"].shape:            # an older depth map had another grid: fetch it again
            return occ
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import Resampling, reproject
    b, s = g["bbox"], g["step"]
    shape = g["depth"].shape
    tr = from_origin(b[0], b[3], s, s)
    out = np.full(shape, np.nan, "float32")
    for k in range(3):
        try:
            feats, tok = _pc("jrc-gsw", list(b))
            for it in feats:
                with rasterio.open(f"{it['assets']['occurrence']['href']}?{tok}") as src:
                    tmp = np.full(shape, np.nan, "float32")
                    reproject(rasterio.band(src, 1), tmp, dst_transform=tr, dst_crs="EPSG:4326",
                              resampling=Resampling.nearest, dst_nodata=np.nan)
                    if src.nodata is not None:
                        tmp[tmp == src.nodata] = np.nan
                out = np.where(np.isfinite(tmp), tmp, out)
            break
        except Exception:  # noqa: BLE001
            time.sleep(10 * (k + 1))
    out[out > 100] = np.nan
    if not np.isfinite(out).any():
        return None
    np.savez_compressed(p, occ=out)
    return out


def _rank(a: np.ndarray, wet: np.ndarray) -> np.ndarray:
    r = np.full(a.shape, 0.5)
    v = a[wet]
    ok = np.isfinite(v)
    if ok.sum() > 1:
        order = v[ok].argsort().argsort()
        rr = np.full(v.shape, 0.5); rr[ok] = (order + 1) / ok.sum()
        r[wet] = rr
    return r


def _dist_km(g: dict, pts: list[tuple[float, float]], lat0: float) -> np.ndarray:
    """Distance (km) from every grid cell to the nearest of pts (lon, lat), computed on a coarse grid."""
    b, s = g["bbox"], g["step"]
    H, W = g["depth"].shape
    lon = b[0] + (np.arange(W) + 0.5) * s; lat = b[3] - (np.arange(H) + 0.5) * s
    kx = 111.32 * math.cos(math.radians(lat0)); ky = 110.57
    d = np.full((H, W), np.inf)
    for x, y in pts:
        d = np.minimum(d, np.hypot((lon[None, :] - x) * kx, (lat[:, None] - y) * ky))
    return d


def weights(res, g: dict) -> tuple[np.ndarray, dict] | None:
    """Relative silt thickness weight per cell (mean 1 over wet cells) and info about how it was made."""
    m = _models()
    if m is None:
        return None
    depth = g["depth_base"]
    wet = ~np.isnan(g["depth"])
    inl = [i for i in (store.read_json(res.id, "inlets") or []) if (i.get("share_of_dam_catchment") or 0) >= 0.05]
    allin = store.read_json(res.id, "inlets") or []
    if not inl:
        return None
    main = max(inl, key=lambda i: i["share_of_dam_catchment"])
    d_in = _dist_km(g, [(main["lon"], main["lat"])], res.lat)
    d_dam = _dist_km(g, [(res.lon, res.lat)], res.lat)
    d_any = _dist_km(g, [(i["lon"], i["lat"]) for i in allin], res.lat)
    feats = {"depth0_r": _rank(depth, wet), "along_r": _rank(d_in / np.maximum(d_in + d_dam, 1e-6), wet),
             "d_inlet_r": _rank(d_in, wet), "d_dam_r": _rank(d_dam, wet), "d_any_inlet_r": _rank(d_any, wet)}
    occ = None
    try:
        occ = occurrence(res.id, g)
    except Exception:  # noqa: BLE001
        occ = None
    kind = "full" if occ is not None else "noocc"
    if occ is not None:
        feats["occ_r"] = _rank(np.where(np.isfinite(occ), occ, 100.0), wet)
    mm = m[kind]
    import pandas as pd
    X = pd.DataFrame({c: feats[c][wet] for c in mm["cols"]})
    p = mm["model"].predict(X)
    r = (p.argsort().argsort() + 1) / len(p)                 # within-lake rank of the prediction
    s = mm["contrast"] / 0.7                                  # top-30 % minus bottom-30 % mean rank = 0.7
    w = np.zeros(depth.shape)
    w[wet] = np.clip(1 + s * (r - 0.5), 0.05, None)
    # the model was trained on ~1 km cells: smooth to that scale (normalised so the shoreline is not thinned)
    from scipy import ndimage
    sig = max(1.0, SMOOTH_M / (g["step"] * 111_320 * math.cos(math.radians(res.lat))))
    num = ndimage.gaussian_filter(w, sig); den = ndimage.gaussian_filter(wet.astype(float), sig)
    w = np.where(wet, num / np.maximum(den, 1e-6), 0)
    w[wet] /= w[wet].mean()
    return w, {"placement": kind, "contrast": round(mm["contrast"], 3), "main_inlet": [main["lon"], main["lat"]]}


def mddl_depth(g: dict, dead_frac: float, px_m2: float) -> float | None:
    """Depth below full level of the lowest usable level: the level under which the depth map holds the same
    share of its volume as dead storage is of the design capacity (the map's total may differ from the design)."""
    d = g["depth"][~np.isnan(g["depth"])]
    if not len(d) or not dead_frac or not 0 < dead_frac < 1:
        return None
    dead0_mcm = dead_frac * d.sum() * px_m2 / 1e6
    lo, hi = 0.0, float(d.max())
    for _ in range(50):
        mid = (lo + hi) / 2
        v = np.clip(d - mid, 0, None).sum() * px_m2 / 1e6
        lo, hi = (mid, hi) if v > dead0_mcm else (lo, mid)
    return (lo + hi) / 2
