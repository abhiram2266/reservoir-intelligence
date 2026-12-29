"""Boosted-tree families, Bayesian regional models, stacking. usage: big_trees.py (tool venv)"""
from big_common import *
import warnings; warnings.filterwarnings("ignore")
from joblib import Parallel, delayed
from scipy.optimize import minimize, nnls
from sklearn.ensemble import HistGradientBoostingRegressor, ExtraTreesRegressor
from sklearn.svm import SVR
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
def hgb(XA, ya, XB): return HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, random_state=0).fit(XA, ya).predict(XB)
def lgbm(XA, ya, XB):
    import lightgbm as L
    return L.LGBMRegressor(objective="l1", n_estimators=400, learning_rate=.03, num_leaves=8, min_child_samples=12, subsample=.8, subsample_freq=1, colsample_bytree=.8, reg_lambda=3, n_jobs=1, verbose=-1).fit(XA, ya).predict(XB)
def xgb(XA, ya, XB):
    import xgboost as G
    return G.XGBRegressor(objective="reg:absoluteerror", n_estimators=400, learning_rate=.03, max_depth=3, min_child_weight=8, subsample=.8, colsample_bytree=.8, reg_lambda=3, n_jobs=1).fit(XA, ya).predict(XB)
def dart(XA, ya, XB):
    import xgboost as G
    return G.XGBRegressor(booster="dart", rate_drop=.1, objective="reg:absoluteerror", n_estimators=200, learning_rate=.06, max_depth=3, min_child_weight=8, subsample=.8, n_jobs=1).fit(XA, ya).predict(XB)
def cat(XA, ya, XB):
    from catboost import CatBoostRegressor
    A, C = XA.copy(), XB.copy(); cf = []
    if "st" in A: A["st"] = A.st.astype(int); C["st"] = C.st.astype(int); cf = ["st"]
    return CatBoostRegressor(loss_function="MAE", iterations=500, learning_rate=.04, depth=4, l2_leaf_reg=5, cat_features=cf, thread_count=1, verbose=0, allow_writing_files=False, random_seed=0).fit(A, ya).predict(C)
def et(XA, ya, XB): return ExtraTreesRegressor(200, min_samples_leaf=5, random_state=0, n_jobs=1).fit(XA.fillna(-9), ya).predict(XB.fillna(-9))
def svr(XA, ya, XB):
    c = ["log_age", "log_gross", "log_catch", "year_built"]; return make_pipeline(StandardScaler(), SVR(C=1, epsilon=.2, gamma=.1)).fit(XA[c], ya).predict(XB[c])
def gp(XA, ya, XB, space=True):
    """Gaussian process: smooth curve in dam facts + state effect (partial pooling) + map effect, all strengths learned from the data."""
    c = ["log_age", "log_gross", "log_catch", "year_built"]; m, s = XA[c].mean(), XA[c].std(); a, b = ((XA[c] - m) / s).values, ((XB[c] - m) / s).values
    mu = ya.mean(); r = ya - mu; sa, sb = XA.st.values, XB.st.values; la, lb = XA[["lat", "lon"]].values, XB[["lat", "lon"]].values
    def K(p, u, v, su, sv, lu, lv):
        e = np.exp(p); d = (((u[:, None] - v[None]) / e[1:5]) ** 2).sum(-1); k = e[0] * np.exp(-.5 * d) + e[5] * (u @ v.T + 1) + e[6] * (su[:, None] == sv[None])
        if space: q = ((lu[:, None] - lv[None]) ** 2).sum(-1); k = k + e[7] * np.where(np.isnan(q), 0, np.exp(-.5 * q / e[8] ** 2))
        return k
    def nll(p):
        L = np.linalg.cholesky(K(p, a, a, sa, sa, la, la) + (np.exp(p[9]) + 1e-6) * np.eye(len(r))); z = np.linalg.solve(L, r); return .5 * z @ z + np.log(np.diag(L)).sum() + .05 * (p ** 2).sum()
    p = minimize(nll, np.log([.3, 1.5, 1.5, 1.5, 1.5, .1, .1, .1, 2., .5]), method="L-BFGS-B", bounds=[(-5, 3)] * 10, options={"maxiter": 25}).x
    return mu + K(p, b, a, sb, sa, lb, la) @ np.linalg.solve(K(p, a, a, sa, sa, la, la) + (np.exp(p[9]) + 1e-6) * np.eye(len(r)), r)
M = {"our model now": (hgb, X), "LightGBM": (lgbm, X), "XGBoost": (xgb, X), "XGBoost DART": (dart, X), "CatBoost": (cat, X), "CatBoost + region, soil, rain": (cat, W), "LightGBM + region, soil, rain": (lgbm, W),
     "Bayesian GP + state": (lambda a, b, c: gp(a, b, c, False), W), "Bayesian GP + state + map": (gp, W), "ExtraTrees wide": (et, W), "SVR": (svr, X)}
STACK = ["our model now", "CatBoost", "CatBoost + region, soil, rain", "ExtraTrees wide", "SVR", "LightGBM"]
def job(n, k, j):
    r, tr, te = F[k]; fn, Z = M[n]
    if j < 0: return n, k, j, te, fn(Z.iloc[tr], y[tr], Z.iloc[te])
    ia, ib = list(KFold(4, shuffle=True, random_state=99).split(tr))[j]; return n, k, j, ib, fn(Z.iloc[tr[ia]], y[tr[ia]], Z.iloc[tr[ib]])
if __name__ == "__main__":
    J = [(n, k, -1) for n in M for k in range(25)] + [(n, k, j) for n in STACK for k in range(25) for j in range(4)]
    P = {n: np.zeros((REPS, len(H))) for n in M}; I = {(n, k): np.zeros(len(F[k][1])) for n in STACK for k in range(25)}; O = {}
    for n, k, j, ix, p in Parallel(16)(delayed(job)(*a) for a in J):
        if j < 0: P[n][F[k][0], ix] = p; O[n, k] = p
        else: I[n, k][ix] = p
    P["simple average of 6"] = np.mean([P[n] for n in STACK], 0); P["stacked (learned weights)"] = np.zeros((REPS, len(H)))
    for k, (r, tr, te) in enumerate(F):          # weights learned inside the training lakes only
        A = np.c_[tuple(I[n, k] for n in STACK)]; C = np.c_[tuple(O[n, k] for n in STACK)]
        w = minimize(lambda w: abs(A @ w[:-1] + w[-1] - y[tr]).mean() + .02 * (w[:-1] ** 2).sum(), np.r_[np.ones(6) / 6, 0], method="L-BFGS-B", bounds=[(0, 1)] * 6 + [(-1, 1)]).x
        P["stacked (learned weights)"][r, te] = C @ w[:-1] + w[-1]
    Q = {n: p.mean(0) for n, p in P.items()}; pd.DataFrame(Q).to_csv(B / "big_trees_oof.csv", index=False); print(len(H), "lakes"); print(score(Q, "our model now"))
