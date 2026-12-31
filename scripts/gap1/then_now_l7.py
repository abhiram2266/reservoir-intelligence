"""Then / now with one camera: Landsat 7 with scan-line gaps in both periods. No survey read."""
import sys, warnings; warnings.filterwarnings("ignore")
from then_now import OUT, RNG, pairs, ratio
import numpy as np, pandas as pd
m = pd.read_csv(OUT / "match.csv"); m = m[(m.gap.abs() < .3)].sort_values(["rid", "km"]).drop_duplicates("rid"); R = []
rs = lambda x: x.sample(frac=1, replace=True, random_state=int(RNG.integers(1e9)))
def rng(x, y): return max(x.level.quantile(.03), y.level.quantile(.03)), min(x.level.quantile(.97), y.level.quantile(.97))
for r in m.itertuples():
    p = pairs(r.rid, r.id, r.step); y = p.day.dt.year; s7 = p.sensor == "L7"
    o, n = p[s7 & (p.day >= "2003-06-01") & (y <= 2010)], p[s7 & (y >= 2013)]
    if len(o) < 12 or len(n) < 12: continue
    a, b = rng(o, n); full = p.level.quantile(.99) - p.level.quantile(.01)
    if b - a < .4 * full: continue
    x = dict(rid=r.rid, name=r.name, n_old=len(o), n_new=len(n), share=(b - a) / full, years=(n.day.mean() - o.day.mean()).days / 365.25, change=ratio(o, n, a, b) * 100, noise=np.nanstd([ratio(rs(o), rs(n), a, b) for _ in range(60)]) * 100, surveyed=r.surveyed)
    e, l = o[o.day < o.day.quantile(.5)], o[o.day >= o.day.quantile(.5)]; a1, b1 = rng(e, l); x["half_check"] = ratio(e, l, a1, b1) * 100 if b1 > a1 else np.nan   # ~3 years apart: near zero expected
    l5 = p[(p.sensor == "L5") & (y >= 2003) & (y <= 2011)]
    if len(l5) >= 12: a2, b2 = rng(l5, o); x["l5_l7"] = ratio(o, l5, a2, b2) * 100 if b2 > a2 else np.nan
    new = p[(~s7) & (p.sensor != "L5") & (y >= 2017)]; q = p[(~s7) & (p.sensor != "L5") & (y >= 2013) & (y <= 2023)]; a3, b3 = rng(n, q); cam = ratio(n, q, a3, b3); a4, b4 = rng(o, new)
    x["second"] = ((1 + ratio(o, new, a4, b4)) / (1 + cam) - 1) * 100 if b3 > a3 and b4 > a4 else np.nan
    R.append(x)
d = pd.DataFrame(R); d["per_year"] = d.change / d.years; d.to_csv(OUT / "then_now_l7.csv", index=False); print(d.round(2).to_string(index=False))
g = d.dropna(subset=["change"]); print(len(g), "dams (", g.surveyed.sum(), "surveyed ); median change", round(g.change.median(), 2), "%; noise", round(g.noise.median(), 2), "; loss at", (g.change < 0).sum(), "; beyond 2x noise: loss", (g.change < -2 * g.noise).sum(), "gain", (g.change > 2 * g.noise).sum(), "; per year", round(g.per_year.median(), 3), "%")
print("half check median", round(g.half_check.median(), 2), "abs", round(g.half_check.abs().median(), 2), "; L5 vs L7", round(g.l5_l7.median(), 2), "; second reading", round(g.second.median(), 2), "median difference", round((g.second - g.change).abs().median(), 2), "correlation", round(g[["change", "second"]].corr(method="spearman").iloc[0, 1], 2))
