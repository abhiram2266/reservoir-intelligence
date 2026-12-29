"""Lake area on clear Sentinel-2 images near SWOT passes, for surveyed dams not in the app (fresh test). Planetary Computer, processed locally.
Zone = the largest water body connected to the dam's mapped outline on any image (outline box + 3 km), so no level or survey is used.
Per dam: up to N images (tile cloud < 10 %, within 3 days of a pass), spread evenly over the levels seen. usage: fresh_areas.py N [workers]"""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import numpy as np, pandas as pd, requests
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from scipy import ndimage as N
from sharp_area import three, test
from ris import catalog, pc
D = ROOT / "data/benchmark/fresh"
def dates(bb):
    out, body = [], {"collections": ["sentinel-2-l2a"], "bbox": bb, "datetime": "2023-03-01T00:00:00Z/2026-12-29T00:00:00Z", "limit": 500, "query": {"eo:cloud_cover": {"lt": 10}}}
    while body:
        for k in range(4):
            try: j = requests.post(pc.STAC, json=body, headers=pc.H, timeout=90).json(); j["features"]; break
            except Exception: time.sleep(4 * (k + 1))
        out += [i["properties"]["datetime"][:10] for i in j["features"]]; n = [l for l in j.get("links", []) if l["rel"] == "next"]; body = n[0].get("body") if n else None
    return pd.DataFrame({"date": pd.to_datetime(sorted(set(out))).astype("datetime64[ns]")})
def dam(g, n):
    f = D / f"pairs_{g}.csv"
    if f.exists(): return g, "cached", 0
    try:
        from rasterio.features import rasterize; from rasterio.warp import transform_geom
        lv = pd.read_csv(D / f"levels_{g}.csv", parse_dates=["date"]); 
        if len(lv) < 12: return g, "too few levels", 0
        lv["date"] = lv.date.astype("datetime64[ns]"); r = catalog.get_reservoir(g); x0, y0, x1, y1 = r.polygon.bounds; bb = [x0 - .03, y0 - .03, x1 + .03, y1 + .03]
        m = pd.merge_asof(dates(bb), lv.sort_values("date")[["date", "level_m"]], on="date", direction="nearest", tolerance=pd.Timedelta(days=3)).dropna().sort_values("level_m")
        if len(m) < 10: return g, f"only {len(m)} image-level matches", 0
        pick = m.iloc[np.unique(np.linspace(0, len(m) - 1, min(n, len(m))).round().astype(int))]; res = max(20., ((x1 - x0 + .06) * 105e3 * (y1 - y0 + .06) * 111e3 / 4e6) ** .5); S = []
        def shot(d):
            try: b, clear, crs, tr = three(bb, str(d.date.date()), res)
            except Exception: return None
            return d, test(b["green"], b["nir"], b["swir1"], clear, clear)[3], clear, crs, tr
        with ThreadPoolExecutor(6) as e2: S = [s for s in e2.map(shot, pick.itertuples()) if s]
        if len(S) < 8: return g, "images unreadable", 0
        poly = rasterize([transform_geom("EPSG:4326", S[0][3], r.polygon.__geo_interface__)], S[0][1].shape, transform=S[0][4], all_touched=True).astype(bool); w = np.sum([s[1] for s in S], 0) >= 2; lab, _ = N.label(w, np.ones((3, 3))); ids = np.unique(lab[poly & w]); zone = np.isin(lab, ids[ids > 0]); px = res * res / 1e6
        pd.DataFrame([dict(date=s[0].date.date(), level_m=s[0].level_m, area_km2=round((s[1] & zone).sum() * px, 4), seen=round((s[2] & zone).sum() / max(zone.sum(), 1), 3), zone_km2=round(zone.sum() * px, 3), gdw_km2=r.attrs.get("area_skm"), res=res) for s in S]).to_csv(f, index=False); return g, "ok", len(S)
    except Exception as e: return g, f"{type(e).__name__} {str(e)[:80]}", 0
if __name__ == "__main__":
    n, k = int(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 8; G = [int(f.stem.split("_")[1]) for f in D.glob("levels_*.csv")]; G = [int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else G; t = time.time()
    with ThreadPoolExecutor(k) as ex:
        for f in as_completed([ex.submit(dam, g, n) for g in G]): print(*f.result(), round(time.time() - t), flush=True)
