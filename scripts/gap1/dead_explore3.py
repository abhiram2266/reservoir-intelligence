"""Gap 1 dead-zone model, round 3 (EXPLORE only): add catchment physics (Brune trap share, capacity/inflow,
upstream-dam shield, runoff, erosion) to the winner hgb_mono_logf. Same split, 5-fold x 10 CV, same metric."""
from pathlib import Path
import sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import KFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(Path(__file__).parent))
from dead_select import features, errors
d = pd.read_csv(ROOT/"data/benchmark/gap1_dead_split.csv")
c = pd.read_csv(ROOT/"data/benchmark/gap1_catch_feats.csv").set_index("lake"); c = c[c.area_ratio <= 2]
E = d[d.part=="EXPLORE"].join(c, on="lake", rsuffix="_c").reset_index(drop=True)
print("EXPLORE", len(E), "with physics", E.trap.notna().sum())
def X(h, extra):
    x = features(h).copy()
    if "ci" in extra: x["log_ci"] = np.log(h.c_over_i)
    if "trap" in extra: x["trap"] = h.trap
    if "shield" in extra: x["shield"] = h.shield
    if "run" in extra: x["log_run"] = np.log(h.run_mm_syr.clip(1))
    if "ero" in extra: x["log_ero"] = np.log(h.ero_kh_uav.clip(1))
    if "dead_ci" in extra: x["log_dead_ci"] = np.log(h.dead0/(h.inflow_mcm))
    return x
def run(extra, sub=None):
    H = E if sub is None else E[sub].reset_index(drop=True)
    XX = X(H, extra); mono = [1]+[0]*(XX.shape[1]-1)
    P = np.zeros((10, len(H)))
    for rep in range(10):
        for tr, te in KFold(5, shuffle=True, random_state=rep).split(XX):
            m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, monotonic_cst=mono, random_state=0)
            P[rep, te] = np.exp(m.fit(XX.iloc[tr], np.log(H.f.values[tr])).predict(XX.iloc[te]))
    e = errors(P.mean(0), H)
    return f"median {100*np.median(e):5.1f}% | <=25% {100*np.mean(e<=.25):4.1f}% | <=50% {100*np.mean(e<=.5):4.1f}%"
has = E.trap.notna().values
for extra in ([], ["ci"], ["trap"], ["dead_ci"], ["ci","shield"], ["ci","run","ero"], ["ci","dead_ci","shield","run"]):
    print(f"{'+'.join(extra) or 'register only':24s} all: {run(extra)} || physics lakes only: {run(extra, has)}")

# ---- round 3b: inflow from HydroATLAS, else GDW (catchment agrees x1.5), else state-median runoff x catchment
inf = pd.read_csv(ROOT/"data/benchmark/gap1_inflow.csv").drop_duplicates("lake").set_index("lake").inflow
E["inflow_b"] = E.lake.map(inf)
runoff = (E.inflow_b / E.catchment_km2)            # MCM per km2 = m
E["inflow_c"] = E.inflow_b.fillna(E.state.map(runoff.groupby(E.state).median()).fillna(runoff.median()) * E.catchment_km2)
def run2(col, extra_cols=()):
    XX = features(E).copy(); XX["log_dead_ci"] = np.log(E.dead0/E[col])
    for k in extra_cols: XX[k] = E[k]
    mono = [1]+[0]*(XX.shape[1]-1); P = np.zeros((10, len(E)))
    for rep in range(10):
        for tr, te in KFold(5, shuffle=True, random_state=rep).split(XX):
            m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, monotonic_cst=mono, random_state=0)
            P[rep, te] = np.exp(m.fit(XX.iloc[tr], np.log(E.f.values[tr])).predict(XX.iloc[te]))
    e = errors(P.mean(0), E); return f"median {100*np.median(e):5.1f}% | <=25% {100*np.mean(e<=.25):4.1f}% | <=50% {100*np.mean(e<=.5):4.1f}%"
print("\ninflow coverage: located", E.inflow_b.notna().sum(), "of", len(E))
print("dead_ci, HydroATLAS+GDW inflow      :", run2("inflow_b"))
print("dead_ci, + state-runoff fallback    :", run2("inflow_c"))
