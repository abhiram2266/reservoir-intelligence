"""Gap 1, model selection on EXPLORE lakes only (5-fold CV x 10). The winner is then run ONCE on CONFIRM by
dead_confirm.py. Candidates differ in target (fraction vs log fraction), loss (squared vs absolute), age constraint
(monotone: older dam -> never less filled), and averaging (ridge + trees).
"""
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler
ROOT = Path(__file__).resolve().parents[2]
FEATS = ["log_age", "log_dead0", "dead_share", "log_catch", "log_gross", "c_over_catch", "year_built"]


def features(h):
    return pd.DataFrame({"log_age": np.log(h.age), "log_dead0": np.log(h.dead0), "dead_share": h.dead0 / h.gross0,
                         "log_catch": np.log(h.catchment_km2), "log_gross": np.log(h.gross0),
                         "c_over_catch": np.log(h.gross0 / h.catchment_km2), "year_built": h.year_built}, index=h.index)[FEATS]


MONO = [1, 0, 0, 0, 0, 0, 0]          # fraction filled never falls with age
MODELS = {
    "gbm_sq_f": lambda: ("f", GradientBoostingRegressor(n_estimators=300, max_depth=2, learning_rate=.03, subsample=.8, random_state=0)),
    "gbm_abs_logf": lambda: ("logf", GradientBoostingRegressor(loss="absolute_error", n_estimators=400, max_depth=2, learning_rate=.03, subsample=.8, random_state=0)),
    "hgb_mono_logf": lambda: ("logf", HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, monotonic_cst=MONO, random_state=0)),
    "hgb_mono_f": lambda: ("f", HistGradientBoostingRegressor(max_depth=3, learning_rate=.04, max_iter=300, monotonic_cst=MONO, random_state=0)),
    "rf_f": lambda: ("f", RandomForestRegressor(n_estimators=400, min_samples_leaf=5, random_state=0)),
}


def fit_predict(name, Xt, yt, Xs):
    if name == "avg_ridge_gbm":
        a = fit_predict("ridge_f", Xt, yt, Xs); b = fit_predict("gbm_sq_f", Xt, yt, Xs)
        return (a + b) / 2
    if name == "ridge_f":
        sc = StandardScaler().fit(Xt)
        return RidgeCV(alphas=np.logspace(-2, 3, 30)).fit(sc.transform(Xt), yt.f).predict(sc.transform(Xs))
    target, m = MODELS[name]()
    y = yt.f if target == "f" else np.log(yt.f)
    p = m.fit(Xt, y).predict(Xs)
    return p if target == "f" else np.exp(p)


def errors(pred_f, h):
    p = np.clip(pred_f, .005, 1) * h.dead0.values
    return np.abs(p / h.dead_loss.values - 1)


if __name__ == "__main__":
    d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
    E = d[d.part == "EXPLORE"]; X = features(E)
    res = {}
    for name in ["ridge_f", *MODELS, "avg_ridge_gbm"]:
        preds = np.zeros((10, len(E)))
        for rep in range(10):
            for tr, te in KFold(5, shuffle=True, random_state=rep).split(X):
                preds[rep, te] = fit_predict(name, X.iloc[tr], E.iloc[tr], X.iloc[te])
        e = errors(preds.mean(0), E)
        res[name] = np.median(e)
        print(f"{name:15s} median err {100*np.median(e):5.1f}% | <=25% {100*np.mean(e<=.25):4.1f}% | <=50% {100*np.mean(e<=.5):4.1f}%")
    print("WINNER:", min(res, key=res.get))
