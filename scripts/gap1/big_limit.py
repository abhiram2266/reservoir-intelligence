"""After the technique comparison: blends of unlike models, learning curve, twin-dam spread, where the error sits."""
from big_common import *
from joblib import Parallel, delayed
from sklearn.ensemble import HistGradientBoostingRegressor as HG
O = pd.concat([pd.read_csv(B / f) for f in ("big_trees_oof.csv", "big_deep_oof0.csv", "big_deep_oof1.csv")], axis=1)
D = ["physics + US + multi-task + states", "deep + US pretraining"]; T = ["our model now", "CatBoost + region, soil, rain", "ExtraTrees wide", "Bayesian GP + state + map"]
print(score({"our model now": O["our model now"].values, "trees + best deep": O[["our model now", D[0]]].mean(axis=1).values, "4 kinds + 2 deep": O[T + D].mean(axis=1).values, "all 18": O.drop(columns=["simple average of 6", "stacked (learned weights)"]).mean(axis=1).values}, "our model now"))
def lc(n, r, tr, te):
    ix = np.random.default_rng(r).permutation(tr)[:n]; p = HG(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=max(5, round(15 * n / 257)), random_state=0).fit(X.iloc[ix], y[ix]).predict(X.iloc[te]); return n, abs(p - y[te]).mean(), np.median(abs(np.exp(p) / H.f.values[te] - 1)) * 100
R = pd.DataFrame(Parallel(16)(delayed(lc)(n, r, tr, te) for n in (60, 100, 150, 200, 256) for r, tr, te in F), columns=["train_dams", "mean_log", "silt_med"]); print("\nlearning curve\n", R.groupby("train_dams").mean().round(3).to_string())
Z = ((X[["log_age", "log_gross", "log_catch", "year_built"]] / [np.log(1.35), np.log(1.6), np.log(1.6), 15]).values); d = abs(Z[:, None] - Z[None]).max(-1); i, j = np.where(np.triu(d < 1, 1)); g = abs(y[i] - y[j])
s = H.st.values[i] == H.st.values[j]
for lab, k in (("any state", s | True), ("same state", s)): print(f"twin dams ({lab}; age within 35%, size and catchment within 60%, built within 15 yr): {k.sum()} pairs, silt share differs by median {100 * (np.exp(np.median(g[k])) - 1):.0f}%, mean log diff {g[k].mean():.2f}")
e = abs(np.exp(O["our model now"]) / H.f - 1) * 100; print("\nmedian silt error by true silt share\n", e.groupby(pd.cut(H.f, [0, .03, .08, .15, .3, 1])).agg(["median", "size"]).round(0).to_string())
