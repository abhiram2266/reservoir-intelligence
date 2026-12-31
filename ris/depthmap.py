"""Depth (bathymetry) map of a whole reservoir, for any reservoir with satellite water areas and levels.

Two parts, always labelled separately:

* Measured - the drawdown zone (pixels that are sometimes wet, sometimes dry). Bed height comes from
  bedmap: a pixel wet in f % of images lies at the level exceeded f % of the time.
* Modelled - the part that is always under water, which no optical satellite sees. Two facts are
  combined (the idea behind 3D-LAKES' 3D maps and earlier distance-to-shore bathymetry):
    1. points farther from the shore are deeper;
    2. the area-elevation curve says how much area lies below each height. Below the lowest observed
       level it is a power-law shape reaching zero area at the riverbed (dam height), leaving the lowest
       observed level with the slope of our own curve; without a dam height, 3D-LAKES L2 or our tangent.
  Ranking the always-wet pixels by distance from the shore (blended with closeness to the dam, where
  reservoirs are deepest) and matching that ranking to the curve gives every pixel a height, so the map
  holds exactly the volume the curve holds.

Depth = full reservoir level - bed height. Earth Engine supplies per-pixel bed height and wet fraction
(a few MB per reservoir); distances and the depth matching run locally (scipy), then the grid is saved.
"""
from __future__ import annotations

import ee
import numpy as np
import pandas as pd

from . import gee, storage
from .bedmap import F_MAX, F_MIN, era_bed_unmasked
from .catalog import Reservoir
from .water import geo_for

# Sequential, one hue: pale = shallow, dark = deep (no rainbow: it invents edges that are not there)
DEPTH_PALETTE = ["e3f1f7", "b6dbea", "7fbfdb", "4b9ec8", "2a7ab0", "175a8f", "0c3d6b", "062449"]
Z_OFFSET_DM = 20_000          # int16 decimetres shifted (heights -1,200 .. 5,270 m)
MAX_GRID_PIXELS = 4e6
DAM_WEIGHT = 0.35             # share of "closeness to the dam" in the deep-part depth ranking
MAX_IMAGES = 150     # wet fraction from images spread evenly over the levels; more adds cost, not detail


def _spread_sample(pairs: pd.DataFrame, n: int) -> pd.DataFrame:
    """At most n image/level pairs, spread evenly over the level range (keeps the wet-fraction -> height
    mapping faithful while cutting Earth Engine work)."""
    if len(pairs) <= n:
        return pairs
    p = pairs.sort_values("level_m").reset_index(drop=True)
    idx = np.unique(np.linspace(0, len(p) - 1, n).round().astype(int))
    return p.iloc[idx]


MAX_SHIFT_M = 8.0      # 3D-LAKES vertical alignment search range; a best fit at the edge = no real fit
FREEBOARD_M = 3.0      # dam crest above full level (typical); riverbed at the dam ~ crest - dam height


def _bed_floor(res: Reservoir, frl: float | None) -> float | None:
    """Lowest possible bed: riverbed at the dam = full level + freeboard - dam height (catalogue)."""
    h = res.attrs.get("dam_hgt_m")
    if frl is None or h is None or h != h or h <= 0:
        return None
    return float(frl) + FREEBOARD_M - float(h)


def _clip_floor(z: np.ndarray, frac: np.ndarray, floor: float | None) -> tuple[np.ndarray, np.ndarray]:
    """Nothing below the riverbed: profile points under the floor are dropped and area reaches zero there."""
    if floor is None or z.min() >= floor:
        return z, frac
    keep = z > floor
    if not keep.any():
        return np.array([floor, z.max()]), np.array([0.0, 1.0])
    return np.insert(z[keep], 0, floor), np.insert(frac[keep], 0, 0.0)


