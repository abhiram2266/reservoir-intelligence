"""Feasibility: does the dry reservoir floor rise between repeat ICESat-2 passes on the same track?
Pairs ATL08 ground points (dry, same reference track) from different years within R metres; floor points are
inside the reservoir's depth-map footprint; control points are dry land outside it (should show no change)."""
import sys
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

sys.path.insert(0, r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence")
from ris import depthmap  # noqa: E402

R = 20.0   # max horizontal distance between paired points (m)


def inside(g, lon, lat):
    d = g["depth"]
    r = ((g["bbox"][3] - lat) / g["step"]).astype(int)
    c = ((lon - g["bbox"][0]) / g["step"]).astype(int)
    ok = (r >= 0) & (c >= 0) & (r < d.shape[0]) & (c < d.shape[1])
    out = np.zeros(len(lon), bool)
    out[ok] = ~np.isnan(d[r[ok], c[ok]])
    near = np.zeros(len(lon), bool)
    near[ok] = True
    return out, near


def run(rid):
    g = depthmap.load(rid)
    d = pd.read_parquet(rf"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence\data\icesat2\{rid}.parquet")
    d = d[(d.segment_watermask == 0) & (d.n_te_photons >= 20) & (d.h_te_m < 1e4)].copy()
    d["rgt"] = d.granule.str.extract(r"ATL08_\d{14}_(\d{4})")[0]
    d["year"] = pd.to_datetime(d.time).dt.year
    d["in_res"], d["in_box"] = inside(g, d.lon.values, d.lat.values)
    lat0 = np.radians(d.lat.mean())
    d["x"] = d.lon * 111320 * np.cos(lat0)
    d["y"] = d.lat * 110540
    rows = []
    for rgt, t in d.groupby("rgt"):
        years = sorted(t.year.unique())
        for i, y1 in enumerate(years):
            for y2 in years[i + 1:]:
                a, b = t[t.year == y1], t[t.year == y2]
                tree = cKDTree(b[["x", "y"]].values)
                dist, j = tree.query(a[["x", "y"]].values, distance_upper_bound=R)
                m = np.isfinite(dist)
                if m.sum() < 5:
                    continue
                aa, bb = a[m], b.iloc[j[m]]
                dz = bb.h_te_m.values - aa.h_te_m.values
                flat = (aa.terrain_slope.abs().values < 0.05)
                for zone, sel in (("floor", aa.in_res.values), ("land", ~aa.in_res.values & aa.in_box.values)):
                    s = sel & flat & (np.abs(dz) < 15)
                    if s.sum() >= 5:
                        rows.append({"rgt": rgt, "y1": y1, "y2": y2, "zone": zone, "n": int(s.sum()),
                                     "dz_med": float(np.median(dz[s])), "rate_m_yr": float(np.median(dz[s]) / (y2 - y1)),
                                     "mad": float(np.median(np.abs(dz[s] - np.median(dz[s]))))})
    r = pd.DataFrame(rows)
    out = {"rid": rid}
    for z in ("floor", "land"):
        q = r[r.zone == z] if len(r) else r
        out[f"{z}_n"] = int(q.n.sum()) if len(q) else 0
        out[f"{z}_pairs"] = len(q)
        out[f"{z}_rate"] = float(np.average(q.rate_m_yr, weights=q.n)) if len(q) else np.nan
        out[f"{z}_rate_med"] = float(q.rate_m_yr.median()) if len(q) else np.nan
    return out, r


if __name__ == "__main__":
    res, allp = [], []
    for rid in sys.argv[1:]:
        try:
            o, r = run(rid)
            res.append(o)
            if len(r):
                allp.append(r.assign(rid=rid))
        except Exception as e:  # noqa: BLE001
            print(rid, "error", type(e).__name__, str(e)[:80])
    t = pd.DataFrame(res)
    t.to_csv(sys.argv[0].replace(".py", "_summary.csv"), index=False)
    if allp:
        pd.concat(allp).to_csv(sys.argv[0].replace(".py", "_pairs.csv"), index=False)
    print(t[t.floor_n > 0].round(3).to_string(index=False))
    print("dams with floor pairs:", (t.floor_n > 0).sum(), "of", len(t), " with >=100 floor points:", (t.floor_n >= 100).sum())
