"""Stretch the level range seen since 2023 to the lake's long-run range with the JRC water-frequency map (1984-2021):
area wet >= t1 % of the time ~ full lake, area wet >= t2 % ~ lowest lake; the area-level curve turns those areas into levels.
t1, t2 and the slice share are chosen on dams with official levels, leave-one-dam-out. NO sonar survey is used here."""
import sys, warnings; warnings.filterwarnings("ignore")
from range_from_space import *
from itertools import product
T1, T2, CS = (1, 2, 5, 10, 20), (70, 80, 90, 95, 98), (0, .1, .2, .3)
def occ_areas(o, z, lat0, st):
    lat = np.linspace(lat0, lat0 - st * o.shape[0], o.shape[0])[:, None]; px = np.broadcast_to((st * 111.32) ** 2 * np.cos(np.radians(lat)), o.shape); return {t: float(px[z & (o >= t)].sum()) for t in T1 + T2}
def thin(rid):
    w, a = store.read_df(rid, "swot_levels", ["date"]), store.read_df(rid, "water", ["date"])
    if w is None or len(w) < 12 or a is None: return None
    a = a[(a.date >= "2023-03-01") & (a.clear_frac >= .9) & (a.sensor == "S2")].sort_values("date"); a["date"] = a.date.astype("datetime64[ns]"); w["date"] = w.date.astype("datetime64[ns]")
    z = pd.merge_asof(a[["date", "area_km2"]], w.sort_values("date")[["date", "level_m"]], on="date", direction="nearest", tolerance=pd.Timedelta(days=3)).dropna().sort_values("level_m")
    return z.iloc[np.unique(np.linspace(0, len(z) - 1, min(30, len(z))).round().astype(int))] if len(z) >= 15 else None
def stretch(p, A, t1, t2, c):
    """usable volume with the range stretched to the long-run full and low areas (never shrunk; at most 60 % / 80 % of the seen range added)"""
    x = seen(p)
    if x is None: return None
    h = x["hi"] - x["lo"]; f = storage.fit_curve(p.level_m.values, p.area_km2.values); up = max(float(np.polyval(np.polyder(f.coef), x["hi"])), (x["a_hi"] - x["a_lo"]) / h * .5); dn = max(float(np.polyval(np.polyder(f.coef), x["lo"])), (x["a_hi"] - x["a_lo"]) / h * .3)
    e = min(max(A[t1] - x["a_hi"], 0) / up, .6 * h) if t1 else 0; b = min(max(x["a_lo"] - A[t2], 0) / dn, .8 * h) if t2 else 0
    ah = x["a_hi"] + e * up; al = max(x["a_lo"] - b * dn, 0); return x["v"] + e * (x["a_hi"] + ah) / 2 + b * (x["a_lo"] + al) / 2 + c * (h + e + b) * al * .7, x, (h + e + b)
if __name__ == "__main__":
    q = pd.read_csv(ROOT / "data/benchmark/sat_quality.csv"); q = q[(q.cover >= .8) & (q.frl - q.mddl < 150)]
    def f(r):
        p = thin(r.rid); D = ROOT / "data/results" / r.rid
        if p is None or not (D / "occurrence.npz").exists() or not (D / "depth_raw.npz").exists(): return None
        o = np.load(D / "occurrence.npz")["occ"]; g = np.load(D / "depth_raw.npz")
        if o.shape != g["zone"].shape: return None
        A = occ_areas(o, g["zone"] > 0, float(g["bbox"][3]), float(g["step"])); x = seen(p)
        if x is None or x["rho"] < .8: return None
        G = {("base",): x["v"] + .24 * (x["hi"] - x["lo"]) * x["a_lo"] * .7}
        for t1, t2, c in product((0,) + T1, (0,) + T2, CS): G[t1, t2, c] = stretch(p, A, t1, t2, c)[0]
        return dict(rid=r.rid, cap=r.cap, ref=r.slive, low=x["a_lo"] / x["a_hi"], G=G)
    R = [x for x in ThreadPoolExecutor(8).map(f, list(q.itertuples())) if x]; E = pd.DataFrame([{k: abs(v / r["ref"] - 1) * 100 for k, v in r["G"].items()} for r in R]); low = np.array([r["low"] for r in R])
    for lab, k in (("all dams with levels and images that agree", low < 9), ("drawn down well (rule of the failed test)", low < .45), ("never seen low since 2023", low >= .45)):
        e = E[k].reset_index(drop=True); g = e.drop(columns=[("base",)]) if ("base",) in e else e.drop(columns=["base"]); base = e.iloc[:, 0]; pick = [g.clip(upper=40).drop(i).mean().idxmin() for i in range(len(e))]; loo = np.array([g.loc[i, [p]].iloc[0] for i, p in enumerate(pick)])
        print(f"{lab}: n={len(e)} usable-space miss, failed-test method: median {base.median():.1f}% mean {base.mean():.1f}% 90th {base.quantile(.9):.0f}% -> stretched: median {np.median(loo):.1f}% mean {loo.mean():.1f}% 90th {np.quantile(loo, .9):.0f}% | most chosen {pd.Series(pick).mode()[0]}")