def _deep_profile(res: Reservoir, curve: storage.Curve, z_low: float, frl: float | None):
    """(levels, area fraction of the always-wet area at or below each level) for z <= z_low."""
    from . import bathy3d
    a_low = float(curve.area(z_low))
    floor = _bed_floor(res, frl)
    slope = float(np.polyval(np.polyder(curve.coef), z_low))
    if floor is not None and floor < z_low - 1.0 and slope > 0 and a_low > 0:
        # Power-law lake shape A(z) = A_low * ((z - riverbed) / (z_low - riverbed))^p, the usual reservoir
        # hypsometry: zero area at the riverbed (catalogue dam height), and the exponent set so the shape
        # leaves z_low with the slope of our own measured curve (p >= 1: never fatter than a straight line).
        # Checked against CWC resurvey gross storage (17 reservoirs, scripts/deep_model_check.py): median
        # |error| 8.2% -> 6.4%, bias -5.8% -> -2.0%, worst 63% -> 20%, versus 3D-LAKES L2 / straight tangent.
        h = z_low - floor
        p = max(slope * h / a_low, 1.0)
        t = np.linspace(0.0, 1.0, 81)
        return floor + h * t, t ** p, f"power-law shape to the riverbed (exponent {p:.1f})"
    d = None
    try:
        d = bathy3d.curve(res, "L2")
    except Exception:  # noqa: BLE001 - geoid grid or file not available: fall back
        d = None
    if d is not None and d.level_m.min() < z_low - 0.5:
        l1 = bathy3d.curve(res, "L1")
        chk = bathy3d.compare_with(l1, curve.coef.tolist(), curve.zmin, curve.zmax) if l1 is not None else None
        shift = float((chk or {}).get("best_shift_m") or 0.0)
        if abs(shift) < MAX_SHIFT_M - 0.25:          # a fit at the edge of the search = no real alignment
            d = d.assign(level_m=d.level_m + shift)
            below = d[d.level_m <= z_low]
            a3 = float(np.interp(z_low, d.level_m, d.area_km2))
            if len(below) >= 3 and a3 > 0:
                z = np.append(below.level_m.to_numpy(), z_low)
                frac = np.clip(np.append(below.area_km2.to_numpy() / a3, 1.0), 0, 1)
                if frac[0] > 0.02:      # L2 stops above the bottom: continue along its own lowest trend
                    k = max(2, len(z) // 5)
                    slope = (frac[k] - frac[0]) / max(z[k] - z[0], 1e-6)
                    if slope > 0:
                        bottom = z[0] - min(frac[0] / slope, 3 * (z_low - z[0]) + 5)
                        z, frac = np.insert(z, 0, bottom), np.insert(frac, 0, 0.0)
                z, frac = _clip_floor(z, frac, floor)
                return z, frac, f"3D-LAKES L2 (shift {shift:+.1f} m)"
    if slope <= 0 or a_low <= 0:
        return np.array([z_low - 1.0, z_low]), np.array([0.0, 1.0]), "flat (no curve below)"
    bottom = z_low - a_low / slope                       # where the tangent reaches zero area
    if floor is not None:
        bottom = max(bottom, min(floor, z_low - 1.0))
    z = np.linspace(bottom, z_low, 40)
    return z, (z - bottom) / (z_low - bottom), "tangent of our area-level curve" + (
        " (riverbed floor)" if floor is not None and bottom == min(floor, z_low - 1.0) else "")


def _local_grid(res: Reservoir, pairs: pd.DataFrame, z_low: float) -> dict:
    """Earth Engine part (per pixel only, tiles cleanly): measured bed height, wet fraction, zone."""
    from .water import zone_info
    geo = geo_for(res)
    bed = era_bed_unmasked(geo, _spread_sample(pairs, MAX_IMAGES))
    zone = geo.zone.unmask(0).eq(1)
    z = bed.select("z").max(z_low)
    img = ee.Image.cat([z.multiply(10).subtract(Z_OFFSET_DM).round().unmask(-32768).rename("z"),
                        bed.select("f").multiply(1000).round().unmask(1000).rename("f"),
                        zone.rename("zone")]).toInt16()
    g = gee.download_int16(img, zone_info(res, res.polygon)["bbox"], 30.0, MAX_GRID_PIXELS, tile_px=512)
    return g


def _cached_grid(res: Reservoir, pairs: pd.DataFrame, z_low: float, refresh: bool) -> dict:
    from . import store
    p = store.folder(res.id) / "depth_raw.npz"
    if p.exists() and not refresh:
        a = np.load(p)
        return {"z": a["z"], "f": a["f"], "zone": a["zone"], "bbox": a["bbox"].tolist(), "step": float(a["step"])}
    g = _local_grid(res, pairs, z_low)
    np.savez_compressed(p, z=g["z"], f=g["f"], zone=g["zone"], bbox=np.array(g["bbox"]), step=g["step"])
    return g


def _deep_rank(res: Reservoir, g: dict, deep: np.ndarray, px_m: float) -> np.ndarray:
    """How deep each always-wet pixel should lie relative to the others: far from the shore and close to the dam = deep."""
    from scipy import ndimage
    dist = ndimage.distance_transform_edt(deep) * px_m
    rr, cc = np.nonzero(deep)
    to_dam = np.hypot(rr - (g["bbox"][3] - res.lat) / g["step"], cc - (res.lon - g["bbox"][0]) / g["step"])
    return dist[deep] / max(float(dist[deep].max()), 1e-6) + DAM_WEIGHT * (1 - to_dam / max(float(to_dam.max()), 1e-6))


def _bed_on_curve(res: Reservoir, g: dict, f: np.ndarray, zone: np.ndarray, curve: storage.Curve, z_low: float, frl: float,
                  px_m: float, measured_only: bool) -> tuple[np.ndarray, np.ndarray, str]:
    """Bed height of every pixel so that the map has the measured area at every level: pixels are ranked from wettest to driest
    (always-wet ones by _deep_rank) and each gets the level at which the curve reaches that much area. Returns the bed, the
    mask of pixels that were really measured, and the source of the unseen part."""
    from scipy import ndimage
    deep, some = zone & (f >= F_MAX), zone & (f > F_MIN) & (f < F_MAX)
    # wet share takes few distinct values: neighbours decide between equal ones, so no stripes appear
    key = ndimage.median_filter(f, size=3) + .01 * ndimage.gaussian_filter(np.where(zone, f, 0.0), 2)
    key = np.where(deep, 0.0, np.minimum(key, 1.02))
    if deep.any():
        key[deep] = 2.0 + _deep_rank(res, g, deep, px_m)
    k = key[zone]
    order = np.argsort(-k, kind="stable")
    px_km2 = px_m ** 2 / 1e6
    c = np.empty(len(k))
    c[order] = (np.arange(len(k)) + .5) * px_km2                        # area at least as wet as this pixel
    total = len(k) * px_km2
    top = max(min(frl, curve.zmax), z_low + .01)
    z = np.linspace(z_low, top, 200)
    a = np.maximum.accumulate(np.clip(curve.area(z), 1e-6, None))
    a = a * min(1.0, total / a[-1])                                     # the map cannot hold water outside its outline
    if frl > top:
        z, a = np.append(z, frl), np.append(a, max(total, a[-1]))
    b = np.interp(c, a, z, right=frl)
    low = c < a[0]
    if measured_only:
        b[low] = np.nan
        source = "not measured (no altimeter or gauge levels; terrain levels stop at the lowest seen level)"
    else:
        zs, frac, source = _deep_profile(res, curve, z_low, frl)
        o = np.argsort(frac)
        b[low] = np.interp(c[low] / a[0], frac[o], zs[o])
    bed = np.full(f.shape, np.nan)
    bed[zone] = b
    return bed, some & (np.nan_to_num(bed, nan=-1e9) > z_low), source


def build(res: Reservoir, pairs: pd.DataFrame, full_level_m: float | None = None,
          refresh: bool = False, measured_only: bool | None = None, upper: str = "A") -> dict | None:
    """Depth grid for the whole reservoir (dict of numpy arrays + metadata), or None.
    `upper` is for scripts/gap1/map_upper_test.py: "A" = used in the app; "now" = before 2026-12-31, when almost-never-wet ground
    was drawn as deep as the lowest seen level; "B" = every pixel follows the measured curve (failed the laser check)."""
    from scipy import ndimage
    from . import store
    if refresh or not (store.folder(res.id) / "depth_raw.npz").exists():
        gee.init()
    if pairs is None or len(pairs) < 12:
        return None
    pairs = pairs.assign(date=pd.to_datetime(pairs.date))
    recent = pairs[pairs.date.dt.year >= pairs.date.dt.year.max() - 9]
    curve = storage.fit_curve(recent.level_m.to_numpy(), recent.area_km2.to_numpy())
    if curve is None:
        return None
    z_low, z_high = (float(v) for v in recent.level_m.quantile([0.02, 0.98]))
    frl = float(full_level_m) if full_level_m else z_high
    g = _cached_grid(res, recent, z_low, refresh)
    zone = g["zone"] == 1
    f = g["f"] / 1000.0
    zmeas = np.where(g["z"] > -32768, (g["z"].astype(float) + Z_OFFSET_DM) / 10.0, np.nan)
    zmeas = ndimage.median_filter(np.nan_to_num(zmeas, nan=z_low), size=3)
    draw = zone & (f > F_MIN) & (f < F_MAX)
    deep = zone & (f >= F_MAX)
    lat = (g["bbox"][1] + g["bbox"][3]) / 2
    px_m = g["step"] * 111_320 * np.sqrt(np.cos(np.radians(lat)))       # geometric mean of x/y spacing
    bed = np.where(draw, zmeas, np.nan)
    source = "flat (no always-wet area)"
    if measured_only is None:
        measured_only = bool((store.read_json(res.id, "levels_info") or {}).get("terrain_only"))
    if upper == "B":
        bed, draw, source = _bed_on_curve(res, g, f, zone, curve, z_low, frl, px_m, measured_only)
    elif measured_only:
        # levels came from terrain only: nothing was measured below the lowest level, so the always-wet
        # part stays empty ("not measured") instead of being modelled
        source = "not measured (no altimeter or gauge levels; terrain levels stop at the lowest seen level)"
        bed[deep] = np.nan
    elif deep.sum() >= 10:
        dist = ndimage.distance_transform_edt(deep) * px_m
        dv = dist[deep] / max(float(dist[deep].max()), 1e-6)
        # reservoirs are deepest near the dam (the drowned river channel runs down to it): blend in
        # closeness to the dam. An assumption, so kept moderate (DAM_WEIGHT); volume is unaffected.
        rr, cc = np.nonzero(deep)
        r0 = (g["bbox"][3] - res.lat) / g["step"]
        c0 = (res.lon - g["bbox"][0]) / g["step"]
        to_dam = np.hypot(rr - r0, cc - c0)
        dv = dv + DAM_WEIGHT * (1 - to_dam / max(float(to_dam.max()), 1e-6))
        zs, frac, source = _deep_profile(res, curve, z_low, frl)
        # rank of each always-wet pixel by distance from shore = share of the deep area closer to shore;
        # it sits where the area fraction below equals (1 - rank)
        order = np.argsort(dv, kind="stable")
        r = np.empty(len(dv))
        r[order] = (np.arange(len(dv)) + 0.5) / len(dv)
        o = np.argsort(frac)
        bed[deep] = np.interp(1 - r, frac[o], zs[o])
    else:
        bed[deep] = z_low
    bed[~zone] = np.nan
    if upper == "A":
        bed[zone & (f <= F_MIN)] = frl      # almost never wet: at or above full level, not deep water
    if not measured_only:
        bed[zone & np.isnan(bed)] = z_low
    depth = np.where(zone, np.clip(frl - bed, 0, None), np.nan).astype(np.float32)
    px_km2 = (g["step"] * 111.32) ** 2 * np.cos(np.radians(lat))
    vol_map = float(np.nansum(depth) * px_km2)
    vol_curve = float(curve.volume(z_low, min(frl, curve.zmax)))
    return apply_capacity(res, {
        "depth": depth, "measured": draw.astype(np.uint8), "bbox": g["bbox"], "step": g["step"],
        "full_level_m": frl, "deep_source": source, "volume_mcm": vol_map,
        "lowest_seen_m": z_low, "highest_seen_m": z_high,
        "curve_volume_above_lowest_mcm": vol_curve, "measured_only": bool(measured_only)})


P_RANGE = (1.0, 8.0)   # allowed exponents of the deep part's power-law shape


def match_capacity(depth: np.ndarray, seen_m: float, p: float, px_km2: float, goal_mcm: float) -> tuple[np.ndarray, float]:
    """Bend the power-law bed below the lowest seen level (depth `seen_m`) so that the map holds `goal_mcm`; returns the new
    depth grid and exponent. Nothing above that level moves and the deepest point stays. The slope of the area curve at its
    lowest end, which set the exponent before, is unstable (Sardar Sarovar 4.4 -> 2.0 after a boundary repair). 50 surveyed
    dams: median volume miss 12.2 -> 7.3 % (docs/paper/gap1_results.md, "Volume of the depth maps")."""
    deep = np.nan_to_num(depth, nan=-1.0) > seen_m + .01
    h = float(np.nanmax(depth)) - seen_m
    if not deep.any() or h <= .5:
        return depth, p
    t = np.clip(1 - (depth[deep].astype(float) - seen_m) / h, 0, 1)
    above = float(np.nansum(np.minimum(depth, seen_m))) * px_km2
    vol = lambda q: above + float((h * (1 - t ** (p / q))).sum()) * px_km2  # noqa: E731
    lo, hi = P_RANGE                                                  # the volume falls as the exponent grows
    for _ in range(50):
        q = (lo + hi) / 2
        lo, hi = (q, hi) if vol(q) > goal_mcm else (lo, q)
    out = depth.copy()
    out[deep] = seen_m + h * (1 - t ** (p / q))
    return out, q


def limit_to_design(res: Reservoir, g: dict, px_km2: float) -> dict:
    """Without a capacity answer of our own: a lake cannot hold more than it was built for, so the part below the lowest seen
    level is made shallower in proportion (to a tenth at most) until the map fits. Nothing measured moves."""
    from .catalog import dam_facts
    cap = res.attrs.get("cap_mcm")
    why = (dam_facts().get(int(res.id.split("-")[1])) or {}).get("cap_reason") if res.id.startswith("gdw-") else "impossible"
    if not cap or why == "impossible" or g.get("measured_only") or g["volume_mcm"] <= cap:
        return g
    seen = g["full_level_m"] - g["lowest_seen_m"]
    below = np.clip(np.nan_to_num(g["depth"]) - seen, 0, None)
    deep = float(below.sum()) * px_km2
    if deep <= 0:
        return g
    k = float(np.clip(1 - (g["volume_mcm"] - cap) / deep, .1, 1))
    d = (g["depth"] - (1 - k) * below).astype(np.float32)
    return {**g, "depth": d, "volume_mcm": float(np.nansum(d)) * px_km2, "volume_before_mcm": round(float(g["volume_mcm"]), 1),
            "deep_source": (g.get("deep_source") or "") + "; made shallower because the lake cannot hold more than it was built for"}


def apply_capacity(res: Reservoir, g: dict) -> dict:
    """match_capacity on a built grid, with our own survey-free capacity today; the grid is unchanged without one."""
    import re
    from . import scene
    m = re.match(r"power-law shape to the riverbed \(exponent ([\d.]+)\)", g.get("deep_source") or "")
    goal = scene.capacity_today(res) if m and not g.get("measured_only") else None
    lat = (g["bbox"][1] + g["bbox"][3]) / 2
    px = (g["step"] * 111.32) ** 2 * np.cos(np.radians(lat))
    if not goal:
        return limit_to_design(res, g, px)
    d, q = match_capacity(g["depth"], g["full_level_m"] - g["lowest_seen_m"], float(m[1]), px, goal)
    return {**g, "depth": d.astype(np.float32), "volume_mcm": float(np.nansum(d)) * px,
            "deep_source": f"power-law shape to the riverbed (exponent {q:.1f}, set by our capacity answer)",
            "capacity_goal_mcm": round(goal, 1), "volume_before_mcm": round(float(g["volume_mcm"]), 1)}


def nice_step(max_depth: float) -> float:
    for s in (1, 2, 5, 10, 20, 25, 50):
        if max_depth / s <= 10:
            return float(s)
    return 100.0


def save(rid: str, g: dict) -> None:
    from . import store
    np.savez_compressed(store.folder(rid) / "depth.npz", depth=g["depth"], measured=g["measured"],
                        bbox=np.array(g["bbox"]), step=g["step"])
    ok = ~np.isnan(g["depth"])
    store.write_json(rid, "depth_info", {
        "full_level_m": g["full_level_m"], "deep_source": g["deep_source"],
        "max_depth_m": round(float(np.nanmax(g["depth"])), 1), "mean_depth_m": round(float(np.nanmean(g["depth"])), 1),
        "measured_share": round(float(g["measured"][ok].mean()), 3), "volume_mcm": round(g["volume_mcm"], 1),
        "lowest_seen_m": g["lowest_seen_m"], "highest_seen_m": g["highest_seen_m"],
        "curve_volume_above_lowest_mcm": round(g["curve_volume_above_lowest_mcm"], 1),
        **{k: g[k] for k in ("capacity_goal_mcm", "volume_before_mcm") if k in g}})


def load(rid: str) -> dict | None:
    from . import store
    p = store.folder(rid) / "depth.npz"
    if not p.exists():
        return None
    a = np.load(p)
    out = {"depth": a["depth"], "measured": a["measured"], "bbox": a["bbox"].tolist(), "step": float(a["step"]),
           **(store.read_json(rid, "depth_info") or {})}
    out["depth_base"] = a["depth_base"] if "depth_base" in a.files else a["depth"]   # before any laser fix
    return out


def preview_png(rid: str, path: str, size: int = 1400) -> str | None:
    """Static picture of a saved depth map (for reports and checks)."""
    from PIL import Image
    from .ui import depth_rgba
    g = load(rid)
    if g is None:
        return None
    d = g["depth"]
    vmax = float(np.nanpercentile(d, 99.5))
    rgba = depth_rgba(d, g["measured"], vmax, nice_step(vmax), DEPTH_PALETTE)
    im = Image.new("RGBA", (rgba.shape[1], rgba.shape[0]), (244, 244, 242, 255))
    im.alpha_composite(Image.fromarray(rgba))
    ok = ~np.isnan(d)
    r, c = np.where(ok.any(1))[0], np.where(ok.any(0))[0]
    pad = 10
    im = im.crop((max(0, c.min() - pad), max(0, r.min() - pad), min(im.width, c.max() + pad),
                  min(im.height, r.max() + pad)))
    im.thumbnail((size, size))
    im.convert("RGB").save(path)
    return path


# ---------------------------------------------------------------- 3D basin (bed + surrounding land)
BASIN_PX = 900        # longest side of the 3D grid; more is slower to draw and adds little at map scale
BASIN_PAD = 0.12      # land shown around the reservoir, as a share of its extent
TEX_FACTOR = 3        # texture pixels per mesh pixel
DEM_ID = "COPERNICUS/DEM/GLO30_2024_1"


def _land_grid(bbox: list[float], step: float) -> np.ndarray:
    """Copernicus GLO-30 ground height (m) on an exact lon/lat grid (one small download, ~2 MB)."""
    dem = ee.ImageCollection(DEM_ID).select("DEM").mosaic().round().unmask(0).toInt16().rename("h")
    g = gee.download_int16(dem, bbox, step * 111_320, max_pixels=1e9, tile_px=512)
    return g["h"].astype(np.float32)


def _land_colour(bbox: list[float], step: float) -> np.ndarray | None:
    """Cloud-free true colour of the land around the reservoir (RGB 0..255, float), from a Sentinel-2
    median over the last two dry seasons (Nov-Mar: clear skies over most of South Asia). ~5 MB."""
    from .water import S2_CS, S2_SR
    region = ee.Geometry.Rectangle(bbox)
    y = pd.Timestamp.today().year
    col = (ee.ImageCollection(S2_SR).filterBounds(region)
           .filter(ee.Filter.Or(ee.Filter.date(f"{y - 2}-11-01", f"{y - 1}-03-31"),
                                ee.Filter.date(f"{y - 1}-11-01", f"{y}-03-31")))
           .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 40))
           .linkCollection(ee.ImageCollection(S2_CS), ["cs_cdf"])
           .map(lambda im: im.updateMask(im.select("cs_cdf").gte(0.6))))
    img = col.select(["B4", "B3", "B2"]).median().round().unmask(0).toInt16()
    try:
        g = gee.download_int16(img, bbox, step * 111_320, max_pixels=1e9, tile_px=512)
    except Exception:  # noqa: BLE001  (no imagery: fall back to plain shaded land)
        return None
    rgb = np.dstack([g["B4"], g["B3"], g["B2"]]).astype(np.float32) / 10000.0
    if not (rgb > 0).any():
        return None
    # gentle stretch: 0..0.3 reflectance to 0..1 with a gamma, slightly desaturated so the water leads
    rgb = np.clip(rgb / 0.3, 0, 1) ** (1 / 1.6)
    grey = rgb.mean(axis=2, keepdims=True)
    rgb = grey + 0.8 * (rgb - grey)
    return np.clip(rgb * 255, 0, 255)


