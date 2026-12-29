"""Where in the level range does satellite lake area disagree with the operators' level-volume record (volume gained per metre = area)? Diagnosis only."""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "scripts/gap1")
from mddl_better import *
from sklearn.isotonic import IsotonicRegression as I
d = pd.read_csv(ROOT / "data/benchmark/sat_bayes.csv").merge(pd.read_csv(ROOT / "data/benchmark/sat_quality.csv")[["rid", "impl", "cover", "frl", "mddl"]], on="rid"); d = d[(d.src != "too large") & (d.impl <= 1) & (d.cover >= .8) & (d.part == "EXPLORE")]; R = []
for r in d.itertuples():
    t = table(r.rid)
    if t is None or len(t) < 25: continue
    p = store.read_df(r.rid, "pairs", ["date"]); p = p[p.date.dt.year >= p.date.dt.year.max() - 9]; m = I(out_of_bounds="clip").fit(p.level_m, p.area_km2); s = I(out_of_bounds="clip").fit(t.L, t.S); o = dict(name=r.name[:18], miss=(r.slive / r.tlive - 1) * 100 if r.tlive == r.tlive else np.nan)
    e = np.linspace(r.mddl, r.frl, 6); lo = max(t.L.min(), p.level_m.quantile(.01))
    for k in range(5):
        a, b = max(e[k], lo), e[k + 1]
        if b - a > .6 * (e[1] - e[0]): q = np.linspace(a, b, 60); o[f"slice{k+1}"] = (np.trapezoid(m.predict(q), q) / (s.predict([b])[0] - s.predict([a])[0]) - 1) * 100
    R.append(o)
x = pd.DataFrame(R).sort_values("miss"); print("satellite area vs operators' record, %; slice1 = lowest fifth of the usable range\n", x.round(0).to_string()); print(x.iloc[:, 2:].median().round(1).to_dict())
