"""Land heights around a reservoir from open terrain tiles (Mapterhorn, Copernicus GLO-30 based).

Tiles are Terrarium-encoded WebP (h = R*256 + G + B/256 - 32768, metres above the EGM2008 geoid), 512 px,
web-mercator, zoom 0-12. Tiles are cached under data/raw/tiles/ so each is fetched once.
"""
from __future__ import annotations

import io
import math

import numpy as np
import requests

from .config import RAW_DIR, USER_AGENT
from .map3d import TERRAIN

TILE = 512
MAX_Z = 12
CACHE = RAW_DIR / "tiles" / "mapterhorn"


def _tile(z: int, x: int, y: int) -> np.ndarray | None:
    from PIL import Image
    p = CACHE / str(z) / str(x) / f"{y}.webp"
    if not p.exists():
        r = requests.get(TERRAIN.format(z=z, x=x, y=y), headers={"User-Agent": USER_AGENT}, timeout=30)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(r.content)
    a = np.asarray(Image.open(io.BytesIO(p.read_bytes())).convert("RGB"), dtype=np.float64)
    return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768


def _px(lon: np.ndarray, lat: np.ndarray, z: int) -> tuple[np.ndarray, np.ndarray]:
    n = TILE * 2 ** z
    x = (lon + 180) / 360 * n
    s = np.sin(np.radians(lat))
    y = (0.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x - 0.5, y - 0.5                       # pixel centres


def heights(lon: np.ndarray, lat: np.ndarray, cell_m: float) -> np.ndarray:
    """Bilinear terrain height (m above sea level) at each lon/lat; zoom matched to the cell size."""
    lat_c = float(np.nanmean(lat))
    z = MAX_Z
    while z > 6 and 40_075_016 * math.cos(math.radians(lat_c)) / (TILE * 2 ** (z - 1)) <= cell_m / 2:
        z -= 1                                     # coarser zoom while its pixels are still under half a cell
    px, py = _px(np.asarray(lon, float), np.asarray(lat, float), z)
    x0, y0 = np.floor(px).astype(int), np.floor(py).astype(int)
    tx0, tx1 = int(x0.min() // TILE), int((x0.max() + 1) // TILE)
    ty0, ty1 = int(y0.min() // TILE), int((y0.max() + 1) // TILE)
    W, H = (tx1 - tx0 + 1) * TILE, (ty1 - ty0 + 1) * TILE
    mosaic = np.full((H, W), np.nan)
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            t = _tile(z, tx, ty)
            if t is not None:
                mosaic[(ty - ty0) * TILE:(ty - ty0 + 1) * TILE, (tx - tx0) * TILE:(tx - tx0 + 1) * TILE] = t
    fx, fy = px - tx0 * TILE, py - ty0 * TILE
    ix, iy = np.clip(np.floor(fx).astype(int), 0, W - 2), np.clip(np.floor(fy).astype(int), 0, H - 2)
    wx, wy = fx - ix, fy - iy
    return ((mosaic[iy, ix] * (1 - wx) + mosaic[iy, ix + 1] * wx) * (1 - wy)
            + (mosaic[iy + 1, ix] * (1 - wx) + mosaic[iy + 1, ix + 1] * wx) * wy)
