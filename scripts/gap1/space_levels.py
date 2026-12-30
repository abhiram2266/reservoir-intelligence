"""Full and lowest usable level from space. Plan: docs/paper/gap1_results.md. usage: space_levels.py design | locked. No survey used."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import levels, satsilt, storage, store  # noqa: E402
def load(want):
    z = pd.read_csv("D:/ris-tools/zero_gap.csv"); z = z[z.gap.abs() < 6].reset_index(drop=True); out = []
    for i, r in z.iterrows():
        if int(r.rid[4:]) % 2 != want: continue
        full, low = satsilt.levels(r.rid); p = store.read_df(r.rid, "pairs", ["date"]); w = store.read_df(r.rid, "water", ["date"]); s = store.read_df(r.rid, "swot_levels", ["date"])
        if not full or low is None or not low < full or r.rid in satsilt._found(): continue
        t = storage.live_capacity(p[p.date.dt.year >= p.date.dt.year.max() - 9], low, full, n_boot=1)
        if not t: continue
        s = s[["date", "level_m"]].dropna().sort_values("date").assign(source="SWOT"); s["level_m"] -= np.median(np.delete(z.gap.values, i)); q = levels.pair_with_areas(w, s)
        if q is None or len(q) < 12: continue
        a = store.read_json(r.rid, "reservoir")["attrs"]; w = w[w.date.dt.year >= w.date.dt.year.max() - 9]
        out.append(dict(rid=r.rid, name=r["name"], full=full, low=low, truth=t["live_mcm"], q=q, hi=q.level_m.quantile(.99), lo=q.level_m.quantile(.01), a_hi=w.area_km2.quantile(.98), a_lo=w.area_km2.quantile(.02), dam_h=a.get("dam_hgt_m") or np.nan))
    return out
def curve(d):
    """monotone area -> level from the SWOT pairs"""
    b = d["q"].sort_values("area_km2"); L = np.maximum.accumulate(b.level_m.rolling(9, center=True, min_periods=3).median().values); return b.area_km2.values, L
def volume(d, lo, hi):
    """usable space between two levels: measured where seen, the curve's end slope outside"""
    c = storage.fit_curve(d["q"].level_m.to_numpy(float), d["q"].area_km2.to_numpy(float))
    if c is None or not hi > lo: return np.nan
    m, e = storage._split_volume(c, lo, hi, d["lo"], d["hi"]); return m + e
def show(name, D, lo, hi):
    v = np.array([volume(d, a, b) / d["truth"] - 1 for d, a, b in zip(D, lo, hi)]) * 100; ok = np.isfinite(v); a = abs(v[ok])
    print(f"{name:52s} n {ok.sum():3d} median {np.median(a):5.1f} 90th {np.quantile(a, .9):5.1f} bias {np.median(v[ok]):+5.1f}"); return v
if __name__ == "__main__" and sys.argv[1] == "design":
    D = load(0); A = lambda k: np.array([d[k] for d in D], float); full, low, hi, lo, H = A("full"), A("low"), A("hi"), A("lo"), A("dam_h"); print(len(D), "design dams; dam height known", np.isfinite(H).sum())
    print("full - highest seen", pd.Series(full - hi).describe().round(2).to_dict()); print("lowest seen - low", pd.Series(lo - low).describe().round(2).to_dict())
    r = (full - low) / H; print("usable depth / dam height", pd.Series(r).describe().round(2).to_dict()); s = (hi - lo) / (full - low); print("seen range / usable depth", pd.Series(s).describe().round(2).to_dict())
    loo = lambda x: np.array([np.nanmedian(np.delete(x, i)) for i in range(len(x))])
    show("official levels", D, low, full); show("official low, highest seen as full", D, low, hi); show("lowest seen as low, official full", D, lo, full); show("seen range only", D, lo, hi)
    k = loo(r); low_h = hi - k * H; show("full = seen; low = full - k x dam height", D, np.where(np.isfinite(low_h), low_h, lo), hi)
    show("low = lower of seen and k x height", D, np.fmin(low_h, lo), hi); show("low = mean of seen and k x height", D, np.nanmean([low_h, lo], 0), hi)
    g = loo(s); show("range stretched below by the usual share", D, hi - (hi - lo) / g, hi)
    up = np.array([np.interp(d["a_hi"], *curve(d)) for d in D]); dn = np.array([np.interp(d["a_lo"], *curve(d)) for d in D]); show("10-year area extremes through the curve", D, dn, np.fmax(up, hi))
    show("10-year extremes, low = lower with k x height", D, np.fmin(low_h, dn), np.fmax(up, hi))
