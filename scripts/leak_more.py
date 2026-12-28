"""Two more leak (seepage) signals below an earthen dam, for the same TOE / CONTROL zones as leak_test.py.

1. Sentinel-1 radar (Planetary Computer "sentinel-1-rtc", terrain corrected): wet soil reflects more radar, so a
   seeping toe shows a higher VV / VH backscatter (dB) than the control ring in the dry season (January-May).
   Only one orbit direction is used (the one with more scenes) so the viewing geometry stays the same.
2. Landsat 8/9 surface temperature ("landsat-c2-l2", band lwir11): wet ground is cooler, so a seeping toe shows
   a lower temperature than the control ring. Clouds, cloud shadow, cirrus and water pixels are masked (qa_pixel).

Zones: TOE strip 30-250 m below the dam wall, CONTROL ring 400-1500 m below, on the downstream side (leak_test.zones).
The lake side comes from the biggest OpenStreetMap water / reservoir area touching the dam (Overpass).
Writes data/benchmark/leak/<name>_s1.csv and <name>_lst.csv, and prints the yearly medians of toe minus control.

Usage: python scripts/leak_more.py <name> <osm_way_id> <event_date> [start]
"""
import sys
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pyproj
import rasterio
import rasterio.errors
import requests
from rasterio.warp import transform as wtransform
from rasterio.windows import from_bounds
from shapely.geometry import Point, Polygon
from shapely.ops import linemerge, polygonize, transform as stransform, unary_union

warnings.filterwarnings("ignore", category=DeprecationWarning)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from ris.config import USER_AGENT  # noqa: E402
from ris.rivers import _q  # noqa: E402
from leak_test import dam_line, mask_of, seg_stats, toe_segments, utm_of, zones  # noqa: E402  (shared helpers)

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/token/"
H = {"User-Agent": USER_AGENT}
OUT = ROOT / "data" / "benchmark" / "leak"
_tok: dict = {}
WORKERS = 4


def token(coll):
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
                time.sleep(10 * (k + 1))
    return _tok[coll][0]


def search(coll, bbox, start, end, query=None):
    body = {"collections": [coll], "bbox": bbox, "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": 500}
    if query:
        body["query"] = query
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


def dry_items(coll, bbox, start, event, query=None):
    """Items in January-May of every year from start up to the event."""
    s, e = pd.Timestamp(start), pd.Timestamp(event)
    out = []
    for y in range(s.year, e.year + 1):
        a = max(s, pd.Timestamp(f"{y}-01-01"))
        b = min(e, pd.Timestamp(f"{y}-05-31"))
        if a <= b:
            out += search(coll, bbox, a.date().isoformat(), b.date().isoformat(), query)
    out.sort(key=lambda i: i["properties"]["datetime"])
    return out


def read(coll, href, bbox):
    for k in range(4):
        try:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4",
                              GDAL_HTTP_RETRY_DELAY="5"):
                with rasterio.open(f"{href}?{token(coll)}") as src:
                    xs, ys = wtransform("EPSG:4326", src.crs, [bbox[0], bbox[2]], [bbox[1], bbox[3]])
                    w = from_bounds(min(xs), min(ys), max(xs), max(ys), src.transform)
                    a = src.read(1, window=w, boundless=True, fill_value=0).astype(float)
                    return a, src.window_transform(w), src.crs
        except rasterio.errors.RasterioIOError as e:
            if "403" in str(e):
                _tok.pop(coll, None)
            if k == 3:
                raise
            time.sleep(10 * (k + 1))


