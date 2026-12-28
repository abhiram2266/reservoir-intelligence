"""Round 2 search, EXPLORE only. Location features exist for matched lakes; unmatched lakes fall back to M4.
Scored on ALL explore lakes (the fair, deployable view) and on matched ones."""
import sys, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
from sklearn.model_selection import KFold
from sklearn.linear_model import RidgeCV
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
d = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else "docs/paper/results/silt_split_matched.csv")
d = d[d.part == "EXPLORE"].reset_index(drop=True)
d["age"] = d.year_survey - d.year_built; d["y"] = np.log(d.loss_mcm / d.age)
d["lcap"], d["lcat"], d["lage"] = np.log(d.initial_mcm), np.log(d.catchment_km2), np.log(d.age); d["ci"] = d.lcap - d.lcat
st = pd.get_dummies(d.state.str.strip(), prefix="st").astype(float); d = pd.concat([d, st], axis=1)
M4 = ["lcap", "lcat", "lage", "year_built", "ci"] + list(st.columns)
d["has"] = d.lat.notna()
d["lh"] = np.log(d.height_m.clip(lower=1))
d["earth"] = (d.dam_type == "earthen").astype(float)
d["bcode"] = d.basin.astype("category").cat.codes
extra = {"lat/lon": ["lat", "lon"], "lat/lon+height+type": ["lat", "lon", "lh", "earth"]}
if "rain_mm" in d: d["lrain"] = np.log(d.rain_mm); extra["lat/lon+rain"] = ["lat", "lon", "lrain"]
if "rain_mm" in d: extra["rain only"] = ["lrain"]
R = lambda: make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 12)))
def run(extra_cols, kind="ridge"):
    errs = []
    for rep in range(10):
        for tr, te in KFold(5, shuffle=True, random_state=rep).split(d):
            p = R().fit(d.loc[tr, M4], d.y[tr]).predict(d.loc[te, M4])
            if extra_cols:
                trm = [i for i in tr if d.has[i]]; tem = np.array([j for j, i in enumerate(te) if d.has[i]])
                if len(tem):
                    cols = M4 + extra_cols
                    if kind == "ridge":
                        m = R().fit(d.loc[trm, cols], d.y[trm])
                    else:   # trees on the M4 residual, with location
                        base = R().fit(d.loc[trm, M4], d.y[trm])
                        m0 = HistGradientBoostingRegressor(max_depth=2, learning_rate=0.05, max_iter=200, min_samples_leaf=15, random_state=0).fit(
                            d.loc[trm, extra_cols], d.y[trm] - base.predict(d.loc[trm, M4]))
                        p[tem] = base.predict(d.loc[te[tem], M4]) + m0.predict(d.loc[te[tem], extra_cols])
                        errs.append(pd.DataFrame({"i": te, "e": p - d.y.values[te]})); continue
                    p[tem] = m.predict(d.loc[te[tem], cols])
            errs.append(pd.DataFrame({"i": te, "e": p - d.y.values[te]}))
    return pd.concat(errs).groupby("i").e.median()
def show(name, e):
    """e = log(pred/survey), median over repeats. Plain % error = |pred - survey| / survey (same as before)."""
    pe = np.abs(np.exp(e.values) - 1) * 100; a = np.abs(e.values)
    f = lambda m: f"within 2x {(a[m]<np.log(2)).mean()*100:5.1f}%  median % error {np.median(pe[m]):4.0f}%"
    print(f"  {name:30s} ALL: {f(np.ones(len(e), bool))} | MATCHED: {f(d.has.values)}")
print(f"EXPLORE {len(d)} lakes, {d.has.sum()} with location")
show("M4 (chosen before)", run(None))
for k, v in extra.items():
    show("M4 + " + k, run(v))
show("M4 + trees on lat/lon/height", run(["lat", "lon", "lh", "earth"], "trees"))
