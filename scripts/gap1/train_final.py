"""Train the product silt models on ALL hydrographic CWC surveys (after the locked tests are done) and save them with
error ranges taken from grouped cross-validation (5-fold x 5, by lake):
  total : HGB (absolute loss, log gross-loss fraction) on age, capacity, catchment, capacity/catchment, year built
  dead  : hgb_mono_logf (log dead fill fraction, monotone in age) on age, dead capacity, dead share, catchment, ...
Ranges: 5th/95th percentile of the CV log-ratio (truth / prediction); dead ranges per reliability tier
(predicted fill >= 0.7 vs below, the tier confirmed on locked lakes, p = 0.002)."""
from pathlib import Path
import sys, json
import numpy as np, pandas as pd, joblib
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltmodel import total_X, dead_X
t = pd.read_csv(ROOT/"data/benchmark/gap1_truth.csv"); t["lake"] = (t.state.fillna("").str.lower()+"|"+t.name_river.fillna("").str.lower()).str.strip()
H = t[(t.method=="hydrographic") & t.gross0.gt(0) & t.gross_loss.gt(0) & t.year_survey.gt(t.year_built) & t.catchment_km2.gt(0)].copy()
H["age"] = H.year_survey-H.year_built; H["f"] = H.gross_loss/H.gross0
D = H[H.dead0.gt(0) & H.dead_loss.gt(0)].copy(); D["f"] = (D.dead_loss/D.dead0).clip(.005, 1)
def tot(): return HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, random_state=0)
def dead(): return HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, monotonic_cst=[1,0,0,0,0,0,0], random_state=0)
def cv(df, mk, X):
    P = np.zeros((5, len(df)))
    for rep in range(5):
        g = df.lake.map({l:i for i,l in enumerate(np.random.default_rng(rep).permutation(df.lake.unique()))})
        for tr, te in GroupKFold(5).split(X, groups=g): P[rep, te] = mk().fit(X.iloc[tr], np.log(df.f.values[tr])).predict(X.iloc[te])
    return P.mean(0)
Xt = total_X(H.year_survey - H.year_built, H.gross0, H.catchment_km2, H.year_built); pt = cv(H, tot, Xt)
Xd = dead_X(D.year_survey - D.year_built, D.dead0, D.gross0, D.catchment_km2, D.year_built); pd_ = cv(D, dead, Xd)
rt = np.log(H.f.values) - pt; rd = np.log(D.f.values) - np.log(np.clip(np.exp(pd_), .005, 1))
hi = np.exp(pd_) >= 0.7
meta = {"trained_on": {"total": int(len(H)), "dead": int(len(D))}, "source": "CWC Compendium 2024 Vol I, hydrographic surveys",
        "total_range_log": [float(np.quantile(rt, .05)), float(np.quantile(rt, .95))],
        "total_cv_median_abs_pct_error": float(100*np.median(np.abs(np.exp(-rt)-1))),
        "dead_range_log": {"high": [float(np.quantile(rd[hi], .05)), float(np.quantile(rd[hi], .95))],
                           "low": [float(np.quantile(rd[~hi], .05)), float(np.quantile(rd[~hi], .95))]},
        "dead_cv_median_abs_pct_error": {"high": float(100*np.median(np.abs(np.exp(-rd[hi])-1))), "low": float(100*np.median(np.abs(np.exp(-rd[~hi])-1)))},
        "locked_test": {"total_M4_confirm_median_pct_error": 45, "dead_confirm_median_pct_error": 29.7, "dead_confirm_high_tier": 12.4, "dead_confirm_low_tier": 34.2}}
# held-out models: for a dam whose own survey is in the training data, the app uses the model of the fold that left
# that lake out, so the survey stays a fair check (the survey is never an input for that dam)
lakes = np.random.default_rng(2026).permutation(sorted(H.lake.unique())); lake_fold = {l: i % 5 for i, l in enumerate(lakes)}
folds = {"total": [tot().fit(Xt[H.lake.map(lake_fold).values != k], np.log(H.f[H.lake.map(lake_fold).values != k])) for k in range(5)],
         "dead": [dead().fit(Xd[D.lake.map(lake_fold).values != k], np.log(D.f[D.lake.map(lake_fold).values != k])) for k in range(5)],
         "lake_fold": lake_fold}
joblib.dump({"total": tot().fit(Xt, np.log(H.f)), "dead": dead().fit(Xd, np.log(D.f)), "meta": meta, "folds": folds}, ROOT/"data/models/silt_models.joblib")
json.dump(meta, open(ROOT/"data/models/silt_models_meta.json", "w"), indent=1)
print(json.dumps(meta, indent=1))
