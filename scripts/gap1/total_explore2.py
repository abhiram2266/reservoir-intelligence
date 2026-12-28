"""Gap 1b round 2 (EXPLORE only): does catchment physics (HydroATLAS + GDW upstream dams + Brune trap) lower the
error of the total-silt model? Same split as total_explore.py; grouped 5-fold CV by lake x 5 repeats."""
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]

def load():
    t = pd.read_csv(ROOT/"data/benchmark/gap1_total_split.csv")
    c = pd.read_csv(ROOT/"data/benchmark/gap1_catch_feats.csv").set_index("lake")
    good = c.area_ratio <= 2                     # basin found on the right river
    c = c[good]
    return t.join(c, on="lake", rsuffix="_c")

def feats(h, kind):
    X = pd.DataFrame({"log_age": np.log(h.age), "log_gross": np.log(h.gross0), "log_catch": np.log(h.catchment_km2.clip(1)),
                      "c_over_catch": np.log(h.gross0/h.catchment_km2.clip(1)), "year_built": h.year_built}, index=h.index)
    if kind == "base": return X
    phys = h.ero_kh_uav * h.catchment_km2.clip(1)**0.875 * h.trap * (1-h.shield) * h.age / h.gross0
    X["log_phys"] = np.log(phys.clip(1e-6))
    if kind == "phys": return X
    X["log_ci"] = np.log(h.c_over_i); X["trap"] = h.trap; X["shield"] = h.shield
    X["log_ero"] = np.log(h.ero_kh_uav.clip(1)); X["slope"] = h.slp_dg_uav; X["rain"] = h.pre_mm_uyr; X["log_runoff"] = np.log(h.run_mm_syr.clip(1))
    if kind == "phys+": return X
    for k in ["for_pc_use","crp_pc_use","pst_pc_use","cly_pc_uav","snd_pc_uav","ari_ix_uav","ele_mt_uav","ppd_pk_uav","hft_ix_u09","kar_pc_use"]: X[k] = h[k]
    return X

def fit_pred(name, Xt, ft, Xs):
    if name == "rate":
        r = np.median(ft/np.exp(Xt.log_age)); return r*np.exp(Xs.log_age.values)
    if name == "ridge":
        med = Xt.median(); sc = StandardScaler().fit(Xt.fillna(med))
        return np.exp(RidgeCV(alphas=np.logspace(-2,3,30)).fit(sc.transform(Xt.fillna(med)), np.log(ft)).predict(sc.transform(Xs.fillna(med))))
    mono = [1 if c in ("log_age","log_phys") else 0 for c in Xt.columns]
    m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, monotonic_cst=mono, random_state=0)
    return np.exp(m.fit(Xt, np.log(ft)).predict(Xs))

def cv(E, X, name, reps=5):
    P = np.zeros((reps, len(E)))
    for rep in range(reps):
        g = E.lake.map({l:i for i,l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
        for tr, te in GroupKFold(5).split(X, groups=g): P[rep, te] = fit_pred(name, X.iloc[tr], E.f.values[tr], X.iloc[te])
    return np.abs(np.clip(P.mean(0),1e-4,1)/E.f.values-1)

if __name__ == "__main__":
    d = load(); E = d[d.part=="EXPLORE"].reset_index(drop=True)
    has = E.trap.notna() & E.ero_kh_uav.notna()
    print("EXPLORE", len(E), "| with catchment physics", has.sum())
    for sub, lab in ((E[has].reset_index(drop=True), "lakes WITH physics"), (E, "ALL lakes (physics missing -> blank)")):
        print("==", lab, len(sub))
        for kind in ("base","phys","phys+","all"):
            for name in (("rate","ridge","hgb") if kind=="base" else ("ridge","hgb")):
                X = feats(sub, kind)
                if name=="ridge" and X.isna().any().any() and lab.startswith("ALL"): continue
                e = cv(sub, X, name)
                print(f"  {kind:6s} {name:5s} median {100*np.median(e):5.1f}% | <=25% {100*np.mean(e<=.25):4.1f}% | <=50% {100*np.mean(e<=.5):4.1f}% | within x2 {100*np.mean((e<=1)&(1/(1+e)>=.5)):4.1f}%")
