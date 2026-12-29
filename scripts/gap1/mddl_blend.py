"""Blend of the straight-line (too high) and curve (too low) lowest-level estimates; weight learned leave-one-dam-out on CEA-published levels."""
from mddl_better import *
q = pd.read_csv(ROOT / "data/benchmark/sat_quality.csv"); T = []; B = []
for r in q[q.msrc == "CEA"].itertuples():
    t = table(r.rid)
    if t is not None and len(t) > 25 and r.mddl > 30 and 5 < r.frl - r.mddl < 120: T.append((r, t)); x = np.log(t.L - r.mddl).where(t.L > r.mddl + .5); ok = x.notna(); B.append(np.polyfit(x[ok], np.log(t.S[ok]), 1)[0])
mu, sd = np.mean(B), np.std(B); R = []
for cut in (.02, .05, .1, .15, .2, .25):
    for r, t in T:
        u = t[t.S >= cut * t.S.max()]
        if len(u) > 14: a, b = line(u.L.values, u.S.values), power(u.L.values, u.S.values, mu, sd)[0]; R.append((cut, r.rid, r.mddl, r.frl - r.mddl, a, b))
R = pd.DataFrame(R, columns=["cut", "rid", "true", "rng", "line", "pow"]); W = np.linspace(0, 1, 51)
fitw = lambda z: W[np.argmin([(abs(z.line * (1 - w) + z["pow"] * w - z.true) / z.rng).mean() for w in W])]
R["blend"] = np.nan
for rid in R.rid.unique():
    w = fitw(R[R.rid != rid]); k = R.rid == rid; R.loc[k, "blend"] = R.line[k] * (1 - w) + R["pow"][k] * w
print("weight on curve", fitw(R)); print(pd.DataFrame({m: (abs(R[m] - R.true)).groupby(R.cut).median() for m in ("line", "pow", "blend")}).join(pd.DataFrame({m + " bias": (R[m] - R.true).groupby(R.cut).median() for m in ("line", "pow", "blend")})).round(2).to_string())
w = fitw(R); O = []
for r in q[q.msrc != "CEA"].itertuples():
    t = table(r.rid)
    if t is not None and len(t) > 14: a, b = line(t.L.values, t.S.values), power(t.L.values, t.S.values, mu, sd)[0]; O.append((r.rid, r.name, r.frl, r.mddl, a * (1 - w) + b * w))
pd.DataFrame(O, columns=["rid", "name", "frl", "old", "blend"]).to_csv(ROOT / "data/benchmark/mddl_blend.csv", index=False)
