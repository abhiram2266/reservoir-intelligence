"""Model search on EXPLORE lakes only (CONFIRM never read here). 5-fold CV x 10 repeats."""
import numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
from sklearn.model_selection import KFold
from sklearn.linear_model import RidgeCV
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
d = pd.read_csv("docs/paper/results/silt_split.csv")
d = d[d.part == "EXPLORE"].reset_index(drop=True)
d["age"] = d.year_survey - d.year_built
d["y"] = np.log(d.loss_mcm / d.age)
d["lcap"], d["lcat"], d["lage"] = np.log(d.initial_mcm), np.log(d.catchment_km2), np.log(d.age)
d["ci"] = d.lcap - d.lcat                      # capacity per unit catchment: Brune trap-efficiency proxy
st = pd.get_dummies(d.state.str.strip(), prefix="st").astype(float)
d = pd.concat([d, st], axis=1); S_ = list(st.columns)
d["scode"] = d.state.astype("category").cat.codes
def ridge(cols):
    return lambda tr, te: make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 12))).fit(d.loc[tr, cols], d.y[tr]).predict(d.loc[te, cols])
def national(tr, te):
    return np.log(np.exp((d.y[tr] - d.lcat[tr]).median()) * d.catchment_km2[te])
def hgb(cols, cat):
    return lambda tr, te: HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=300, min_samples_leaf=10,
        categorical_features=[cols.index(c) for c in cat] or None, random_state=0).fit(d.loc[tr, cols], d.y[tr]).predict(d.loc[te, cols])
B = ["lcap", "lcat"]
models = {
 "M0 national average (now)": national,
 "M1 capacity": ridge(["lcap"]),
 "M2 capacity+catchment": ridge(B),
 "M3 +age, year built, C/I": ridge(B + ["lage", "year_built", "ci"]),
 "M4 M3 + state": ridge(B + ["lage", "year_built", "ci"] + S_),
 "M5 boosted trees +state": hgb(B + ["lage", "year_built", "scode"], ["scode"]),
 "M6 average of M4 and M5": lambda tr, te: (ridge(B + ["lage", "year_built", "ci"] + S_)(tr, te) + hgb(B + ["lage", "year_built", "scode"], ["scode"])(tr, te)) / 2,
}
res = {k: [] for k in models}
for rep in range(10):
    for tr, te in KFold(5, shuffle=True, random_state=rep).split(d):
        for k, f in models.items():
            res[k].append(pd.DataFrame({"i": te, "e": np.abs(f(tr, te) - d.y.values[te])}))
print(f"EXPLORE lakes: {len(d)}")
for k, v in res.items():
    e = pd.concat(v).groupby("i").e.median()    # each lake's median error over the 10 repeats
    print(f"  {k:28s} within 2x {(e < np.log(2)).mean()*100:5.1f}%   typical factor {np.exp(e.median()):.2f}   within 3x {(e < np.log(3)).mean()*100:5.1f}%")
