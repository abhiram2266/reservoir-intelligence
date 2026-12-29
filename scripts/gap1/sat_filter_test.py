"""Satellite correction used only where the reading can be trusted (signs from sat_quality.py, no survey):
  P physics  mean lake area implied by the starting usable capacity must not exceed the lake area seen near full level
             (and the lake must have been seen near full level)
  C cover    at least 80 % of the usable volume actually seen
Model settings unchanged from the 2026-12-29 pre-registration (t2, sigma .07, prior .95).
The CONFIRM dams were opened before this filter was thought of, so this is NOT a clean locked test."""
import numpy as np, pandas as pd
from sat_bayes_tune import ROOT, d, run, score
q = pd.read_csv(ROOT / "data/benchmark/sat_quality.csv")[["rid", "impl", "cover", "scatter", "mono"]]
x = d[d.A.notna() & (d.src != "too large")].merge(q, on="rid"); x["new"] = run(x, .07, 2, .95)
P, C = x.impl <= 1, x.cover >= .8
cap = lambda y, s: abs((y.cap - s) / (y.start - y.truth) - 1) * 100
for lab, k in (("no filter", P | True), ("physics", P), ("physics + cover", P & C), ("REJECTED by physics + cover", ~(P & C))):
    for pt in ("EXPLORE", "CONFIRM", "both"):
        y = x[k & ((x.part == pt) | (pt == "both"))]
        if len(y) > 5: print(f"{lab:28s} {pt:8s}", score(y, y.new), f"| capacity {cap(y, y.model).median():.1f} -> {cap(y, y.new).median():.1f}%, mean {cap(y, y.model).mean():.1f} -> {cap(y, y.new).mean():.1f}")
y = x[P & C]
print("\nsettings check on trusted dams, both groups"); 
for s in (.03, .05, .07, .1): print(" sigma", s, score(y, run(y, s, 2, .95)))
print("threshold check")
for a in (.8, .9, 1, 1.1, 1.25):
    for c in (.7, .8, .9): z = x[(x.impl <= a) & (x.cover >= c)]; print(f"  impl<={a} cover>={c}", score(z, z.new))
y = y.assign(e0=(y.model / y.truth - 1) * 100, e1=(y.new / y.truth - 1) * 100); print(y[["name", "part", "truth", "model", "A", "new", "e0", "e1", "impl", "cover"]].round(2).to_string())
