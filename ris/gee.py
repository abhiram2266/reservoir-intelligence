"""Google Earth Engine connection and small helpers shared by the satellite modules."""
from __future__ import annotations

import json
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Iterable

import ee
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry

from .config import GEE_PROJECT, GEE_SERVICE_ACCOUNT_JSON

_initialised = False
log = logging.getLogger("ris.gee")


class GEENotReady(RuntimeError):
    pass


REQUEST_DEADLINE_MS = 15 * 60 * 1000


def _initialize_retry(fn: Callable[[], Any], tries: int = 5) -> None:
    """Login can fail on one dropped connection (token refresh); try again a few times before giving up."""
    import time
    for attempt in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            transient = any(k in str(e) for k in ("Connection aborted", "RemoteDisconnected", "timed out",
                                                   "Max retries", "SSL", "temporarily"))
            if not transient or attempt == tries - 1:
                raise
            time.sleep(5 * (attempt + 1))


def init() -> None:
    """Connect to Earth Engine (personal login locally, service account when hosted)."""
    global _initialised
    if _initialised:
        return
    try:
        if GEE_SERVICE_ACCOUNT_JSON:
            raw = GEE_SERVICE_ACCOUNT_JSON
            key = json.loads(raw) if raw.strip().startswith("{") else json.load(open(raw, encoding="utf-8"))
            creds = ee.ServiceAccountCredentials(key["client_email"], key_data=json.dumps(key))
            ee.Initialize(creds, project=GEE_PROJECT or key.get("project_id"))
        else:
            if not GEE_PROJECT:
                raise GEENotReady("GEE_PROJECT is not set in .env (see README, step 2).")
            _initialize_retry(lambda: ee.Initialize(project=GEE_PROJECT))
    except GEENotReady:
        raise
    except Exception as exc:  # noqa: BLE001 - surface a friendly message
        raise GEENotReady(
            f"Could not connect to Google Earth Engine: {exc}. "
            "Run `earthengine authenticate` once and set GEE_PROJECT in .env (see README)."
        ) from exc
    # a request that hangs (seen once: >2 h with no answer) should fail and be retried, not block a run
    ee.data.setDeadline(REQUEST_DEADLINE_MS)
    _retry_everywhere()
    _initialised = True


_ORIGINAL_GETINFO = None


def _retry_everywhere() -> None:
    """Make every .getInfo() back off and retry on Earth Engine's 'too busy' errors (several jobs share one
    quota; one 'Too many concurrent aggregations' used to fail a whole step)."""
    global _ORIGINAL_GETINFO
    if _ORIGINAL_GETINFO is not None:
        return
    _ORIGINAL_GETINFO = ee.ComputedObject.getInfo

    def getInfo(self, *a, **k):  # noqa: N802 - same name as the method it wraps
        return call_retry(lambda: _ORIGINAL_GETINFO(self, *a, **k))
    ee.ComputedObject.getInfo = getInfo


def is_ready() -> bool:
    try:
        init()
        return True
    except GEENotReady:
        return False


def to_ee(geom: BaseGeometry) -> ee.Geometry:
    return ee.Geometry(mapping(geom), proj="EPSG:4326", geodesic=False)


def area_km2(geom: BaseGeometry) -> float:
    """Approximate geodesic area of a lon/lat shapely geometry in km² (good to ~1%)."""
    lat = geom.centroid.y
    return geom.area * (111.32 ** 2) * math.cos(math.radians(lat))


def analysis_scale(region_km2: float, base: float = 30.0, max_pixels: float = 1.5e6) -> float:
    """Pixel size (m) that keeps per-image work bounded for very large reservoirs."""
    px = region_km2 * 1e6 / base ** 2
    return base if px <= max_pixels else round(base * math.sqrt(px / max_pixels))


# Busy errors come in waves when several batch jobs share the restricted noncommercial quota;
# 12 tries with waits capped at 3 min ride out ~25 min of congestion before a step fails.
TRIES = int(os.environ.get("RIS_EE_TRIES", "12"))
_RETRYABLE = ("too many concurrent", "rate limit", "quota", "timed out", "internal error", "service unavailable",
              "too many requests", "capacity exceeded", "deadline exceeded", "429", "503")


def getinfo_retry(obj: Any, tries: int = TRIES, split_timeouts: bool = False) -> Any:
    """getInfo with exponential back-off for Earth Engine's temporary 'too busy' errors.
    `obj` may also be a zero-argument callable (e.g. a computePixels request).
    split_timeouts: raise "timed out" at once, for callers that ask again in smaller pieces."""
    if callable(obj) and not hasattr(obj, "getInfo"):
        return call_retry(obj, tries)
    raw = _ORIGINAL_GETINFO or type(obj).getInfo              # the unwrapped call: no retries inside retries
    return call_retry(lambda: raw(obj), tries, split_timeouts)


