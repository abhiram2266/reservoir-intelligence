"""One day's Sentinel-2 or Landsat image from Microsoft Planetary Computer (free, no account), read straight
from the cloud-optimised files: true-colour photo and water outline, with no Earth Engine.

The water test is the same as ris.water.water_test ("otsu_m_dark"): MNDWI above the image's own Otsu
threshold (kept within +-0.3 of zero), or near-black clear water (NDWI > 0.2 and NIR < 0.03), inside the
possible-water zone (data/results/<rid>/zone.json). Pixels hidden by cloud, cloud shadow or outside the
satellite's swath are NOT filled in: the outline shows only water seen that day, and what was hidden is
returned separately so the map can mark it.
"""
from __future__ import annotations

import math
import time

import numpy as np
import requests

from .config import USER_AGENT

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/token/"
H = {"User-Agent": USER_AGENT}
PHOTO_PAD_M = 3000
DARK_NDWI, DARK_NIR = 0.2, 0.03
OTSU_LIMIT, OTSU_RING_M = 0.3, 1000
_tok: dict = {}

S2 = {"coll": "sentinel-2-l2a", "blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "swir1": "B11", "qa": "SCL"}
LS = {"coll": "landsat-c2-l2", "blue": "blue", "green": "green", "red": "red", "nir": "nir08", "swir1": "swir16",
      "qa": "qa_pixel"}
PLATFORM = {"L8": "landsat-8", "L9": "landsat-9", "L7": "landsat-7", "L5": "landsat-5"}


def _token(coll: str) -> str:
    t = _tok.get(coll)
    if t is None or time.time() > t[1]:
        for k in range(5):
            try:
                r = requests.get(SAS + coll, headers=H, timeout=60)
                r.raise_for_status()
                _tok[coll] = (r.json()["token"], time.time() + 600)
                break
            except (requests.RequestException, ValueError, KeyError):
                if k == 4:
                    raise
                time.sleep(5 * (k + 1))
    return _tok[coll][0]


def items(sensor: str, bbox: list[float], day: str) -> list[dict]:
    cfg = S2 if sensor == "S2" else LS
    body = {"collections": [cfg["coll"]], "bbox": bbox, "datetime": f"{day}T00:00:00Z/{day}T23:59:59Z", "limit": 100}
    if sensor in PLATFORM:
        body["query"] = {"platform": {"eq": PLATFORM[sensor]}}
    for k in range(5):
        try:
            r = requests.post(STAC, json=body, headers=H, timeout=120)
            r.raise_for_status()
            return r.json()["features"]
        except (requests.RequestException, ValueError):
            if k == 4:
                raise
            time.sleep(10 * (k + 1))
    return []


def utm_crs(lon: float, lat: float) -> str:
    return f"EPSG:{(32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1}"


def grid(bounds_ll: list[float], res_m: float):
    """UTM grid covering [w, s, e, n]: (crs, transform, width, height)."""
    from rasterio.transform import from_origin
    from rasterio.warp import transform as wt
    w, s, e, n = bounds_ll
    crs = utm_crs((w + e) / 2, (s + n) / 2)
    xs, ys = wt("EPSG:4326", crs, [w, e, w, e], [s, s, n, n])
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    width, height = int(math.ceil((x1 - x0) / res_m)), int(math.ceil((y1 - y0) / res_m))
    return crs, from_origin(x0, y1, res_m, res_m), width, height


def _read(href: str, coll: str, crs, transform, width, height, nearest: bool) -> np.ndarray:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    for k in range(4):
        try:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="5"):
                with rasterio.open(f"{href}?{_token(coll)}") as src, WarpedVRT(
                        src, crs=crs, transform=transform, width=width, height=height, src_nodata=0, nodata=0,
                        resampling=Resampling.nearest if nearest else Resampling.bilinear) as v:
                    return v.read(1)
        except rasterio.errors.RasterioIOError as e:
            if "403" in str(e):
                _tok.pop(coll, None)
            if k == 3:
                raise
            time.sleep(5 * (k + 1))
    raise RuntimeError("unreachable")


def bands(sensor: str, bounds_ll: list[float], day: str, res_m: float):
    """Reflectance bands blue, green, red, nir, swir1 and masks valid / clear on one UTM grid.
    Several scenes of the same pass are stitched (first one wins where both have data)."""
    cfg = S2 if sensor == "S2" else LS
    its = items(sensor, bounds_ll, day)
    if not its:
        raise LookupError(f"no {sensor} image on {day} in Planetary Computer")
    crs, tr, W, Hh = grid(bounds_ll, res_m)
    out = {b: np.zeros((Hh, W), np.float32) for b in ("blue", "green", "red", "nir", "swir1")}
    valid = np.zeros((Hh, W), bool)
    clear = np.zeros((Hh, W), bool)
    for it in sorted(its, key=lambda i: i["properties"].get("eo:cloud_cover", 100)):
        a = it["assets"]
        qa = _read(a[cfg["qa"]]["href"], cfg["coll"], crs, tr, W, Hh, nearest=True)
        if sensor == "S2":
            got = qa > 0
            ok = got & ~np.isin(qa, [1, 3, 8, 9, 10])          # saturated, cloud shadow, cloud, cirrus
            base = str(it["properties"].get("s2:processing_baseline", "00.00"))
            off = 1000.0 if base >= "04.00" else 0.0          # baseline 04.00+ adds 1000 to every value
            scale = lambda x: (x.astype(np.float32) - off) / 10000.0  # noqa: E731
        else:
            got = (qa & 1) == 0
            got &= qa > 0
            ok = got & ((qa & (1 << 1 | 1 << 2 | 1 << 3 | 1 << 4 | 1 << 5)) == 0)
            scale = lambda x: x.astype(np.float32) * 0.0000275 - 0.2  # noqa: E731
        new = got & ~valid
        if not new.any():
            continue
        for b in out:
            x = _read(a[cfg[b]]["href"], cfg["coll"], crs, tr, W, Hh, nearest=False)
            out[b][new] = scale(x)[new]
        valid |= new
        clear |= new & ok
    return out, valid, clear, (crs, tr, W, Hh)


