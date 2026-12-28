"""Gap 1b: model of TOTAL silt (gross capacity lost) from free register facts, 439 hydrographic surveys.
Split by lake: lakes already in gap1_dead_split keep their part; new lakes 70/30 random (seed 2026).
Model selection uses EXPLORE only (5-fold CV x 10). CONFIRM stays untouched here."""
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]

def build():
    t = pd.read_csv(ROOT/"data/benchmark/gap1_truth.csv")
    t = t[(t.method == "hydrographic") & t.gross0.gt(0) & t.gross_loss.gt(0) & t.year_survey.gt(t.year_built)].copy()
    t["lake"] = (t.state.fillna("").str.lower()+"|"+t.name_river.fillna("").str.lower()).str.strip()
    s = pd.read_csv(ROOT/"data/benchmark/gap1_dead_split.csv")
    part = s.groupby("lake").part.first(); extra = s.groupby("lake")[["rain_mm","height_m","lat","lon"]].first()
    t["part"] = t.lake.map(part)
    new = sorted(set(t.lake[t.part.isna()])); rng = np.random.default_rng(2026)
    pick = dict(zip(new, np.where(rng.random(len(new)) < .3, "CONFIRM", "EXPLORE")))
    t["part"] = t.part.fillna(t.lake.map(pick))
    t = t.join(extra, on="lake")
    t["age"] = t.year_survey - t.year_built; t["f"] = t.gross_loss/t.gross0
    return t

FEATS = ["log_age","log_gross","log_catch","c_over_catch","year_built"]
def features(h, extra=False):
    X = pd.DataFrame({"log_age":np.log(h.age),"log_gross":np.log(h.gross0),"log_catch":np.log(h.catchment_km2.clip(1)),
        "c_over_catch":np.log(h.gross0/h.catchment_km2.clip(1)),"year_built":h.year_built}, index=h.index)
    if extra: X[["rain_mm","height_m","lat","lon"]] = h[["rain_mm","height_m","lat","lon"]]
    return X

def model(name, nf):
    mono = [1]+[0]*(nf-1)
    return {"hgb_mono_logf": HistGradientBoostingRegressor(loss="absolute_error",max_depth=3,learning_rate=.04,max_iter=300,monotonic_cst=mono,random_state=0),
            "gbm_abs_logf": GradientBoostingRegressor(loss="absolute_error",n_estimators=400,max_depth=2,learning_rate=.03,subsample=.8,random_state=0),
            "rf_logf": RandomForestRegressor(n_estimators=400,min_samples_leaf=5,random_state=0)}[name]

def fit_predict(name, Xt, ft, Xs):
    if name == "rate_baseline":          # classic: same %/yr for every dam x age
        r = np.median(ft/np.exp(Xt.log_age)); return r*np.exp(Xs.log_age.values)
    if name == "ridge_logf":
        sc = StandardScaler().fit(Xt.fillna(Xt.median()))
        return np.exp(RidgeCV(alphas=np.logspace(-2,3,30)).fit(sc.transform(Xt.fillna(Xt.median())),np.log(ft)).predict(sc.transform(Xs.fillna(Xt.median()))))
    m = model(name, Xt.shape[1]); Xt2, Xs2 = (Xt, Xs) if name.startswith("hgb") else (Xt.fillna(Xt.median()), Xs.fillna(Xt.median()))
    return np.exp(m.fit(Xt2, np.log(ft)).predict(Xs2))

def errs(pf, h): return np.abs(np.clip(pf,1e-4,1)/h.f.values - 1)

if __name__ == "__main__":
    t = build(); t.to_csv(ROOT/"data/benchmark/gap1_total_split.csv", index=False)
    print(t.part.value_counts().to_dict(), "| lakes", t.lake.nunique(), "| extra feats present", t.rain_mm.notna().mean().round(2))
    E = t[t.part=="EXPLORE"].reset_index(drop=True)
    for extra in (False, True):
        X = features(E, extra)
        for name in ["rate_baseline","ridge_logf","hgb_mono_logf","gbm_abs_logf","rf_logf"]:
            P = np.zeros((5,len(E)))
            for rep in range(5):
                g = E.lake.map({l:i for i,l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
                for tr,te in GroupKFold(5).split(X,groups=g):
                    P[rep,te] = fit_predict(name, X.iloc[tr], E.f.iloc[tr].values, X.iloc[te])
            e = errs(P.mean(0), E)
            print(f"extra={extra!s:5} {name:14s} median {100*np.median(e):5.1f}% | <=25% {100*np.mean(e<=.25):4.1f}% | <=50% {100*np.mean(e<=.5):4.1f}%")