def call_retry(fn: Callable[[], Any], tries: int = TRIES, split_timeouts: bool = False) -> Any:
    import random
    import time
    for attempt in range(tries):
        try:
            return fn()
        except (ee.EEException, ConnectionError, TimeoutError) as e:
            if split_timeouts and "timed out" in str(e).lower():
                raise
            # dropped connections (e.g. SSL EOF) are always worth another try
            if attempt == tries - 1 or (isinstance(e, ee.EEException)
                                        and not any(k in str(e).lower() for k in _RETRYABLE)):
                raise
            time.sleep(min(180, 2 ** attempt * 4) + random.random() * 3)


def getinfo_parallel(fn: Callable[[Any], Any], items: Iterable[Any], workers: int = 3) -> list[Any]:
    """Run fn(item).getInfo() in a few parallel threads, retrying when Earth Engine is busy.
    Kept low: each request already runs many aggregations server-side."""
    items = list(items)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda it: getinfo_retry(fn(it)), items))


def tile_url(image: ee.Image, vis: dict[str, Any]) -> str:
    """XYZ tile URL for showing an Earth Engine image on a web map (valid for a few hours)."""
    return image.getMapId(vis)["tile_fetcher"].url_format


def env_ok() -> dict[str, bool]:
    return {"GEE_PROJECT": bool(GEE_PROJECT or GEE_SERVICE_ACCOUNT_JSON),
            "credentials_file": os.path.exists(os.path.expanduser("~/.config/earthengine/credentials"))}


def split_tile(fetch: Callable[..., Any], r0: int, c0: int, th: int, tw: int, limit: dict) -> list[tuple]:
    """[(row, column, pixels)] for one tile. Earth Engine stops a request after a few minutes and the same tile would time out
    again, so it is cut in four and the smaller size is remembered in `limit`. Same pixel grid, same values."""
    if max(th, tw) > limit["px"]:
        a, b = (th + 1) // 2, (tw + 1) // 2
        parts = [(r0, c0, a, b), (r0, c0 + b, a, tw - b), (r0 + a, c0, th - a, b), (r0 + a, c0 + b, th - a, tw - b)]
        return [x for q in parts if q[2] > 0 and q[3] > 0 for x in split_tile(fetch, *q, limit)]
    try:
        return [(r0, c0, fetch(r0, c0, th, tw))]
    except (ee.EEException, TimeoutError) as e:
        if max(th, tw) <= 16 or "timed out" not in str(e).lower():
            raise
        limit["px"] = min(limit["px"], (max(th, tw) + 1) // 2)
    return split_tile(fetch, r0, c0, th, tw, limit)


def download_int16(img: ee.Image, bbox: list[float], step_m: float = 30.0, max_pixels: float = 3e6,
                   tile_px: int = 1024) -> dict:
    """Download an int16 image over a lon/lat box as numpy arrays, in tiles (Earth Engine caps one request
    at ~48 MB). The grid is coarsened above max_pixels. Missing tiles stay at -32768."""
    import numpy as np
    from concurrent.futures import ThreadPoolExecutor
    minx, miny, maxx, maxy = bbox
    step = step_m / 111_320
    npx = ((maxx - minx) / step) * ((maxy - miny) / step)
    if npx > max_pixels:
        step *= math.sqrt(npx / max_pixels)
    w, h = int((maxx - minx) / step) + 1, int((maxy - miny) / step) + 1
    bands = img.bandNames().getInfo()
    out = {b: np.full((h, w), -32768, np.int16) for b in bands}

    def fetch(r0, c0, th, tw):
        return call_retry(lambda: ee.data.computePixels({
            "expression": img, "fileFormat": "NUMPY_NDARRAY",
            "grid": {"dimensions": {"width": tw, "height": th}, "crsCode": "EPSG:4326",
                     "affineTransform": {"scaleX": step, "shearX": 0, "translateX": minx + c0 * step,
                                         "shearY": 0, "scaleY": -step, "translateY": maxy - r0 * step}}}), split_timeouts=True)

    jobs = [(r, c, min(tile_px, h - r), min(tile_px, w - c)) for r in range(0, h, tile_px) for c in range(0, w, tile_px)]
    limit, done = {"px": tile_px}, [0]

    def one(job):
        got = split_tile(fetch, *job, limit)
        done[0] += 1
        log.info("tile %d/%d (pieces of %d px)", done[0], len(jobs), limit["px"])
        return got
    with ThreadPoolExecutor(2) as ex:
        for pieces in ex.map(one, jobs):
            for r0, c0, arr in pieces:
                for b in bands:
                    a = np.asarray(arr[b])
                    out[b][r0:r0 + a.shape[0], c0:c0 + a.shape[1]] = a
    return out | {"step": step, "bbox": [minx, miny, maxx, maxy]}
