"""Re-measure lake area on the same Sentinel-2 images with sharper methods (Planetary Computer, processed locally, no Earth Engine).
Is the satellite's usable-space error a shoreline problem? Per dam: up to N clear images spread over the usable level range.
Areas in km2, inside the same possible-water zone as the app:
  a30 the app's water test on 30 m pixels | a10 same at 10 m | f10 10 m, part-water edge pixels counted as fractions
  n10 NDWI (native 10 m bands) with its own Otsu threshold | wide a10 + shallow / plant-covered water within 100 m of open water
  hid share of the zone hidden. Cached line by line. usage: sharp_area.py ids N [workers]"""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from scipy import ndimage as N
from ris import pc, satsilt, store
OUT = ROOT / "data/benchmark/sharp_area.jsonl"
def three(bb, day, res):
    its = pc.items("S2", bb, day); crs, tr, W, H = pc.grid(bb, res); b = {k: np.zeros((H, W), np.float32) for k in ("green", "nir", "swir1")}; valid = np.zeros((H, W), bool); clear = valid.copy()
    for it in sorted(its, key=lambda i: i["properties"].get("eo:cloud_cover", 100)):
        a = it["assets"]; qa = pc._read(a["SCL"]["href"], "sentinel-2-l2a", crs, tr, W, H, True); new = (qa > 0) & ~valid
        if not new.any(): continue
        off = 1000. if str(it["properties"].get("s2:processing_baseline", "00.00")) >= "04.00" else 0.
        with ThreadPoolExecutor(3) as ex:
            for k, x in zip(b, ex.map(lambda k: pc._read(a[pc.S2[k]]["href"], "sentinel-2-l2a", crs, tr, W, H, False), b)): b[k][new] = ((x.astype(np.float32) - off) / 1e4)[new]
        valid |= new; clear |= new & ~np.isin(qa, [1, 9])     # images were already picked as >= 97 % clear by Cloud Score+; SCL calls muddy water shadow or cloud
    return b, clear, crs, tr
nd = lambda a, b: np.where(np.abs(a + b) > 1e-6, (a - b) / np.where(np.abs(a + b) > 1e-6, a + b, 1), 0)
def test(g, n, s, use, z):
    m, q = nd(g, s), nd(g, n); t = float(np.clip(pc._otsu(m[use]), -.3, .3)); return m, q, t, ((m > t) | ((q > .2) & (n < .03))) & z
def one(job):
    rid, r = job; o = dict(rid=rid, date=str(r.date.date()), level=float(r.level_m), app=float(r.area_km2)); t0 = time.time()
    try:
        from rasterio.features import rasterize; from rasterio.warp import transform_geom
        zi = store.read_json(rid, "zone"); bb = zi["bbox"]; km2 = (bb[2] - bb[0]) * 105 * (bb[3] - bb[1]) * 111; res = max(10., (km2 * 1e6 / 1.5e7) ** .5); b, clear, crs, tr = three(bb, o["date"], res)
        z = rasterize([transform_geom("EPSG:4326", crs, zi["geojson"])], b["nir"].shape, transform=tr).astype(bool); ring = N.binary_dilation(z, iterations=int(1000 / res / 4) * 4 // 1) if z.size < 4e6 else N.uniform_filter(z.astype(np.float32), int(2000 / res)) > 0
        g, n, s = b["green"], b["nir"], b["swir1"]; px = res * res / 1e6; m, q, t, w = test(g, n, s, ring & clear, z & clear); use = ring & clear
        wm, lm = np.median(m[w & (m > t)]), np.median(m[use & ~w]); st = np.ones((3, 3), bool); near, inner = N.binary_dilation(w, st), N.binary_erosion(w, st); e = near & ~inner & z & clear
        tn = float(np.clip(pc._otsu(q[use]), -.2, .3)); k = max(1, round(30 / res)); h, v = (d // k * k for d in z.shape); B = lambda x: x[:h, :v].astype(np.float32).reshape(h // k, k, v // k, k).mean((1, 3))
        _, _, _, w3 = test(B(g), B(n), B(s), B(use) > .5, (B(z) > .5) & (B(clear) > .5)); far = N.uniform_filter(w.astype(np.float32), int(200 / res) | 1) > .02
        o.update(res=res, a10=w.sum() * px, f10=(inner & w).sum() * px + np.clip((m[e] - lm) / (wm - lm), 0, 1).sum() * px, n10=((q > tn) & z & clear).sum() * px, a30=w3.sum() * px * k * k,
                 wide=(w | (far & z & clear & ((q > -.1) | (m > -.1)) & (s < .12))).sum() * px, hid=1 - (z & clear).sum() / z.sum())
    except Exception as x: o["error"] = f"{type(x).__name__} {str(x)[:100]}"
    o["sec"] = round(time.time() - t0, 1); return {k: float(v) if isinstance(v, np.generic) else v for k, v in o.items()}
if __name__ == "__main__":
    ids, n = sys.argv[1].split(","), int(sys.argv[2]); done = {(x["rid"], x["date"]) for x in map(json.loads, open(OUT)) if "error" not in x} if OUT.exists() else set(); J = []
    for rid in ids:
        fr, lo = satsilt.levels(rid); p = store.read_df(rid, "pairs", ["date"]); p = p[(p.sensor == "S2") & (p.clear_frac >= .97) & (p.date.dt.year >= p.date.dt.year.max() - 6) & p.level_m.between(lo - .5, fr + .5)].sort_values("level_m")
        q = [p.iloc[int((p.level_m - v).abs().values.argmin())] for v in np.linspace(p.level_m.min(), p.level_m.max(), n)]; J += [(rid, r) for r in {x.date: x for x in q}.values() if (rid, str(r.date.date())) not in done]
    J.sort(key=lambda j: str(j[1].date)[::-1]); print(len(J), "images", flush=True)
    with ThreadPoolExecutor(int(sys.argv[3]) if len(sys.argv) > 3 else 6) as ex, open(OUT, "a") as f:
        for o in ex.map(one, J): f.write(json.dumps(o) + "\n"); f.flush()
    print("done", flush=True)