def _terrarium(h: np.ndarray) -> np.ndarray:
    """Heights (m) as a Terrarium RGB image: h = R*256 + G + B/256 - 32768 (the decoder deck.gl uses)."""
    v = np.clip(np.nan_to_num(h) + 32768.0, 0, 65535.99)
    r = np.floor(v / 256)
    g = np.floor(v - r * 256)
    b = np.floor((v - r * 256 - g) * 256)
    return np.dstack([r, g, b]).astype(np.uint8)


def _hillshade(h: np.ndarray, px_m: float, az: float = 315, alt: float = 45) -> np.ndarray:
    gy, gx = np.gradient(np.nan_to_num(h), px_m)
    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    a, z = np.radians(az), np.radians(90 - alt)
    return np.clip(np.cos(z) * np.cos(slope) + np.sin(z) * np.sin(slope) * np.cos(a - aspect), 0, 1)


def _saved_land(folder, bb: list[float], H: int, W: int):
    """(land heights, photo, relief) of an earlier basin3d with the same frame, so a changed bed needs no download."""
    import json as _json
    from PIL import Image
    try:
        m = _json.loads((folder / "basin3d.json").read_text())
        if not np.allclose(m["bounds"], bb, atol=1e-9) or "relief_m" not in m:
            return None
        e = np.asarray(Image.open(folder / "basin3d_elev.png").convert("RGB"), float)
        ph = np.asarray(Image.open(folder / "basin3d_photo.jpg").convert("RGB"), float)
    except (OSError, ValueError, KeyError):
        return None
    if e.shape[:2] != (H, W) or ph.shape[:2] != (H * TEX_FACTOR, W * TEX_FACTOR):
        return None
    return e[..., 0] * 256 + e[..., 1] + e[..., 2] / 256 - 32768, ph, m