def lake_point(line_ll):
    """A point inside the reservoir: the biggest OSM water area within 600 m of the dam, clipped to 2 km of it."""
    c = line_ll.centroid
    q = (f"[out:json][timeout:90];(way[natural=water](around:600,{c.y},{c.x});"
         f"relation[natural=water](around:600,{c.y},{c.x});way[landuse=reservoir](around:600,{c.y},{c.x});"
         f"relation[landuse=reservoir](around:600,{c.y},{c.x});way[water=reservoir](around:600,{c.y},{c.x});"
         f"relation[water=reservoir](around:600,{c.y},{c.x}););out geom;")
    try:
        j = _q(q)
    except Exception as e:  # noqa: BLE001 - map server down: fall through to the catalogue / Sentinel-2 fallbacks
        print("  map server:", str(e)[:80], flush=True)
        j = {}
    crs = utm_of(c.x, c.y)
    fwd = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    back = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    best, area = None, 0.0
    for e in j.get("elements", []):
        try:
            if e["type"] == "way":
                g = [(p["lon"], p["lat"]) for p in e.get("geometry", [])]
                if len(g) < 4:
                    continue
                poly = Polygon(g).buffer(0)
            else:
                lines = [[(p["lon"], p["lat"]) for p in m.get("geometry", [])] for m in e.get("members", [])
                         if m.get("type") == "way" and m.get("role", "outer") in ("outer", "") and m.get("geometry")]
                poly = unary_union(list(polygonize(linemerge(lines)))) if lines else None
            if poly is None or poly.is_empty:
                continue
            pu = stransform(fwd, poly)
            if pu.area > area:
                best, area = pu, pu.area
        except Exception:  # noqa: BLE001
            continue
    if best is None:
        # fallback for every dam: the catalogue's own lake outlines (GDW) within 3 km of the dam
        try:
            from ris import catalog
            polys = catalog._polygons()
            cand = polys[polys.geometry.intersects(line_ll.buffer(0.03))]
            for g in cand.geometry:
                pu = stransform(fwd, g.buffer(0))
                if pu.area > area:
                    best, area = pu, pu.area
        except Exception:  # noqa: BLE001
            pass
    if best is None:
        return None, 0.0
    line = stransform(fwd, line_ll)
    near = best.intersection(line.buffer(2000))
    if near.is_empty:
        near = best
    p = near.representative_point()
    return stransform(back, p), area / 1e6


SEGS = {}   # toe pieces for the dam being run (set in run)


def _s1_one(it, bbox, toe, ctrl):
    vv, tr, crs = read("sentinel-1-rtc", it["assets"]["vv"]["href"], bbox)
    vh, tr2, _ = read("sentinel-1-rtc", it["assets"]["vh"]["href"], bbox)
    if vh.shape != vv.shape:
        return None
    with np.errstate(divide="ignore", invalid="ignore"):
        vvd, vhd = 10 * np.log10(vv), 10 * np.log10(vh)
    # valid land pixels: data present and not open water / radar shadow (VV below -20 dB)
    ok = np.isfinite(vvd) & np.isfinite(vhd) & (vv > 0) & (vh > 0) & (vvd > -20)
    mt, mc = mask_of(toe, tr, crs, vv.shape), mask_of(ctrl, tr, crs, vv.shape)
    if mt.sum() == 0 or (mt & ok).sum() < 10 or (mc & ok).sum() < 30 or ok[mt].mean() < 0.7:
        return None
    p = it["properties"]
    r = {"date": p["datetime"][:10], "orbit": p.get("sat:orbit_state"), "rel_orbit": p.get("sat:relative_orbit"),
         "toe_vv": float(np.median(vvd[mt & ok])), "ctrl_vv": float(np.median(vvd[mc & ok])),
         "toe_vh": float(np.median(vhd[mt & ok])), "ctrl_vh": float(np.median(vhd[mc & ok])),
         "n_toe": int((mt & ok).sum()), "n_ctrl": int((mc & ok).sum())}
    r["diff_vv"] = r["toe_vv"] - r["ctrl_vv"]
    r["diff_vh"] = r["toe_vh"] - r["ctrl_vh"]
    for k, v in enumerate(seg_stats(vhd, ok, SEGS.get("toe", []), tr, crs, vv.shape, r["ctrl_vh"])):
        r[f"seg{k:02d}_vh"] = v   # per toe piece: a local wet patch
    return r


