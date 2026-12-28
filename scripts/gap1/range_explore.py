"""Gap 1 ranges (EXPLORE only): narrower honest 90% ranges for the dead-zone silt.
 A fixed  : one range from all CV log-errors (what the confirm test used: x0.20-x1.84)
 B tier   : separate ranges for predicted fill >= 0.7 / < 0.7 (product now)
 C quantile: HGB quantile models (5% / 95%) of log fill, calibrated by split-conformal on inner folds (CQR,
             Romano et al. 2019). Score: coverage (target 90%) and median width (hi/lo ratio)."""
from pathlib import Path
import sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import KFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(Path(__file__).parent))
from dead_select import features
d = pd.read_csv(ROOT/"data/benchmark/gap1_dead_split.csv"); E = d[d.part=="EXPLORE"].reset_index(drop=True)
X = features(E); y = np.log(E.f.values); MONO = [1,0,0,0,0,0,0]
def med(Xt, yt, Xs): return HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, monotonic_cst=MONO, random_state=0).fit(Xt, yt).predict(Xs)
def qm(Xt, yt, Xs, a): return HistGradientBoostingRegressor(loss="quantile", quantile=a, max_depth=2, learning_rate=.04, max_iter=200, min_samples_leaf=20, random_state=0).fit(Xt, yt).predict(Xs)
res = {k: [] for k in "ABC"}
for rep in range(5):
    for tr, te in KFold(5, shuffle=True, random_state=rep).split(X):
        Xt, yt, Xs, ys = X.iloc[tr], y[tr], X.iloc[te], y[te]
        # inner OOF residuals on the training part
        oof = np.zeros(len(tr)); lo_o = np.zeros(len(tr)); hi_o = np.zeros(len(tr))
        for a_, b_ in KFold(5, shuffle=True, random_state=99).split(Xt):
            oof[b_] = med(Xt.iloc[a_], yt[a_], Xt.iloc[b_]); lo_o[b_] = qm(Xt.iloc[a_], yt[a_], Xt.iloc[b_], .05); hi_o[b_] = qm(Xt.iloc[a_], yt[a_], Xt.iloc[b_], .95)
        oofc = np.minimum(oof, 0); r = yt - oofc
        p = np.minimum(med(Xt, yt, Xs), 0)
        lo, hi = np.quantile(r, [.05, .95]); res["A"].append((p+lo, np.minimum(p+hi, 0), ys))
        tier_t = np.exp(oofc) >= .7; tier_s = np.exp(p) >= .7
        L = np.where(tier_s, np.quantile(r[tier_t], .05), np.quantile(r[~tier_t], .05)); H = np.where(tier_s, np.quantile(r[tier_t], .95), np.quantile(r[~tier_t], .95))
        res["B"].append((p+L, np.minimum(p+H, 0), ys))
        s = np.maximum(lo_o - yt, yt - hi_o); qhat = np.quantile(s, .9 * (1 + 1/len(s)))
        res["C"].append((qm(Xt, yt, Xs, .05) - qhat, np.minimum(qm(Xt, yt, Xs, .95) + qhat, 0), ys))
for k, v in res.items():
    lo = np.concatenate([a for a, _, _ in v]); hi = np.concatenate([b for _, b, _ in v]); yy = np.concatenate([c for *_, c in v])
    cov = np.mean((yy >= lo - 1e-9) & (yy <= hi + 1e-9)); w = np.exp(hi - lo)
    print(f"{k}: coverage {100*cov:4.1f}% | median width (hi/lo) x{np.median(w):.1f} | 75th x{np.quantile(w,.75):.1f}")