def basin3d(rid: str, refresh: bool = False, keep_land: bool = False) -> dict | None:
    """Everything a 3D view needs from a saved depth map, cached in the results folder: elevation
    (Terrarium PNG: bed inside the reservoir, smoothed ground outside) and two textures, 3x finer than the
    mesh - basin3d_photo.jpg (Sentinel-2 true colour, natural shadows only) and basin3d_tex.jpg (the same
    with depth colours over the reservoir, modelled part veiled, contours). Returns bounds and heights."""
    import json as _json
    from PIL import Image
    from scipy import ndimage
    from . import store
    from .ui import depth_rgba
    folder = store.folder(rid)
    meta_p = folder / "basin3d.json"
    if meta_p.exists() and not refresh:
        return _json.loads(meta_p.read_text())
    g = load(rid)
    if g is None:
        return None
    d, meas = g["depth"], g["measured"]
    minx, miny, maxx, maxy = g["bbox"]
    ok = ~np.isnan(d)
    rows, cols = np.where(ok.any(1))[0], np.where(ok.any(0))[0]
    # crop to the water, pad with land, coarsen to BASIN_PX
    s0 = g["step"]
    x0, x1 = minx + cols.min() * s0, minx + (cols.max() + 1) * s0
    y1, y0 = maxy - rows.min() * s0, maxy - (rows.max() + 1) * s0
    pad = BASIN_PAD * max(x1 - x0, y1 - y0)
    bb = [x0 - pad, y0 - pad, x1 + pad, y1 + pad]
    step = max(s0, max(bb[2] - bb[0], bb[3] - bb[1]) / BASIN_PX)
    old = _saved_land(folder, bb, *Image.open(folder / "basin3d_elev.png").size[::-1]) if keep_land and (folder / "basin3d_elev.png").exists() else None
    if keep_land and old is None:
        return None
    if old is None:
        gee.init()
    land = old[0] if old else _land_grid(bb, step)
    H, W = land.shape
    # depth grid sampled onto the 3D grid (nearest cell; block-mean would blur the shoreline)
    cy = ((maxy - (bb[3] - (np.arange(H) + 0.5) * step)) / s0).astype(int)
    cx = (((bb[0] + (np.arange(W) + 0.5) * step) - minx) / s0).astype(int)
    inside = (cy[:, None] >= 0) & (cy[:, None] < d.shape[0]) & (cx[None, :] >= 0) & (cx[None, :] < d.shape[1])
    cyc, cxc = np.clip(cy, 0, d.shape[0] - 1), np.clip(cx, 0, d.shape[1] - 1)
    dd = np.where(inside, d[cyc[:, None], cxc[None, :]], np.nan)
    wet = ~np.isnan(dd)
    dz = (store.read_json(rid, "datum") or {}).get("offset_m", 0.0)    # gauge datum -> sea level
    frl = float(g["full_level_m"]) + dz
    bed = ndimage.median_filter(np.where(wet, frl - dd, frl), size=3)
    elev = np.where(wet, bed, land if old else ndimage.gaussian_filter(land, 1.0))
    # texture TEX_FACTOR x finer than the mesh: a sharp photo on a light mesh is what makes it look real
    ts = step / TEX_FACTOR
    TH, TW = H * TEX_FACTOR, W * TEX_FACTOR
    ty = ((maxy - (bb[3] - (np.arange(TH) + 0.5) * ts)) / s0).astype(int)
    tx = (((bb[0] + (np.arange(TW) + 0.5) * ts) - minx) / s0).astype(int)
    tin = (ty[:, None] >= 0) & (ty[:, None] < d.shape[0]) & (tx[None, :] >= 0) & (tx[None, :] < d.shape[1])
    tyc, txc = np.clip(ty, 0, d.shape[0] - 1), np.clip(tx, 0, d.shape[1] - 1)
    tdd = np.where(tin, d[tyc[:, None], txc[None, :]], np.nan).astype(np.float32)
    tmm = np.where(tin, meas[tyc[:, None], txc[None, :]], 0)
    twet = ~np.isnan(tdd)
    photo = old[1] if old else _land_colour(bb, ts)
    if old:
        pass
    elif photo is not None:
        photo = np.asarray(Image.fromarray(photo.astype(np.uint8)).resize((TW, TH), Image.BILINEAR), float)
    else:      # no imagery: plain land, shaded from the terrain
        lat = (bb[1] + bb[3]) / 2
        shade = _hillshade(elev, step * 111_320 * np.sqrt(np.cos(np.radians(lat))))
        shade = np.asarray(Image.fromarray((shade * 255).astype(np.uint8)).resize((TW, TH), Image.BILINEAR)) / 255
        photo = np.array([238, 236, 230], float)[None, None, :] * (0.78 + 0.22 * shade[..., None])
    vmax = float(np.nanpercentile(dd[wet], 99.5)) if wet.any() else 1.0
    rgba = depth_rgba(tdd, tmm, vmax, nice_step(vmax), DEPTH_PALETTE).astype(float)
    depth_tex = np.where(twet[..., None], rgba[..., :3], photo).clip(0, 255).astype(np.uint8)
    Image.fromarray(_terrarium(elev)).save(folder / "basin3d_elev.png")
    Image.fromarray(photo.clip(0, 255).astype(np.uint8)).save(folder / "basin3d_photo.jpg", quality=88)
    Image.fromarray(depth_tex).save(folder / "basin3d_tex.jpg", quality=90)
    (folder / "basin3d_tex.png").unlink(missing_ok=True)
    # camera frame: where most of the water is (a long thin canal or arm should not pull the view away)
    wr, wc = np.nonzero(wet)
    lon_w, lat_w = bb[0] + (wc + 0.5) * step, bb[3] - (wr + 0.5) * step
    view = [float(np.percentile(lon_w, 3)), float(np.percentile(lat_w, 3)),
            float(np.percentile(lon_w, 97)), float(np.percentile(lat_w, 97))] if len(wr) else [float(v) for v in bb]
    relief = float(old[2]["relief_m"]) if old else float(np.nanpercentile(land, 98) - np.nanpercentile(land, 2))
    meta = {"bounds": [float(v) for v in bb], "view_bounds": view, "datum_offset_m": dz, "full_level_m": frl, "relief_m": round(relief),
            # default height stretch: mountains need little, plains need more to show any shape
            "exaggeration": 1 if relief > 1500 else 2 if relief > 600 else 3 if relief > 200 else 5, "bed_min_m": round(float(np.nanmin(bed[wet])), 1) if wet.any() else frl,
            "land_max_m": old[2]["land_max_m"] if old else round(float(np.nanmax(land)), 1), "max_depth_m": round(vmax, 1),
            "deep_source": g.get("deep_source"), "measured_share": g.get("measured_share"),
            "zone_geojson": (store.read_json(rid, "zone") or {}).get("geojson")}
    meta_p.write_text(_json.dumps(meta))
    return meta
