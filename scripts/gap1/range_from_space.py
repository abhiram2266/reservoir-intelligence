"""Usable capacity today WITHOUT the official full / lowest levels: take the highest and lowest level seen, add the slice usually missed.
Proof uses no sonar survey: on dams whose levels are official (CEA) or from the CWC bulletin, hide them, keep only images from the SWOT era
(from 2023-07, like dams that have nothing else), and compare with the usable capacity from the full record and official levels."""
import sys, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); from ris import storage, store
def seen(p, n_boot=1):
    """volume between the lowest and highest level seen, plus range facts"""
    p = p.dropna(subset=["level_m", "area_km2"]); lo, hi = p.level_m.quantile(.01), p.level_m.quantile(.99); c = storage.fit_curve(p.level_m.values, p.area_km2.values)
    if c is None or len(p) < 20: return None
    k = p.level_m.corr(p.area_km2, method="spearman"); return dict(v=c.volume(lo, hi), lo=lo, hi=hi, a_lo=max(float(c.area(lo)), 0), a_hi=float(c.area(hi)), n=len(p), rho=k, rmse=c.rmse_km2 / float(c.area(hi)))
if __name__ == "__main__":
    q = pd.read_csv(ROOT / "data/benchmark/sat_quality.csv"); q = q[(q.cover >= .8) & (q.frl - q.mddl < 150)]; R = []
    def f(r):
        p = store.read_df(r.rid, "pairs", ["date"]); out = []
        for lab, s in (("2023-07 on", p[p.date >= "2023-07-01"]), ("last 10 years", p[p.date.dt.year >= p.date.dt.year.max() - 9])):
            x = seen(s); x and out.append(dict(rid=r.rid, name=r.name, src=r.msrc, era=lab, ref=r.slive, frl=r.frl, mddl=r.mddl, **x))
        return out
    for o in ThreadPoolExecutor(8).map(f, list(q.itertuples())): R += o
    d = pd.DataFrame(R); g = d.frl - d.mddl; d["top"] = (d.frl - d.hi) / g * 100; d["bot"] = (d.lo - d.mddl) / g * 100; d["ratio"] = d.v / d.ref; d["seen_share_of_top_area"] = d.a_lo / d.a_hi
    d.to_csv(ROOT / "data/benchmark/range_from_space.csv", index=False)
    for (e, s), x in d.groupby(["era", "src"]): print(f"{e:14s} {s:7s} n={len(x)} not seen at top {x.top.median():.1f}% (90th {x.top.quantile(.9):.0f}) at bottom {x.bot.median():.1f}% (90th {x.bot.quantile(.9):.0f}) | seen volume / usable {x.ratio.median():.3f}  spread 10-90 {x.ratio.quantile(.1):.2f}..{x.ratio.quantile(.9):.2f}")
    x = d[d.era == "2023-07 on"].copy()
    # leave-one-dam-out: usable = seen volume + bottom slice, slice height share c of the seen range, area falling linearly to zero-ish
    for lab, z in (("all", x), ("drawn down well: lowest area < 45 % of highest", x[x.seen_share_of_top_area < .45]), ("< 35 %", x[x.seen_share_of_top_area < .35])):
        h = z.hi - z.lo; C = np.linspace(0, .5, 51); est = lambda c: z.v + c * h * z.a_lo * .7
        E = np.array([(est(c) / z.ref - 1).abs().values for c in C]); k = [C[np.argmin(np.delete(E, i, 1).mean(1))] for i in range(len(z))]; e = np.array([E[np.argmin(abs(C - k[i])), i] for i in range(len(z))]) * 100
        print(f"{lab:48s} n={len(z)} slice share {np.median(k):.2f}: usable capacity miss median {np.median(e):.1f}% mean {e.mean():.1f}% 90th {np.quantile(e,.9):.1f}% (no slice: {((z.ratio-1).abs()*100).median():.1f}%)")
