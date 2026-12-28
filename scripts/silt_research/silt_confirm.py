"""ONE run: fit M4 and the national average on all EXPLORE lakes, score on CONFIRM lakes."""
import numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
from scipy.stats import wilcoxon
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
d = pd.read_csv("docs/paper/results/silt_split.csv")
d["age"] = d.year_survey - d.year_built; d["y"] = np.log(d.loss_mcm / d.age)
d["lcap"], d["lcat"], d["lage"] = np.log(d.initial_mcm), np.log(d.catchment_km2), np.log(d.age); d["ci"] = d.lcap - d.lcat
st = pd.get_dummies(d.state.str.strip(), prefix="st").astype(float); d = pd.concat([d, st], axis=1)
cols = ["lcap", "lcat", "lage", "year_built", "ci"] + list(st.columns)
E, C = d[d.part == "EXPLORE"], d[d.part == "CONFIRM"]
m = make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 12))).fit(E[cols], E.y)
pm = m.predict(C[cols]); pn = np.log(np.exp((E.y - E.lcat).median()) * C.catchment_km2)
em, en = np.abs(pm - C.y.values), np.abs(pn - C.y.values)
for k, e in (("national average", en), ("M4 size+age+state", em)):
    print(f"  {k:20s} within 2x {(e<np.log(2)).mean()*100:5.1f}%  within 3x {(e<np.log(3)).mean()*100:5.1f}%  typical factor {np.exp(np.median(e)):.2f}")
print(f"  CONFIRM lakes {len(C)}; M4 better on {(em<en).sum()}; Wilcoxon p={wilcoxon(em, en, alternative='less').pvalue:.2g}")
pd.DataFrame({"lake": C.lake, "state": C.state, "survey_rate": np.exp(C.y), "national": np.exp(pn), "m4": np.exp(pm)}).to_csv("docs/paper/results/silt_confirm.csv", index=False)
