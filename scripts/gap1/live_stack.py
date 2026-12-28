"""Gap 1b round 12: learned combination for LIVE-zone silt (% of live capacity, at 2021.5):
inputs = register-model prediction (leave-one-lake-out), satellite band silt % (clipped), band cover, quality flags.
Combiner: ridge in log space, fitted leave-one-dam-out on the satellite dams. Compared with model alone, satellite alone."""
from pathlib import Path
import sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import RidgeCV, HuberRegressor
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store
t = pd.read_csv(ROOT/"data/benchmark/gap1_truth.csv"); t["lake"] = (t.state.fillna("").str.lower()+"|"+t.name_river.fillna("").str.lower()).str.strip()
L = t[(t.method=="hydrographic") & t.live0.gt(0) & t.live_loss.gt(0) & t.year_survey.gt(t.year_built) & t.catchment_km2.gt(0)].copy()
L["age"] = L.year_survey-L.year_built; L["f"] = L.live_loss/L.live0
X = lambda h: pd.DataFrame({"log_age":np.log(h.age),"log_live":np.log(h.live0),"log_gross":np.log(h.gross0),"log_catch":np.log(h.catchment_km2),
                            "c_over_catch":np.log(h.gross0/h.catchment_km2),"dead_share":(h.gross0-h.live0)/h.gross0,"year_built":h.year_built}, index=h.index)
b = pd.read_csv(ROOT/"data/benchmark/gap1_ear_band.csv")
rows = []
for _, r in b.iterrows():
    vs = (store.read_json(r.rid, "validation_survey") or {}).get("survey") or {}
    if not vs.get("name"): continue
    lake = (str(vs.get("state") or "").lower()+"|"+str(vs["name"]).lower()).strip(); me = L[L.lake==lake]
    if not len(me): continue
    me = me.iloc[[0]]; tr = L[L.lake!=lake]; now = me.assign(age=2021.5-me.year_built.values[0])
    m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, monotonic_cst=[1,0,0,0,0,0,0], random_state=0)
    pm = float(np.exp(m.fit(X(tr), np.log(tr.f)).predict(X(now)))[0])
    true = float(me.f.values[0]*(2021.5-me.year_built.values[0])/me.age.values[0])
    rows.append(dict(rid=r.rid, true=100*true, model=100*pm, sat=r.band_silt_pct, cover=r.band_cover, clean=float((not r.flag_impossible) and (not r.flag_table_revised))))
d = pd.DataFrame(rows).reset_index(drop=True)
d["sat_c"] = d.sat.clip(0.5, 60)
Z = pd.DataFrame({"lm":np.log(d.model),"ls":np.log(d.sat_c),"ls_q":np.log(d.sat_c)*d.clean*d.cover,"q":d.clean*d.cover})
pred = []
for i in range(len(d)):
    tr = d.index != i
    h = HuberRegressor(alpha=1.0).fit(Z[tr], np.log(d.true[tr])); pred.append(float(np.exp(h.predict(Z.iloc[[i]]))[0]))
d["stack"] = pred
for k in ("model","sat_c","stack"):
    e = np.abs(d[k]/d.true-1); pp = np.abs(d[k]-d.true)
    print(f"{k:6s} n={len(d)} median {100*e.median():5.1f}% | within 25% {100*(e<=.25).mean():4.1f}% | |err| {pp.median():.2f} pp of live capacity")
q = d[d.clean==1]
for k in ("model","sat_c","stack"):
    e = np.abs(q[k]/q.true-1); print(f"  clean only {k:6s} n={len(q)} median {100*e.median():5.1f}%")
d.to_csv(ROOT/"data/benchmark/gap1_live_stack.csv", index=False)
