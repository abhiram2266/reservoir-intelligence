"""Gap 1b round 10 (EXPLORE only, scored on hydrographic EXPLORE lakes, grouped CV):
 a) extra training rows: SRS + unknown-method gross/live surveys of non-CONFIRM lakes (never scored)
 b) physics-shaped constraints: fraction rises with age, falls with capacity/catchment
 c) bagged ensemble of HGB + ridge (log space)"""
from pathlib import Path
import sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]
t = pd.read_csv(ROOT/"data/benchmark/gap1_truth.csv")
t["lake"] = (t.state.fillna("").str.lower()+"|"+t.name_river.fillna("").str.lower()).str.strip()
sp = pd.read_csv(ROOT/"data/benchmark/gap1_total_split.csv")
confirm = set(sp.lake[sp.part=="CONFIRM"])
E = sp[sp.part=="EXPLORE"].reset_index(drop=True)
ex = t[(t.method!="hydrographic") & ~t.lake.isin(confirm) & t.catchment_km2.gt(0) & t.year_survey.gt(t.year_built)].copy()
# extra rows: gross where given, else live loss fraction as a stand-in is NOT mixed (different target) -> use gross only
ex = ex[ex.gross0.gt(0) & ex.gross_loss.gt(0)].copy(); ex["age"] = ex.year_survey-ex.year_built; ex["f"] = ex.gross_loss/ex.gross0
print("EXPLORE hydrographic", len(E), "| extra non-sonar gross rows", len(ex))
def F(h): return pd.DataFrame({"log_age":np.log(h.age),"log_gross":np.log(h.gross0),"log_catch":np.log(h.catchment_km2.clip(1)),
        "c_over_catch":np.log(h.gross0/h.catchment_km2.clip(1)),"year_built":h.year_built}, index=h.index)
def hgb(mono): return HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, monotonic_cst=mono, random_state=0)
def ridge(Xt, y, Xs):
    sc = StandardScaler().fit(Xt); return RidgeCV(alphas=np.logspace(-2,3,30)).fit(sc.transform(Xt), y).predict(sc.transform(Xs))
def run(tag, extra, mono, blend):
    P = np.zeros((5, len(E))); X = F(E)
    for rep in range(5):
        g = E.lake.map({l:i for i,l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
        for tr, te in GroupKFold(5).split(X, groups=g):
            Xt, yt = X.iloc[tr], np.log(E.f.values[tr])
            if extra: Xt = pd.concat([Xt, F(ex)]); yt = np.r_[yt, np.log(ex.f.values)]
            p = hgb(mono).fit(Xt, yt).predict(X.iloc[te])
            if blend: p = (p + ridge(Xt, yt, X.iloc[te]))/2
            P[rep, te] = p
    e = np.abs(np.exp(P.mean(0))/E.f.values-1)
    print(f"{tag:34s} median {100*np.median(e):5.1f}% | <=25% {100*np.mean(e<=.25):4.1f}% | <=50% {100*np.mean(e<=.5):4.1f}% | cap pp {100*np.median(np.abs(np.exp(P.mean(0))-E.f.values)):.2f}")
run("hgb (reference)", False, [0,0,0,0,0], False)
run("hgb monotone age+", False, [1,0,0,0,0], False)
run("hgb monotone age+, C/catch-", False, [1,0,0,-1,0], False)
run("+ extra non-sonar rows", True, [1,0,0,-1,0], False)
run("monotone + ridge blend", False, [1,0,0,-1,0], True)
run("extra + blend", True, [1,0,0,-1,0], True)
