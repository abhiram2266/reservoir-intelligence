"""Fair scoring: the satellite figure is for about 2017-2026, so old sonar surveys do not measure the same lake. Error by survey year."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); from ris import satsilt, store
from scipy.stats import wilcoxon
d = pd.read_csv(ROOT / "data/benchmark/sat_bayes.csv").merge(pd.read_csv(ROOT / "data/benchmark/sat_quality.csv")[["rid", "impl", "cover"]], on="rid")
d["yr"] = [((store.read_json(r, "validation_survey") or {}).get("survey") or {}).get("gross", {}).get("year_survey") for r in d.rid]
d["ok"] = (d.src != "too large") & (d.impl <= 1) & (d.cover >= .8) & d.A.notna(); d["new"] = [satsilt.fuse(r.model, r.A, r.cap)[0] if r.ok else r.model for r in d.itertuples()]
def show(lab, x):
    a, b = abs(x.model / x.truth - 1) * 100, abs(x.new / x.truth - 1) * 100; la, lb = abs(np.log(x.model / x.truth)), abs(np.log(x.new / x.truth)); c = lambda s: (abs((x.cap - s) / (x.start - x.truth) - 1) * 100).median()
    print(f"{lab:38s} n={len(x):2d} silt median {a.median():5.1f} -> {b.median():5.1f}%  mean log {la.mean():.3f} -> {lb.mean():.3f}  within 25% {np.mean(a<25):.0%} -> {np.mean(b<25):.0%}  better {(lb<la-1e-9).sum()}/{(abs(lb-la)>1e-9).sum()}  capacity {c(x.model):.1f} -> {c(x.new):.1f}%  p={wilcoxon(la,lb).pvalue if (la!=lb).any() else 1:.3f}")
for lab, g in (("satellite-corrected dams", d[d.ok]), ("all surveyed dams", d)):
    for l2, k in (("all years", g.yr > 0), ("surveyed 2015 or later", g.yr >= 2015), ("surveyed 2018 or later", g.yr >= 2018), ("surveyed before 2015", g.yr < 2015)): show(lab + ", " + l2[:22], g[k])
x = d[d.ok & (d.yr >= 2015) & d.tlive.notna()]; z = (x.slive / x.tlive - 1) * 100; print("usable space vs sonar, surveys 2015+: median miss", round(z.abs().median(), 1), "bias", round(z.median(), 1), "n", len(z))
print(x.assign(miss=z, e0=(x.model / x.truth - 1) * 100, e1=(x.new / x.truth - 1) * 100)[["name", "part", "yr", "miss", "e0", "e1"]].sort_values("miss").round(0).to_string())