def _lst_one(it, bbox, toe, ctrl):
    st, tr, crs = read("landsat-c2-l2", it["assets"]["lwir11"]["href"], bbox)
    qa, _, _ = read("landsat-c2-l2", it["assets"]["qa_pixel"]["href"], bbox)
    if qa.shape != st.shape:
        return None
    q = qa.astype(np.int64)
    bad = (q & 0b11111) != 0  # fill(0), dilated cloud(1), cirrus(2), cloud(3), cloud shadow(4)
    water = (q & (1 << 7)) != 0
    ok = (st > 0) & ~bad & ~water & (q > 0)
    k = st * 0.00341802 + 149.0
    mt, mc = mask_of(toe, tr, crs, st.shape), mask_of(ctrl, tr, crs, st.shape)
    if mt.sum() == 0 or (mt & ok).sum() < 10 or (mc & ok).sum() < 30 or ok[mt].mean() < 0.7:
        return None
    p = it["properties"]
    r = {"date": p["datetime"][:10], "platform": p.get("platform"), "cloud": p.get("eo:cloud_cover"),
         "toe": float(np.median(k[mt & ok])), "control": float(np.median(k[mc & ok])),
         "n_toe": int((mt & ok).sum()), "n_ctrl": int((mc & ok).sum())}
    r["diff"] = r["toe"] - r["control"]
    return r


def _run_many(fn, its, bbox, toe, ctrl):
    def safe(it):
        try:
            return fn(it, bbox, toe, ctrl)
        except Exception as e:  # noqa: BLE001
            print("  skip", it["id"], type(e).__name__, str(e)[:100], flush=True)
            return None
    with ThreadPoolExecutor(WORKERS) as ex:
        return [r for r in ex.map(safe, its) if r]


def _yearly(df, col, label):
    y = df.groupby(df.date.dt.year)[col].median().round(3)
    y = y.to_frame() if isinstance(y, pd.Series) else y
    y["scenes"] = df.groupby(df.date.dt.year).size()
    print(label)
    print(y.to_string(), flush=True)


def run(name, way_id, event, start="2016-01-01"):
    line = dam_line(way_id)
    up, a_km2 = lake_point(line)
    if up is None:
        from leak_test import s2_water_point      # last resort for any dam: Sentinel-2 water pixels
        up = s2_water_point(line, end=event)
        if up is None:
            print(name, "no lake found near the dam (map, catalogue or Sentinel-2): cannot tell the lake side")
            return
        print(f"{name}: lake side from Sentinel-2 water pixels", flush=True)
    if line.is_closed:                              # dam mapped as a closed loop: use its downstream face
        from leak_test import downstream_face
        line = downstream_face(line, up)
    print(f"{name}: dam {line.length * 111:.2f} km (approx), lake point {up.y:.5f},{up.x:.5f} "
          f"(OSM water {a_km2:.1f} km2)", flush=True)
    toe, ctrl = zones(line, up)
    SEGS["toe"] = toe_segments(line, toe)
    print(f"  toe cut into {len(SEGS['toe'])} pieces of ~150 m", flush=True)
    bbox = list(line.buffer(0.02).bounds)
    OUT.mkdir(parents=True, exist_ok=True)

    # 1. Sentinel-1 radar
    its = dry_items("sentinel-1-rtc", bbox, start, event)
    if its:
        dirs = pd.Series([i["properties"].get("sat:orbit_state") for i in its]).value_counts()
        keep = dirs.index[0]
        its = [i for i in its if i["properties"].get("sat:orbit_state") == keep]
        print(f"  S1: {dict(dirs)} dry-season scenes; using {keep} ({len(its)})", flush=True)
        df = pd.DataFrame(_run_many(_s1_one, its, bbox, toe, ctrl))
    else:
        df = pd.DataFrame()
    df.to_csv(OUT / f"{name}_s1.csv", index=False)
    if len(df):
        df["date"] = pd.to_datetime(df.date)
        _yearly(df, ["diff_vv", "diff_vh"], f"{name} (event {event}): S1 toe minus control, dB (higher = wetter):")
    else:
        print(name, "S1: no usable scenes")

    # 2. Landsat 8/9 surface temperature
    its = dry_items("landsat-c2-l2", bbox, start, event,
                    {"platform": {"in": ["landsat-8", "landsat-9"]}, "eo:cloud_cover": {"lt": 60}})
    print(f"  Landsat: {len(its)} dry-season scenes", flush=True)
    df = pd.DataFrame(_run_many(_lst_one, its, bbox, toe, ctrl))
    df.to_csv(OUT / f"{name}_lst.csv", index=False)
    if len(df):
        df["date"] = pd.to_datetime(df.date)
        _yearly(df, ["diff"], f"{name} (event {event}): Landsat toe minus control, K (lower = cooler/wetter):")
    else:
        print(name, "Landsat: no usable scenes")


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]), sys.argv[3], *(sys.argv[4:5]))
