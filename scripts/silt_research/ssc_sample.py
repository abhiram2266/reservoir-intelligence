"""Sample Landsat surface reflectance where the main river enters the lake (Planetary Computer, no Earth Engine).

For each clear-enough Landsat 5/7/8/9 scene: median reflectance of clear water pixels within RADIUS_M of the inlet
that lie inside the lake's depth-map footprint (fallback: QA water bit). Output: one row per scene with the six
bands in the training data's units (Collection-2 scaled reflectance x 10000), sensor, date and pixel count.
"""
import json
import sys
import time
import urllib.parse
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import rasterio
import rasterio.errors
from rasterio.windows import from_bounds
from rasterio.warp import transform as wtransform

ROOT = Path(r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence")
sys.path.insert(0, str(ROOT))
from ris import depthmap, store  # noqa: E402
from ris.config import USER_AGENT  # noqa: E402

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
TOKEN = "https://planetarycomputer.microsoft.com/api/sas/v1/token/landsat-c2-l2"
RADIUS_M = 1500
BANDS = {"blue": "blue", "green": "green", "red": "red", "nir": "nir08", "swir1": "swir16", "swir2": "swir22"}
H = {"User-Agent": USER_AGENT}
_tok = {"t": None, "until": 0}


def token():
    if time.time() > _tok["until"]:
        j = requests.get(TOKEN, headers=H, timeout=60).json()
        _tok["t"], _tok["until"] = j["token"], time.time() + 600
    return _tok["t"]


def items(lon, lat, start="1984-01-01", end="2026-12-31"):
    d = 0.02
    body = {"collections": ["landsat-c2-l2"], "bbox": [lon - d, lat - d, lon + d, lat + d],
            "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": 500,
            "query": {"eo:cloud_cover": {"lt": 70}, "platform": {"in": ["landsat-5", "landsat-7", "landsat-8", "landsat-9"]}}}
    out, url = [], STAC
    while url:
        for k in range(6):
            try:
                r = requests.post(url, json=body, headers=H, timeout=180)
                r.raise_for_status()
                j = r.json()
                break
            except (requests.RequestException, ValueError):
                if k == 5:
                    raise
                time.sleep(20 * (k + 1))
        out += j["features"]
        nxt = [l for l in j.get("links", []) if l.get("rel") == "next"]
        if not nxt:
            break
        body = nxt[0].get("body", body)
        url = nxt[0]["href"]
    return out


def read(href, bounds_ll):
    try:
        return _read(href, bounds_ll)
    except rasterio.errors.RasterioIOError as e:
        if "403" not in str(e):
            raise
        _tok["until"] = 0          # token expired: get a new one and try once more
        return _read(href, bounds_ll)


def _read(href, bounds_ll):
    with rasterio.open(f"{href}?{token()}") as src:
        xs, ys = wtransform("EPSG:4326", src.crs, [bounds_ll[0], bounds_ll[2]], [bounds_ll[1], bounds_ll[3]])
        w = from_bounds(min(xs), min(ys), max(xs), max(ys), src.transform)
        a = src.read(1, window=w, boundless=True, fill_value=0)
        tr = src.window_transform(w)
        return a, tr, src.crs


def lake_mask(rid, tr, crs, shape):
    g = depthmap.load(rid)
    rows, cols = np.mgrid[0:shape[0], 0:shape[1]]
    x, y = rasterio.transform.xy(tr, rows.ravel(), cols.ravel())
    lon, lat = wtransform(crs, "EPSG:4326", x, y)
    lon, lat = np.array(lon), np.array(lat)
    d = g["depth"]
    r = ((g["bbox"][3] - lat) / g["step"]).astype(int)
    c = ((lon - g["bbox"][0]) / g["step"]).astype(int)
    ok = (r >= 0) & (c >= 0) & (r < d.shape[0]) & (c < d.shape[1])
    m = np.zeros(lon.size, bool)
    m[ok] = ~np.isnan(d[r[ok], c[ok]])
    return m.reshape(shape), lon.reshape(shape), lat.reshape(shape)


def sample(rid, lon, lat, start="1984-01-01", end="2026-12-31", log=print):
    dlat = RADIUS_M / 110540
    dlon = RADIUS_M / (111320 * np.cos(np.radians(lat)))
    bounds = (lon - dlon, lat - dlat, lon + dlon, lat + dlat)
    its = items(lon, lat, start, end)
    log(f"{rid}: {len(its)} Landsat scenes")
    rows, lake = [], None
    for k, it in enumerate(its):
        try:
            qa, tr, crs = read(it["assets"]["qa_pixel"]["href"], bounds)
            if lake is None or lake[1].shape != qa.shape:
                lm, plon, plat = lake_mask(rid, tr, crs, qa.shape)
                dist = np.hypot((plon - lon) * 111320 * np.cos(np.radians(lat)), (plat - lat) * 110540)
                lake = (lm & (dist <= RADIUS_M), dist <= RADIUS_M)
            fill = (qa & 1) > 0
            cloud = (qa & (1 << 3)) > 0
            shadow = (qa & (1 << 4)) > 0
            cirrus = (qa & (1 << 2)) > 0
            water_bit = (qa & (1 << 7)) > 0
            near = lake[1]
            bad_share = (cloud | shadow | cirrus | fill)[near].mean()
            # clear water near the inlet: the river just above the lake and the lake head (where the plume enters)
            good = near & ~(cloud | shadow | cirrus | fill) & (water_bit | lake[0])
            # drop the edge pixels of narrow channels (mixed with bank): keep pixels whose 4 neighbours are water too
            w = water_bit | lake[0]
            core = w & np.roll(w, 1, 0) & np.roll(w, -1, 0) & np.roll(w, 1, 1) & np.roll(w, -1, 1)
            good &= core
            if good.sum() < 15 or bad_share > 0.3:
                continue
            vals = {}
            for b, a in BANDS.items():
                arr, _, _ = read(it["assets"][a]["href"], bounds)
                v = arr[good].astype(float)
                v = v[v > 0]
                vals[b] = float(np.median(v) * 0.0000275 - 0.2) * 10000 if len(v) else np.nan
            if np.isnan(list(vals.values())).any():
                continue
            rows.append({"date": it["properties"]["datetime"][:10], "sat": it["properties"]["platform"],
                         "n_px": int(good.sum()), "bad_share": round(float(bad_share), 3), **vals})
        except Exception as e:  # noqa: BLE001
            log(f"  {it['id']}: {type(e).__name__} {str(e)[:80]}")
        if k % 50 == 0:
            log(f"  {k}/{len(its)} scenes, {len(rows)} usable")
    return pd.DataFrame(rows)


if __name__ == "__main__":
    out_dir = Path(sys.argv[1])
    for rid in sys.argv[2:]:
        rv = store.read_json(rid, "rivers") or []
        cells = (store.read_json(rid, "inflow") or {}).get("cells") or []
        if rv:
            lon, lat = rv[0]["inlet"]
        elif cells:
            lon, lat = cells[0]["inlet_lon"], cells[0]["inlet_lat"]
        else:
            print(rid, "no inlet")
            continue
        df = sample(rid, lon, lat)
        df.to_csv(out_dir / f"{rid}_refl.csv", index=False)
        print(rid, "usable scenes", len(df))