def photo_png(sensor: str, bounds_ll: list[float], day: str, path, max_px: int = 2048) -> dict:
    """True-colour PNG (reflectance 0-0.25, gamma 1.2; transparent where the satellite saw nothing).
    Returns {"corners": [[lon, lat] x4: top-left, top-right, bottom-right, bottom-left], "size"}."""
    from PIL import Image
    from rasterio.warp import transform as wt
    w, s, e, n = bounds_ll
    span = max((e - w) * 111_320 * math.cos(math.radians((s + n) / 2)), (n - s) * 110_570)
    res_m = max(10.0 if sensor == "S2" else 30.0, span / max_px)
    b, valid, _, (crs, tr, W, Hh) = bands(sensor, bounds_ll, day, res_m)
    rgb = np.stack([b["red"], b["green"], b["blue"]], -1)
    rgb = np.clip(rgb / 0.25, 0, 1) ** (1 / 1.2)
    a = np.dstack([(rgb * 255).astype(np.uint8), np.where(valid, 255, 0).astype(np.uint8)])
    Image.fromarray(a, "RGBA").save(path, optimize=True)
    x0, y1 = tr.c, tr.f
    x1, y0 = x0 + W * tr.a, y1 + Hh * tr.e
    lons, lats = wt(crs, "EPSG:4326", [x0, x1, x1, x0], [y1, y1, y0, y0])
    return {"corners": [[lo, la] for lo, la in zip(lons, lats)], "size": [W, Hh], "res_m": res_m}


def _otsu(x: np.ndarray) -> float:
    h, edges = np.histogram(x, bins=255, range=(-1, 1.55))
    mids = (edges[:-1] + edges[1:]) / 2
    tot, mean = h.sum(), (h * mids).sum() / max(h.sum(), 1)
    best, t = -1.0, 0.0
    cn = cm = 0.0
    for i in range(len(h) - 1):
        cn += h[i]
        cm += h[i] * mids[i]
        if cn == 0 or cn == tot:
            continue
        am, bm = cm / cn, (tot * mean - cm) / (tot - cn)
        v = cn * (am - mean) ** 2 + (tot - cn) * (bm - mean) ** 2
        if v > best:
            best, t = v, mids[i]
    return float(t)


def recent_days(sensor: str, bbox: list[float], days_back: int = 90, max_cloud: float = 30) -> list[str]:
    """Days with an image over the box in the last days_back days, newest first, scene cloud <= max_cloud %."""
    from datetime import date, timedelta
    cfg = S2 if sensor == "S2" else LS
    end = date.today(); start = end - timedelta(days=days_back)
    body = {"collections": [cfg["coll"]], "bbox": bbox, "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": 200,
            "query": {"eo:cloud_cover": {"lte": max_cloud}, **({"platform": {"eq": PLATFORM[sensor]}} if sensor in PLATFORM else {})}}
    r = requests.post(STAC, json=body, headers=H, timeout=120)
    r.raise_for_status()
    return sorted({f["properties"]["datetime"][:10] for f in r.json()["features"]}, reverse=True)


def water_outline(sensor: str, zone_ll, day: str, res_m: float) -> dict:
    """Water seen on one day inside the zone: {"water": shapely (lon/lat), "hidden": shapely, "seen_km2",
    "hidden_km2", "threshold"}."""
    from rasterio import features
    from scipy import ndimage
    from shapely.geometry import shape
    from shapely.ops import transform as stransform, unary_union
    from pyproj import Transformer
    w, s, e, n = zone_ll.bounds
    pad = OTSU_RING_M / 111_000 * 1.5
    b, valid, clear, (crs, tr, W, Hh) = bands(sensor, [w - pad, s - pad, e + pad, n + pad], day, res_m)
    to_utm = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    zone = features.rasterize([stransform(to_utm, zone_ll)], out_shape=(Hh, W), transform=tr, fill=0, default_value=1).astype(bool)
    ring = ndimage.binary_dilation(zone, iterations=max(1, int(OTSU_RING_M / res_m)))
    with np.errstate(invalid="ignore", divide="ignore"):
        mndwi = (b["green"] - b["swir1"]) / (b["green"] + b["swir1"])
        ndwi = (b["green"] - b["nir"]) / (b["green"] + b["nir"])
    sample = mndwi[ring & clear & np.isfinite(mndwi)]
    t = float(np.clip(_otsu(sample), -OTSU_LIMIT, OTSU_LIMIT)) if sample.size > 100 else 0.0
    water = ((mndwi > t) | ((ndwi > DARK_NDWI) & (b["nir"] < DARK_NIR))) & clear & zone
    hidden = zone & ~clear
    to_ll = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform

    def vec(mask):
        if not mask.any():
            return None
        polys = [shape(g) for g, v in features.shapes(mask.astype(np.uint8), mask=mask, transform=tr, connectivity=8) if v == 1]
        return stransform(to_ll, unary_union(polys).buffer(0))
    px_km2 = res_m * res_m / 1e6
    return {"water": vec(water), "hidden": vec(hidden), "seen_km2": float(water.sum() * px_km2),
            "hidden_km2": float(hidden.sum() * px_km2), "zone_km2": float(zone.sum() * px_km2), "threshold": t}
