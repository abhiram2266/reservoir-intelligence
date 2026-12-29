"""River water counted as lake: water inside the zone that stands higher than the lake level is the inflowing river, not stored water.
Rule fixed before any score was seen: JRC occurrence >= 75 % and ground/water height > lake level + 3 m in BOTH free height maps
(Copernicus GLO-30, NASADEM Feb-2000).
The maps show the lake's own surface on their survey day as a flat plate (dem_lake_level); below it a river cannot be told from the lake,
so only water above the plate is counted: a lower bound. Output: river area (km2) as a function of lake level, per dam -> data/benchmark/river_water.json"""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
OUT = ROOT / "data/benchmark/river_water.json"; OCC, MARGIN = 75, 3.0
def one(r):
    try:
        import rasterio, requests; from rasterio.warp import Resampling; from rasterio.vrt import WarpedVRT; from rasterio.transform import from_origin; from ris import pc
        D = ROOT / "data/results" / r.rid; o = np.load(D / "occurrence.npz")["occ"]; q = np.load(D / "depth_raw.npz"); z = q["zone"] > 0; w, s, e, n = q["bbox"]; st = float(q["step"]); tr = from_origin(w, n, st, st)
        if o.shape != z.shape: return r.rid, "grid"
        def dem(coll, asset):
            f = requests.post(pc.STAC, json={"collections": [coll], "bbox": [w, s, e, n], "limit": 50}, headers=pc.H, timeout=60).json()["features"]; out = np.full(z.shape, np.nan, np.float32)
            for it in f:
                with rasterio.open(it["assets"][asset]["href"] + "?" + pc._token(coll)) as src, WarpedVRT(src, crs="EPSG:4326", transform=tr, width=z.shape[1], height=z.shape[0], nodata=-9999, resampling=Resampling.nearest) as v: a = v.read(1).astype(np.float32)
                out = np.where(np.isnan(out) & (a > -500) & (a != 0), a, out)
            return out
        with ThreadPoolExecutor(2) as ex: h = np.fmin(*ex.map(lambda a: dem(*a), (("cop-dem-glo-30", "data"), ("nasadem", "elevation"))))
        lat = np.linspace(n, s, z.shape[0], endpoint=False)[:, None]; px = np.broadcast_to((st * 111.32) ** 2 * np.cos(np.radians(lat)), z.shape); k = z & (o >= OCC) & np.isfinite(h); lake = float(np.bincount(np.clip(np.round(h[k & (h < r.frl + 3)]), 0, 9000).astype(int)).argmax()); L = np.linspace(r.mddl, r.frl, 25)
        return r.rid, dict(dem_lake_level=lake, level=L.round(2).tolist(), river_km2=[round(float(px[k & (h > max(v, lake) + MARGIN)].sum()), 3) for v in L])
    except Exception as x: return r.rid, f"{type(x).__name__} {str(x)[:80]}"
if __name__ == "__main__":
    from concurrent.futures import as_completed
    q = pd.read_csv(ROOT / "data/benchmark/sat_quality.csv"); done = json.load(open(OUT)) if OUT.exists() else {}; t = time.time()
    J = [r for r in q.itertuples() if not isinstance(done.get(r.rid), dict)]; J.sort(key=lambda r: not (r.impl <= 1 and r.cover >= .8))   # dams the app corrects first
    with ThreadPoolExecutor(16) as ex:
        for f in as_completed([ex.submit(one, r) for r in J]): a, b = f.result(); done[a] = b; json.dump(done, open(OUT, "w"))
    print(round(time.time() - t), "s; ok", sum(isinstance(v, dict) for v in done.values()), "of", len(q)); print({k: v for k, v in done.items() if not isinstance(v, dict)})
