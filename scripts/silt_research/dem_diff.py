"""Survey-free silt from two free elevation maps taken ~12 years apart (works for any reservoir).

SRTM (Feb 2000) and Copernicus GLO-30 (TanDEM-X, 2011-2015) both measured the lake bed wherever it lay dry
at their acquisition (the drawdown zone above each map's flat water surface). Silt laid down in between
raises the bed: GLO-30 minus SRTM there = deposit thickness. Each map's own errors (datum, radar band,
vegetation) are removed by the same difference on nearby never-flooded land with similar slope.

usage: python dem_diff.py <rid> [<rid> ...]   -> prints deposit (m), volume (MCM) and rate (MCM/yr) per lake
"""
import sys
import time
from pathlib import Path

import numpy as np
import requests
import rasterio
from rasterio.warp import reproject, Resampling
from rasterio.transform import from_origin

ROOT = Path(r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from ris import depthmap, config  # noqa: E402
from waterline import srtm_tile  # noqa: E402

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
H = {"User-Agent": config.USER_AGENT}
_tok = {}
YEARS = 2012.5 - 2000.1      # GLO-30 (TanDEM-X 2011-2015, mostly 2011-2013) minus SRTM (Feb 2000)


def token(coll):
    if _tok.get(coll, (0, 0))[1] < time.time():
        for k in range(5):
            try:
                j = requests.get(f"https://planetarycomputer.microsoft.com/api/sas/v1/token/{coll}", headers=H, timeout=60).json()
                _tok[coll] = (j["token"], time.time() + 600); break
            except Exception:  # noqa: BLE001
                time.sleep(20 * (k + 1))
    return _tok[coll][0]


def search(coll, bbox):
    for k in range(5):
        try:
            r = requests.post(STAC, json={"collections": [coll], "bbox": list(bbox), "limit": 50}, headers=H, timeout=120)
            r.raise_for_status(); return r.json()["features"]
        except Exception:  # noqa: BLE001
            time.sleep(20 * (k + 1))
    raise RuntimeError(f"STAC search failed for {coll}")


def onto(coll, asset, bbox, tr, shape, resampling=Resampling.bilinear):
    """Mosaic a Planetary Computer raster onto our lat/lon grid."""
    out = np.full(shape, np.nan, "float32")
    for it in search(coll, bbox):
        href = it["assets"][asset]["href"]
        for k in range(4):
            try:
                with rasterio.open(f"{href}?{token(coll)}") as src:
                    tmp = np.full(shape, np.nan, "float32")
                    reproject(rasterio.band(src, 1), tmp, dst_transform=tr, dst_crs="EPSG:4326",
                              resampling=resampling, dst_nodata=np.nan)
                    src_nd = src.nodata
                if src_nd is not None:
                    tmp[tmp == src_nd] = np.nan
                out = np.where(np.isfinite(tmp), tmp, out); break
            except Exception as e:  # noqa: BLE001
                _tok.pop(coll, None); time.sleep(15 * (k + 1)); err = e
        else:
            print("   read failed", coll, type(err).__name__)
    return out


def srtm_grid(bbox):
    lo0, la0, lo1, la1 = bbox
    c0, c1 = int(np.floor(lo0 * 3600)), int(np.ceil(lo1 * 3600))
    r0, r1 = int(np.floor(la0 * 3600)), int(np.ceil(la1 * 3600))
    tr = from_origin((c0 - 0.5) / 3600, (r1 + 0.5) / 3600, 1 / 3600, 1 / 3600)   # .hgt posts are cell centres
    shape = (r1 - r0 + 1, c1 - c0 + 1)
    z = np.full(shape, np.nan)
    rows = r1 - np.arange(shape[0]); cols = c0 + np.arange(shape[1])
    lat = rows / 3600; lon = cols / 3600
    for la in np.unique(np.floor(lat - 1e-9).astype(int)):
        for lo in np.unique(np.floor(lon - 1e-9).astype(int)):
            t = srtm_tile(la, lo)
            ri = np.where(np.floor(lat - 1e-9) == la)[0]; ci = np.where(np.floor(lon - 1e-9) == lo)[0]
            tr_r = np.clip(np.round((la + 1 - lat[ri]) * 3600).astype(int), 0, 3600)
            tr_c = np.clip(np.round((lon[ci] - lo) * 3600).astype(int), 0, 3600)
            z[np.ix_(ri, ci)] = t[np.ix_(tr_r, tr_c)]
    return z, tr, shape, lat


def mode(a):
    a = a[np.isfinite(a)].round().astype(int)
    v, c = np.unique(a, return_counts=True)
    return float(v[np.argmax(c)])


def slope(z, lat):
    dy = 30.87; dx = 30.87 * np.cos(np.radians(lat))[:, None]
    gy, gx = np.gradient(z)
    return np.hypot(gx / dx, gy / dy)


def run(rid, boot=300, seed=0):
    gm = depthmap.load(rid)
    b = gm["bbox"]; pad = 0.03
    bbox = (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)
    srtm, tr, shape, lat = srtm_grid(bbox)
    glo = onto("cop-dem-glo-30", "data", bbox, tr, shape)
    occ = onto("jrc-gsw", "occurrence", bbox, tr, shape, Resampling.nearest)
    occ[occ > 100] = np.nan
    fs, fg = mode(srtm[occ > 50]), mode(glo[occ > 50])          # each map's flat lake surface
    sl = (slope(srtm, lat) + slope(glo, lat)) / 2
    d = glo - srtm
    ok = np.isfinite(d) & np.isfinite(occ)
    # drawdown zone: flooded sometimes (GSW 5-95 %), above both maps' flat water (+1 m), not a cliff
    # the main lake only: the connected sometimes-wet patch that holds the biggest always-wet patch
    from scipy import ndimage
    lab, _ = ndimage.label(np.nan_to_num(occ) >= 5)
    core, nc = ndimage.label(np.nan_to_num(occ) > 50)
    big = np.argmax(np.bincount(core.ravel())[1:]) + 1
    keep = np.unique(lab[core == big]); keep = keep[keep > 0]
    lake = np.isin(lab, keep)
    # highest water mark: SRTM height along the rarely-wet rim (GSW 5-15 %) of the main lake
    rim = lake & (occ >= 1) & (occ <= 10) & (srtm > fs + 1)
    top = float(np.nanmedian(srtm[rim])) + 2 if rim.sum() > 30 else np.nan
    # select on the AVERAGE of the two maps, with a 3 m margin above the higher flat water: selecting on either
    # map alone keeps only its high-noise pixels and fakes a deposit (or an erosion)
    mz = (srtm + glo) / 2
    lowest = max(fs, fg) + 3
    dz = ok & lake & (occ >= 1) & (occ <= 95) & (mz > lowest) & (mz <= top) & (sl < 0.3)
    # stable land: never water, no water within ~150 m, same height range as the zone (+30 m), same slopes
    near_water = ndimage.binary_dilation(np.nan_to_num(occ) > 0, iterations=5)
    st = ok & (occ == 0) & ~near_water & (mz > lowest) & (mz < top + 30) & (sl < 0.3)
    if dz.sum() < 100 or st.sum() < 500:
        print(f"{rid}: too little drawdown zone ({dz.sum()}) or stable land ({st.sum()})"); return None
    # error model from stable land, by slope bin (radar bias grows with slope/vegetation)
    bins = np.quantile(sl[dz], [0, .2, .4, .6, .8, 1.0]); bins[0], bins[-1] = 0, 1
    corr = np.full(shape, np.nan)
    for lo, hi in zip(bins[:-1], bins[1:]):
        m_st = st & (sl >= lo) & (sl < hi)
        if m_st.sum() < 50:
            m_st = st
        corr[(sl >= lo) & (sl < hi)] = np.median(d[m_st])
    dc = d - corr
    px = (30.87 ** 2) * np.cos(np.radians(lat))[:, None] * np.ones(shape)
    vol = float(np.sum(dc[dz] * px[dz]) / 1e6)
    # block bootstrap (10x10 pixel blocks) for the zone mean and the stable-land correction together
    rng = np.random.default_rng(seed)
    blk = (np.arange(shape[0])[:, None] // 10) * 10000 + (np.arange(shape[1])[None, :] // 10)
    zb, sb = np.unique(blk[dz]), np.unique(blk[st])
    zid, sid = blk[dz], blk[st]
    import pandas as pd
    Z = pd.DataFrame({"b": zid, "v": d[dz] * px[dz], "a": px[dz], "s": sl[dz]}).groupby("b").sum()
    S = pd.DataFrame({"b": sid, "v": d[st]}).groupby("b")["v"].median()
    vols = []
    for _ in range(boot):
        zz = Z.iloc[rng.integers(0, len(Z), len(Z))]
        ss = S.iloc[rng.integers(0, len(S), len(S))]
        vols.append((zz.v.sum() - np.median(ss) * zz.a.sum()) / 1e6)
    lo_, hi_ = np.percentile(vols, [5, 95])
    area = float(px[dz].sum() / 1e6)
    st_spread = float(1.4826 * np.median(np.abs(d[st] - np.median(d[st]))))
    res = {"rid": rid, "srtm_flat": fs, "glo_flat": fg, "zone_km2": round(area, 2),
           "zone_band_m": [round(float(lowest), 1), round(float(top), 1)],
           "stable_px": int(st.sum()), "stable_bias_m": round(float(np.median(d[st])), 2), "stable_spread_m": round(st_spread, 2),
           "deposit_m": round(float(np.sum(dc[dz] * px[dz]) / px[dz].sum()), 3),
           "zone_vol_mcm": round(vol, 1), "ci90": [round(lo_, 1), round(hi_, 1)],
           "rate_mcm_yr": round(vol / YEARS, 2), "rate_ci90": [round(lo_ / YEARS, 2), round(hi_ / YEARS, 2)]}
    # deposit by height band (silt should sit low and upstream; erosion/bias would not follow that)
    hb = np.linspace(lowest, top, 5)
    res["deposit_by_height"] = [round(float(np.mean(dc[dz & (mz >= a) & (mz < c)])), 2) if (dz & (mz >= a) & (mz < c)).sum() > 30 else None
                                for a, c in zip(hb[:-1], hb[1:])]
    print(res, flush=True)
    return res


if __name__ == "__main__":
    import json
    out = []
    for rid in sys.argv[1:]:
        try:
            r = run(rid)
            if r: out.append(r)
        except Exception as e:  # noqa: BLE001
            print(rid, "failed:", type(e).__name__, str(e)[:200], flush=True)
    Path(Path(__file__).parent / "dem_diff.json").write_text(json.dumps(out, indent=1))
