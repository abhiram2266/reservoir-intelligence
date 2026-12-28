"""Leak (seepage) signal below an earthen dam, from free Sentinel-2 images (Microsoft Planetary Computer).

Water seeping through or under an earthen dam keeps the ground just downstream of it wet in the dry season, when
the land around is dry. For each clear dry-season scene (January-May) this compares a TOE strip (30-250 m below
the dam wall) with a CONTROL ring (400-1500 m below, same side) on:
    NDVI (greenness)  and  NDMI (moisture: (NIR - SWIR) / (NIR + SWIR))
The leak signal is the toe-minus-control difference; a leak that grows shows as a difference rising year by year.
Open water and the river channel are left out of both zones (water pixels by the scene classification).

Usage: python scripts/leak_test.py <name> <osm_way_id> <event_date> [start]
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import rasterio
import rasterio.errors
from rasterio.warp import transform as wtransform
from rasterio.windows import from_bounds
from shapely.geometry import LineString, Point, shape
from shapely.ops import transform as stransform, unary_union
import pyproj

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ris.config import USER_AGENT  # noqa: E402
from ris.rivers import _q  # noqa: E402

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
TOKEN = "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-2-l2a"
H = {"User-Agent": USER_AGENT}
OUT = ROOT / "data" / "benchmark" / "leak"
_tok = {"t": None, "until": 0}


def token():
    if time.time() > _tok["until"]:
        _tok["t"] = requests.get(TOKEN, headers=H, timeout=60).json()["token"]
        _tok["until"] = time.time() + 600
    return _tok["t"]


def dam_line(way_id: int) -> LineString:
    """The dam wall from OSM; cached on disk so a busy map server cannot stop a rerun."""
    import json
    cache = OUT / "dam_lines" / f"{way_id}.json"
    if cache.exists():
        g = json.loads(cache.read_text())
    else:
        for k in range(6):
            try:
                g = _q(f"[out:json][timeout:60];way({way_id});out geom;")["elements"][0]["geometry"]
                break
            except Exception:  # noqa: BLE001 - map server busy: wait and retry
                if k == 5:
                    raise
                time.sleep(60 * (k + 1))
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(g))
    return LineString([(p["lon"], p["lat"]) for p in g])


def utm_of(lon, lat):
    zone = int((lon + 180) // 6) + 1
    return pyproj.CRS.from_epsg(32600 + zone)


def downstream_face(line_ll: LineString, upstream_pt_ll: Point) -> LineString:
    """Some dams are mapped as a closed loop around the embankment, not as one line. One-sided strips then fall
    inside the loop (empty toe). For a loop, split it at its two farthest-apart corners and keep the half farther
    from the lake: the downstream face. Open lines are returned unchanged."""
    if not line_ll.is_closed or len(line_ll.coords) < 4:
        return line_ll
    from shapely.geometry import Polygon
    if Polygon(line_ll.coords).contains(upstream_pt_ll):   # ring embankment around the lake: all outside is downstream
        return line_ll
    crs = utm_of(line_ll.centroid.x, line_ll.centroid.y)
    fwd = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    pts = list(line_ll.coords)[:-1]
    xy = [fwd(x, y) for x, y in pts]
    n = len(pts)
    i, j = max(((a, b) for a in range(n) for b in range(a + 1, n)),
               key=lambda ab: (xy[ab[0]][0] - xy[ab[1]][0]) ** 2 + (xy[ab[0]][1] - xy[ab[1]][1]) ** 2)
    h1 = LineString(pts[i:j + 1])
    h2 = LineString(pts[j:] + pts[:i + 1])
    up = stransform(fwd, upstream_pt_ll)
    return max((h1, h2), key=lambda h: stransform(fwd, h).distance(up))


def zones(line_ll: LineString, upstream_pt_ll: Point):
    """Toe strip and control ring on the downstream side (the side away from the lake)."""
    crs = utm_of(line_ll.centroid.x, line_ll.centroid.y)
    fwd = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    back = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    line = stransform(fwd, line_ll)
    up = stransform(fwd, upstream_pt_ll)
    # one-sided buffers: positive offset = left side of the line direction
    left = line.buffer(1500, single_sided=True)
    right = line.buffer(-1500, single_sided=True)
    down = right if left.distance(up) < right.distance(up) or left.contains(up) else left
    toe = down.intersection(line.buffer(250)).difference(line.buffer(30))
    ctrl = down.intersection(line.buffer(1500)).difference(line.buffer(400))
    return stransform(back, toe), stransform(back, ctrl)


def lake_zone(line_ll: LineString, upstream_pt_ll: Point, reach=3000):
    """The lake side of the dam out to `reach` m: its water share in a photo says how full the lake is, because a
    fuller lake pushes more water through any dam (normal), while a defect wets the toe more at the SAME fullness."""
    crs = utm_of(line_ll.centroid.x, line_ll.centroid.y)
    fwd = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    back = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    line = stransform(fwd, line_ll); up = stransform(fwd, upstream_pt_ll)
    left = line.buffer(reach, single_sided=True); right = line.buffer(-reach, single_sided=True)
    lake = left if left.distance(up) < right.distance(up) or left.contains(up) else right
    return stransform(back, lake.difference(line.buffer(30)))


def items(bbox, start, end):
    body = {"collections": ["sentinel-2-l2a"], "bbox": bbox, "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
            "limit": 500, "query": {"eo:cloud_cover": {"lt": 40}}}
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
        url = nxt[0]["href"] if nxt else None
        body = nxt[0].get("body", body) if nxt else body
    return out


def read(href, bbox, out_shape=None):
    for k in range(4):
        try:
            with rasterio.open(f"{href}?{token()}") as src:
                xs, ys = wtransform("EPSG:4326", src.crs, [bbox[0], bbox[2]], [bbox[1], bbox[3]])
                w = from_bounds(min(xs), min(ys), max(xs), max(ys), src.transform)
                if out_shape is not None:          # resample onto another band's grid (same bounds), e.g. 10 m -> 20 m
                    from rasterio.enums import Resampling
                    a = src.read(1, window=w, boundless=True, fill_value=0, out_shape=out_shape, resampling=Resampling.average)
                    return a.astype(float), src.window_transform(w), src.crs
                return src.read(1, window=w, boundless=True, fill_value=0).astype(float), src.window_transform(w), src.crs
        except rasterio.errors.RasterioIOError as e:
            # expired tokens often show up only as "Read failed": renew the token and retry with a pause
            if k < 3:
                _tok["until"] = 0
                time.sleep(5 * (k + 1))
                continue
            raise


def mask_of(geom_ll, tr, crs, shp):
    from rasterio.features import geometry_mask
    fwd = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    g = stransform(fwd, geom_ll)
    return geometry_mask([g], out_shape=shp, transform=tr, invert=True)


def net_wait():
    """Wi-Fi rule: pause over the nightly outage (01:45-03:00) and whenever the internet is down."""
    import datetime
    while True:
        h = int(datetime.datetime.now().strftime("%H%M"))
        if not (145 <= h < 300):
            try:
                requests.get("https://planetarycomputer.microsoft.com/api/stac/v1", timeout=15)
                return
            except requests.RequestException:
                pass
        time.sleep(300)


def toe_segments(line_ll: LineString, toe_ll, seg_m: float = 150.0):
    """Cut the toe strip into pieces about seg_m long along the dam: a leak is a local wet patch, and a median
    over the whole strip washes it out. Returns a list of polygons (lon/lat)."""
    from shapely.ops import substring
    crs = utm_of(line_ll.centroid.x, line_ll.centroid.y)
    fwd = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    back = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    line, toe = stransform(fwd, line_ll), stransform(fwd, toe_ll)
    n = max(1, int(round(line.length / seg_m)))
    out = []
    for k in range(n):
        piece = substring(line, k * line.length / n, (k + 1) * line.length / n)
        seg = toe.intersection(piece.buffer(260, cap_style=2))
        if not seg.is_empty and seg.area > 0:
            out.append(stransform(back, seg))
    return out


def seg_stats(values, ok, segs, tr, crs, shape, ctrl_value, min_px=6):
    """Per toe piece: median of `values` minus the control median (NaN when the piece has too few clear pixels)."""
    res = []
    for sg in segs:
        m = mask_of(sg, tr, crs, shape) & ok
        res.append(float(np.median(values[m]) - ctrl_value) if m.sum() >= min_px else np.nan)
    return res


def s2_water_point(line_ll, start="2016-01-01", end=None):
    """Last-resort lake side for any dam: median of Sentinel-2 water pixels (SCL 6) within ~2 km of the dam,
    from the first post-monsoon (Oct-Dec) scene with enough water."""
    b = line_ll.buffer(0.02).bounds
    its = items(list(b), start, end or pd.Timestamp.now().date().isoformat())
    its = [i for i in its if int(i["properties"]["datetime"][5:7]) in (10, 11, 12)]
    its.sort(key=lambda i: i["properties"].get("eo:cloud_cover", 100))
    for it in its[:8]:
        try:
            scl, tr, crs = read(it["assets"]["SCL"]["href"], b)
        except Exception:  # noqa: BLE001
            continue
        water = scl == 6
        if water.sum() <= 50:                       # the scene classifier often misses small lakes: add NDWI
            try:
                g, _, _ = read(it["assets"]["B03"]["href"], b, scl.shape)
                n, _, _ = read(it["assets"]["B08"]["href"], b, scl.shape)
                water |= ((g - n) / (g + n + 1e-9) > 0.1) & np.isin(scl, [2, 4, 5, 6, 7])
            except Exception:  # noqa: BLE001
                pass
        if water.sum() > 50:
            rr, cc = np.nonzero(water)
            x, y = rasterio.transform.xy(tr, rr, cc)
            lon, lat = wtransform(crs, "EPSG:4326", x, y)
            return Point(float(np.median(lon)), float(np.median(lat)))
    return None


def lake_side(line_ll, before=None):
    """A point on the lake side, for any dam: OSM water -> catalogue lake outline -> Sentinel-2 water pixels."""
    try:
        from leak_more import lake_point          # OSM, then catalogue outlines
        p, _ = lake_point(line_ll)
        if p is not None:
            return p, "map"
    except Exception as e:  # noqa: BLE001
        print("  lake from map failed:", type(e).__name__, str(e)[:80])
    p = s2_water_point(line_ll, end=before)        # before the event: a breached lake may be empty afterwards
    return p, ("Sentinel-2 water" if p is not None else None)


def run(name, way_id, event, start="2016-01-01"):
    line = dam_line(way_id)
    # the lake side: Sentinel-2 water class around the dam in a wet month is decided per scene below; for the side
    # we use the centroid of water pixels in the first clear post-monsoon scene
    b = line.buffer(0.02).bounds
    its = items(list(b), start, event)
    its.sort(key=lambda i: i["properties"]["datetime"])
    up_pt, how = lake_side(line, before=event)
    print(f"{name}: lake side from {how}: {up_pt}")
    if up_pt is None:
        print(name, "cannot tell the lake side"); return
    if line.is_closed:
        line = downstream_face(line, up_pt)
        print(f"{name}: dam mapped as a closed loop: using its downstream face ({line.length * 111:.2f} km approx)")
    skip = {"wet season": 0, "size mismatch": 0, "too few clear pixels": 0}
    rows, segs = [], None
    for it in its:
        d = pd.Timestamp(it["properties"]["datetime"][:10])
        try:
            if d.month > 5:
                skip["wet season"] += 1
                continue
            net_wait()
            scl, tr, crs = read(it["assets"]["SCL"]["href"], b)
            toe, ctrl = zones(line, up_pt)
            # every band read straight onto the 20 m SCL grid (10 m bands averaged), so pixels line up exactly
            red, _, _ = read(it["assets"]["B04"]["href"], b, scl.shape)
            nir, _, _ = read(it["assets"]["B08"]["href"], b, scl.shape)
            sw, _, _ = read(it["assets"]["B11"]["href"], b, scl.shape)
            if red.shape != scl.shape or nir.shape != scl.shape or sw.shape != scl.shape:
                skip["size mismatch"] += 1
                continue
            ok = np.isin(scl, [4, 5])          # vegetation / bare soil only (no cloud, shadow, water)
            mt, mc = mask_of(toe, tr, crs, scl.shape), mask_of(ctrl, tr, crs, scl.shape)
            ml = mask_of(lake_zone(line, up_pt), tr, crs, scl.shape)
            clear_l = ml & ~np.isin(scl, [0, 1, 3, 8, 9, 10])
            if (mt & ok).sum() < 10 or (mc & ok).sum() < 30 or (ok[mt].mean() < 0.7):
                skip["too few clear pixels"] += 1
                continue
            ndvi = (nir - red) / (nir + red + 1e-9)
            ndmi = (nir - sw) / (nir + sw + 1e-9)
            row = {"date": d.date().isoformat(), "toe_ndvi": float(np.median(ndvi[mt & ok])),
                   "ctrl_ndvi": float(np.median(ndvi[mc & ok])), "toe_ndmi": float(np.median(ndmi[mt & ok])),
                   "ctrl_ndmi": float(np.median(ndmi[mc & ok])), "n_toe": int((mt & ok).sum()),
                   "lake_water": float((scl[clear_l] == 6).mean()) if clear_l.sum() >= 50 else np.nan}
            if segs is None:
                segs = toe_segments(line, toe)
            for k, v in enumerate(seg_stats(ndmi, ok, segs, tr, crs, scl.shape, row["ctrl_ndmi"])):
                row[f"seg{k:02d}_ndmi"] = v
            rows.append(row)
        except Exception as e:  # noqa: BLE001
            print(" ", it["id"], type(e).__name__, str(e)[:80])
    print(f"{name}: {len(its)} scenes, {len(rows)} used, skipped: {skip}")
    df = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / f"{name}_s2.csv", index=False)
    if len(df):
        df["date"] = pd.to_datetime(df.date)
        df["d_ndvi"] = df.toe_ndvi - df.ctrl_ndvi
        df["d_ndmi"] = df.toe_ndmi - df.ctrl_ndmi
        y = df.groupby(df.date.dt.year)[["d_ndvi", "d_ndmi"]].median().round(3)
        y["scenes"] = df.groupby(df.date.dt.year).size()
        print(f"{name}: event {event}; dry-season toe-minus-control by year:")
        print(y.to_string())
    else:
        print(name, "no usable scenes")


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]), sys.argv[3], *(sys.argv[4:5]))
