"""Learned deep-part model (pre-registered in docs/paper/night_log.md). Leave-one-lake-out; the lake being
predicted never contributes its own survey (neither to the national yield nor to the model).
usage: silt_learn.py <laser results jsonl>"""
import sys, json
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
sys.path.insert(0, str(Path(__file__).parent))
import blend_eval as be
from ris import store

g = be.national_table()
rows = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
t = pd.DataFrame(rows).drop_duplicates("rid", keep="last")
rec = []
for _, r in t.iterrows():
    sed = store.read_json(r.rid, "sediment") or {}
    if sed.get("kind") != "observed" or not (r.survey_rate > 0) or (sed.get("year_built") or 0) > 1999: continue
    if isinstance(r.get("skipped"), str) or pd.isna(r.get("deposit_m")) or pd.isna(r.get("M")): continue
    c = be.catchment(r.rid)
    if not c: continue
    own = be.own_rows(g, r.rid)
    base = float(np.exp(np.log(g.drop(own, errors="ignore").y).median()) * c)
    w = r.whole_rate if pd.notna(r.get("whole_rate")) else np.nan
    rec.append(dict(rid=r.rid, own=list(own), survey=r.survey_rate, lbase=np.log(base), lcap=np.log(r.cap_mcm),
                    larea=np.log(r.a_full_km2), damh=r.dam_h / 100, lM=np.log(r.M), rise=r.deposit_m / r.years,
                    lx=float(np.clip(np.log(max(w, 0.1) / base), -3, 3)) if np.isfinite(w) else 0.0,
                    det=float(bool(r.detected))))
d = pd.DataFrame(rec).reset_index(drop=True)
y = np.log(d.survey.values)
SHAPE = ["lbase", "lcap", "larea", "damh", "lM"]
LASER = SHAPE + ["rise", "lx", "det"]
def loo(cols):
    p = np.empty(len(d))
    for i in range(len(d)):
        tr = np.arange(len(d)) != i
        m = make_pipeline(StandardScaler(), RidgeCV(alphas=[0.1, 1, 10, 100]))
        m.fit(d.loc[tr, cols].values, y[tr]); p[i] = m.predict(d.loc[[i], cols].values)[0]
    return p
def sc(lp):
    e = np.abs(lp - y); r = np.exp(lp - y)
    return e, f"within 2x {((r > .5) & (r < 2)).mean()*100:5.1f}%  typical factor {np.exp(np.median(e)):.2f}"
eb, sb = sc(d.lbase.values)
print(f"lakes {len(d)}\n  national baseline : {sb}")
for name, cols in (("SHAPE (no laser)", SHAPE), ("LASER + shape", LASER)):
    e, s = sc(loo(cols))
    print(f"  {name:18s}: {s} | better on {(e < eb).sum()}/{len(d)}, Wilcoxon p={wilcoxon(e, eb, alternative='less').pvalue:.3f}")
