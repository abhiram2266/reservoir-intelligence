"""Shape-only silt model on ALL lakes with a real CWC survey (no laser needed). Leave-one-lake-out.
Features from the dam register only: national-yield estimate (own survey removed), capacity, area, dam height,
shape M = area*height/capacity. Same model and feature list as silt_learn.py SHAPE."""
import sys, json, glob, os
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
sys.path.insert(0, str(Path(__file__).parent))
import blend_eval as be
from ris import store
g = be.national_table(); rec = []; skip = 0
for f in glob.glob("data/results/gdw-*/sediment.json"):
    rid = os.path.basename(os.path.dirname(f)); s = json.load(open(f))
    if s.get("kind") != "observed" or not (s.get("rate_mcm_yr") or 0) > 0: continue
    a = (store.read_json(rid, "reservoir") or {}).get("attrs") or {}
    cap, area, h, c = a.get("cap_mcm"), a.get("area_skm"), a.get("dam_hgt_m"), be.catchment(rid)
    if not all(v and v > 0 for v in (cap, area, h, c)): skip += 1; continue
    base = float(np.exp(np.log(g.drop(be.own_rows(g, rid), errors="ignore").y).median()) * c)
    rec.append(dict(rid=rid, survey=s["rate_mcm_yr"], lbase=np.log(base), lcap=np.log(cap), larea=np.log(area),
                    damh=h / 100, lM=np.log(area * h / cap), built=s.get("year_built")))
d = pd.DataFrame(rec).reset_index(drop=True); y = np.log(d.survey.values)
cols = ["lbase", "lcap", "larea", "damh", "lM"]
p = np.empty(len(d))
for i in range(len(d)):
    tr = np.arange(len(d)) != i
    m = make_pipeline(StandardScaler(), RidgeCV(alphas=[0.1, 1, 10, 100])).fit(d.loc[tr, cols].values, y[tr])
    p[i] = m.predict(d.loc[[i], cols].values)[0]
def sc(lp):
    e = np.abs(lp - y); r = np.exp(lp - y)
    return e, f"within 2x {((r > .5) & (r < 2)).mean()*100:5.1f}%  typical factor {np.exp(np.median(e)):.2f}"
eb, sb = sc(d.lbase.values); e, s = sc(p)
print(f"lakes {len(d)} (skipped {skip} missing register values)\n  national baseline: {sb}\n  shape model      : {s} | better on {(e<eb).sum()}/{len(d)}, Wilcoxon p={wilcoxon(e, eb, alternative='less').pvalue:.4f}")
m = make_pipeline(StandardScaler(), RidgeCV(alphas=[0.1, 1, 10, 100])).fit(d[cols].values, y)
print("  weights (standardised):", dict(zip(cols, np.round(m[-1].coef_, 2))), "alpha", m[-1].alpha_)
# robustness: the same score on halves split by survey size, so one group of big lakes is not carrying it
big = d.survey > d.survey.median()
for nm, k in (("smaller half", ~big), ("bigger half", big)):
    r = np.exp(p[k] - y[k]); rb = np.exp(d.lbase.values[k] - y[k])
    print(f"  {nm}: shape {((r>.5)&(r<2)).mean()*100:.0f}% vs baseline {((rb>.5)&(rb<2)).mean()*100:.0f}% within 2x")
pd.DataFrame({"rid": d.rid, "survey": d.survey, "baseline": np.exp(d.lbase), "shape_pred": np.exp(p)}).to_csv(
    Path(__file__).parent / "silt_shape81.csv", index=False)
