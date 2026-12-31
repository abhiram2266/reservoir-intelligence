"""Silt answer with the seen-water floor (rule in docs/paper/gap1_results.md). usage: floor_test.py <score csv from score_snapshot.py>"""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import norm, spearmanr
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, satsilt, storage  # noqa: E402
S = pd.read_csv(sys.argv[1]); facts = catalog.dam_facts(); R = []
for r in S.itertuples():
    new, floor, why = r.est, None, ""
    p = satsilt.pairs(r.rid)
    if r.fixed: why = "already corrected"
    elif (facts.get(int(r.rid[4:])) or {}).get("cap_reason") == "too large": why = "capacity too large"
    elif p is None or not len(p): why = "no pairs"
    else:
        p = p[p.date.dt.year >= p.date.dt.year.max() - 9]; lo, hi = p.level_m.quantile([.02, .98])
        if len(p) < 20 or hi - lo < 2 or spearmanr(p.level_m, p.area_km2)[0] < .8: why = "weak levels"
        else:
            c = storage.fit_curve(p.level_m.to_numpy(), p.area_km2.to_numpy())
            if c is None: why = "no curve"
            else:
                floor = c.volume(lo, hi) / r.cap
                if floor > 1.05: why = "floor above starting capacity"
                else:
                    F = satsilt._F; lp = -.5 * ((np.log(F) - np.log(min(r.est / r.cap, .95))) / satsilt.TAU) ** 2 + norm.logcdf((1 - F - floor) / satsilt.SIGMA)
                    new = min(r.est, float(F[np.argmax(lp)] * r.cap))
    R.append(dict(rid=r.rid, name=r.name, surveyed=r.surveyed, truth=r.truth, cap=r.cap, est=r.est, new=new, floor=floor, why=why))
d = pd.DataFrame(R); d["moved"] = d.new < .99 * d.est; d.to_csv("D:/ris-tools/floor_test.csv", index=False)
print(d.why.value_counts().to_dict(), "| touched", d.moved.sum(), "of", len(d), "| surveyed", (d.moved & d.surveyed).sum())
x = d[d.surveyed]; t = x[x.moved]; L = lambda e, q: np.abs(np.log(e / q.truth)); M = lambda e, q: (e / q.truth - 1).abs() * 100  # noqa: E731
print(f"touched: better {(L(t.new, t) < L(t.est, t)).sum()} worse {(L(t.new, t) > L(t.est, t)).sum()}, mean log {L(t.est, t).mean():.3f} -> {L(t.new, t).mean():.3f}, median {M(t.est, t).median():.1f} -> {M(t.new, t).median():.1f} %")
print(f"all {len(x)} surveyed: median {M(x.est, x).median():.1f} -> {M(x.new, x).median():.1f} %, mean log {L(x.est, x).mean():.3f} -> {L(x.new, x).mean():.3f}")
print(t[["rid", "name", "cap", "truth", "est", "new", "floor"]].round(2).to_string(index=False)); print("flagged:", d[d.why == "floor above starting capacity"][["rid", "name", "floor"]].round(2).values.tolist())
