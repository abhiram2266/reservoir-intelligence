"""Catchment from the local SRTM height map (1 arc-second tiles in data/raw/srtm_skadi), for lakes whose
HydroBASINS level-12 catchment is far off: small lakes, where one level-12 piece (often 100-200 km2) is bigger
than the whole true catchment, and lakes whose outline touches a bigger river next door.

Method (no extra library): read the height map around the lake at ~90 m, flood it from the window's edges with
a priority queue (Barnes et al. 2014, "Priority-Flood"), remembering for each cell the neighbour it was reached
from. That neighbour is where its water flows. Processing cells in flood order, a cell drains into the lake if
it is a lake cell or its downstream cell drains into the lake. Whole-lake rule: everything draining into any
part of the full-level lake counts. If the catchment touches the window edge, the window is made bigger.

    catchment(lake, ref_km2) -> {"geojson", "area_km2", "meta"} | None
"""
from __future__ import annotations

import heapq
import math
from pathlib import Path

import numpy as np

DEM_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "srtm_skadi"
STEP = 3                 # 1 arc-second tiles read every 3rd cell: ~90 m
N1 = 3601                # cells per 1-degree tile side
MAX_CELLS = 3_000_000    # bigger windows take too long in plain Python: those lakes keep the HydroBASINS catchment


SKADI = "https://elevation-tiles-prod.s3.amazonaws.com/skadi"   # AWS open terrain tiles (same source as before)


def _tile(lat: int, lon: int) -> np.ndarray | None:
    name = f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}"
    p = DEM_DIR / f"{name}.hgt"
    if not p.exists() and not (DEM_DIR / f"{name}.none").exists():
        import gzip
        import requests
        from .config import USER_AGENT
        try:
            r = requests.get(f"{SKADI}/{name[:3]}/{name}.hgt.gz", timeout=300, headers={"User-Agent": USER_AGENT})
            if r.status_code in (403, 404):                   # sea-only tile: remember, don't ask again
                (DEM_DIR / f"{name}.none").write_text("")
                return None
            r.raise_for_status()
            b = gzip.decompress(r.content)
            if len(b) != N1 * N1 * 2:
                return None
            DEM_DIR.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b)
        except Exception:  # noqa: BLE001  (offline: no terrain catchment this time)
            return None
    if not p.exists():
        return None
    return np.fromfile(p, ">i2").reshape(N1, N1)[::STEP, ::STEP][:-1, :-1]   # drop the shared last row/col


def _mosaic(w: float, s: float, e: float, n: float):
    """Height grid (float, NaN where missing) for the box, top-left origin, ~90 m cells."""
    k = (N1 - 1) // STEP                      # cells per degree
    lats, lons = range(math.floor(s), math.floor(n) + 1), range(math.floor(w), math.floor(e) + 1)
    big = np.full((len(lats) * k, len(lons) * k), np.nan, np.float32)
    have = 0
    for i, la in enumerate(reversed(list(lats))):
        for j, lo in enumerate(lons):
            t = _tile(la, lo)
            if t is not None:
                have += 1
                t = t.astype(np.float32); t[t < -1000] = np.nan
                big[i * k:(i + 1) * k, j * k:(j + 1) * k] = t
    top, left = max(lats) + 1, min(lons)
    r0, r1 = int((top - n) * k), int(math.ceil((top - s) * k))
    c0, c1 = int((w - left) * k), int(math.ceil((e - left) * k))
    return big[r0:r1, c0:c1], (left + c0 / k, top - r0 / k, 1 / k), have


def _flood(z: np.ndarray, lake: np.ndarray) -> np.ndarray:
    """Cells draining into the lake (bool), by Priority-Flood from the edges with parent tracking."""
    h, w = z.shape
    z = np.where(np.isnan(z), np.nanmin(z) if np.isfinite(z).any() else 0, z)
    flat = z.ravel(); lk = lake.ravel()
    done = np.zeros(h * w, bool); into = np.zeros(h * w, bool)
    pq = []
    for r in range(h):
        for c in (0, w - 1):
            i = r * w + c
            if not done[i]:
                done[i] = True; into[i] = lk[i]; heapq.heappush(pq, (flat[i], i))
    for c in range(w):
        for r in (0, h - 1):
            i = r * w + c
            if not done[i]:
                done[i] = True; into[i] = lk[i]; heapq.heappush(pq, (flat[i], i))
    nb = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    while pq:
        lev, i = heapq.heappop(pq)
        r, c = divmod(i, w)
        for dr, dc in nb:
            rr, cc = r + dr, c + dc
            if 0 <= rr < h and 0 <= cc < w:
                j = rr * w + cc
                if not done[j]:
                    done[j] = True
                    into[j] = lk[j] or into[i]          # j's water flows to i
                    heapq.heappush(pq, (max(flat[j], lev), j))
    return into.reshape(h, w)


def catchment(lake, ref_km2: float | None = None, max_tries: int = 4) -> dict | None:
    """lake: shapely polygon (lon/lat) at full level. ref_km2 only sizes the first window."""
    from rasterio import features
    from rasterio.transform import from_origin
    from shapely.geometry import mapping, shape
    from shapely.ops import unary_union
    lat = lake.centroid.y
    kx = 111.32 * math.cos(math.radians(lat))
    w0, s0, e0, n0 = lake.bounds
    m_km = max(8.0, 1.6 * math.sqrt(ref_km2 or 100))
    for _ in range(max_tries):
        w, s, e, n = w0 - m_km / kx, s0 - m_km / 110.57, e0 + m_km / kx, n0 + m_km / 110.57
        if (e - w) * (n - s) * ((N1 - 1) // STEP) ** 2 > MAX_CELLS:
            return None
        z, (x0, y0, d), have = _mosaic(w, s, e, n)
        if not have or np.isnan(z).mean() > 0.2:
            return None
        tr = from_origin(x0, y0, d, d)
        lk = features.rasterize([(mapping(lake), 1)], out_shape=z.shape, transform=tr, all_touched=True).astype(bool)
        into = _flood(z, lk)
        edge = into[0].any() or into[-1].any() or into[:, 0].any() or into[:, -1].any()
        if not edge:
            break
        m_km *= 2.2
    else:
        return None
    polys = [shape(g) for g, v in features.shapes(into.astype(np.uint8), mask=into, transform=tr) if v == 1]
    shp = unary_union(polys).buffer(0)
    if shp.geom_type == "MultiPolygon":                    # keep the part holding the lake; drop specks
        shp = max(shp.geoms, key=lambda g: g.intersection(lake).area or g.area * 1e-9)
    shp = shp.buffer(0.0005).buffer(-0.0005).simplify(0.002, preserve_topology=True)
    km2 = shp.area * kx * 110.57
    return {"geojson": mapping(shp), "area_km2": round(km2, 1),
            "meta": {"source": "SRTM 1 arc-second (read at ~90 m), Priority-Flood flow tracing, whole-lake rule (ris.dem_catch)",
                     "window_margin_km": round(m_km, 1), "lake_km2": round(lake.area * kx * 110.57, 2),
                     "up_area_km2": round(km2, 1), "found_area_km2": round(km2, 1)}}
