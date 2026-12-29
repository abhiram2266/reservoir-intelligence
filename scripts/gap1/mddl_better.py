"""Lowest usable level (MDDL) for dams whose bulletin does not give it. Truth = MDDL published by the CEA (no sonar survey involved).
From the weekly (level, usable water) records: find L0 where usable water = 0. Records are cut below a given share of the full usable
volume to imitate dams that are never seen low. Methods: a line through the lowest records; S = k (L - L0)^b with b free; b tied to a prior."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store  # noqa: E402
def table(rid, both=True):
    out = []
    w = store.read_df(rid, "cwc_weekly", ["date"])
    if w is not None and len(w): out.append(pd.DataFrame(dict(L=w.level_m, S=w.live_bcm * 1000)))
    if both:
        o = store.read_df(rid, "official_daily", ["date"])
        if o is not None and "live_storage_mcm" in o: out.append(pd.DataFrame(dict(L=o.level_m, S=o.live_storage_mcm)))
    if not out: return None
    t = pd.concat(out).dropna(); t = t[t.S > 0]; g = t.groupby(t.L.round(1)).S.agg(["median", "size"]).reset_index(); g.columns = ["L", "S", "n"]
    k = g.S.rolling(7, center=True, min_periods=1).median(); return g[abs(g.S / k - 1) < .1].reset_index(drop=True)
def line(L, S):
    i = np.argsort(L)[:max(6, len(L) // 4)]; b, a = np.polyfit(L[i], S[i], 1); return -a / b
def power(L, S, mu=None, sd=.25):
    """log S = log k + b log(L - L0); L0 by grid search, least absolute deviations; optional prior on b"""
    top = L.max(); rng = top - L.min(); best = (np.inf, None, None)
    for z in L.min() - rng * np.r_[np.linspace(.002, 1.5, 300)]:
        x, y = np.log(L - z), np.log(S); b, a = np.polyfit(x, y, 1); r = y - a - b * x; s2 = max((r ** 2).mean(), 1e-5); n = min(len(L), 40)
        c = .5 * n * np.log(s2) + (0 if mu is None else .5 * ((b - mu) / sd) ** 2)
        if c < best[0]: best = (c, z, b)
    return best[1], best[2]
if __name__ == "__main__":
    q = pd.read_csv(ROOT / "data/benchmark/sat_quality.csv"); R = []; B = []
    T = {r.rid: (r, table(r.rid)) for r in q[q.msrc == "CEA"].itertuples()}; T = {k: v for k, v in T.items() if v[1] is not None and len(v[1]) > 25 and v[0].mddl > 30 and 5 < v[0].frl - v[0].mddl < 120}
    for k, (r, t) in T.items():
        x = np.log(t.L - r.mddl).where(t.L > r.mddl + .5); ok = x.notna(); B.append(np.polyfit(x[ok], np.log(t.S[ok]), 1)[0])
    B = np.array(B); print(len(T), "dams with a published level; curve power b: median", B.mean().round(2), "spread", B.std().round(2))
    for cut in (.05, .15, .25):
        for i, (k, (r, t)) in enumerate(T.items()):
            u = t[t.S >= cut * t.S.max()]; mu = np.delete(B, i).mean(); L, S = u.L.values, u.S.values
            if len(u) < 15: continue
            for m, z in (("line", line(L, S)), ("power, free", power(L, S)[0]), ("power, prior", power(L, S, mu, B.std())[0])): R.append((cut, m, r.name, (z - r.mddl), (z - r.mddl) / (r.frl - r.mddl) * 100))
    R = pd.DataFrame(R, columns=["cut", "method", "dam", "m", "pct"]); print(R.assign(am=R.m.abs(), ap=R.pct.abs()).groupby(["cut", "method"]).agg(n=("m", "size"), bias_m=("m", "median"), miss_m=("am", "median"), miss90=("am", lambda v: v.quantile(.9)), miss_pct=("ap", "median")).round(2).to_string())
    old = pd.read_csv(ROOT / "data/benchmark/gap1_mddl_est.csv").set_index("rid"); print("\nweekly-only dams: old vs new")
    for r in q[q.msrc != "CEA"].itertuples():
        t = table(r.rid)
        if t is None or len(t) < 15: continue
        z, b = power(t.L.values, t.S.values, B.mean(), B.std()); print(f"{r.rid:10s} {r.name[:26]:26s} full {r.frl:7.2f} old {r.mddl:7.2f} new {z:7.2f} diff {z - r.mddl:+6.2f} b {b:.2f} lowest share {t.S.min() / t.S.max():.2f}")
