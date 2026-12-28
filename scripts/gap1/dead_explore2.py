"""Gap 1, round 2 (EXPLORE lakes only; CONFIRM stays locked). Same truth and target as dead_explore.py.
Split: a lake locked as CONFIRM for the earlier gross-silt model (docs/paper/results/silt_split.csv) stays CONFIRM
here too (no leak when the two are combined later); other lakes are split 70/30 at random (seed 2026).
Adds: state (one-hot), rainfall (WorldClim), dam height, lat/lon (NRSD register match), and a physics-shaped
model: the dead zone fills fast then saturates, f = 1 - exp(-k * age), log k linear in the facts.
"""
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import least_squares
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler
ROOT = Path(__file__).resolve().parents[2]
t = pd.read_csv(ROOT / "data/benchmark/gap1_truth.csv")
h = t[(t.method == "hydrographic") & t.dead0.notna() & (t.year_survey > t.year_built) & (t.dead0 > 0)
      & t.catchment_km2.gt(0) & t.gross0.gt(0) & t.dead_loss.gt(0)].copy()
h["lake"] = h.state.str.lower() + "|" + h.name_river.str.lower()
old = pd.read_csv(ROOT / "docs/paper/results/silt_split_matched.csv")
old["lake"] = old.state.str.lower() + "|" + old.name_river.str.lower()
extra = old.drop_duplicates("lake").set_index("lake")[["part", "rain_mm", "height_m", "lat", "lon"]]
h = h.join(extra, on="lake")
rng = np.random.default_rng(2026)
new = np.array(sorted(set(h.lake[h.part.isna()]))); rng.shuffle(new)
h.loc[h.lake.isin(set(new[: int(0.3 * len(new))])), "part"] = "CONFIRM"
h["part"] = h.part.fillna("EXPLORE")
h["f"] = (h.dead_loss / h.dead0).clip(0.005, 1)
h["age"] = h.year_survey - h.year_built
h.to_csv(ROOT / "data/benchmark/gap1_dead_split.csv", index=False)
base = pd.DataFrame({"log_age": np.log(h.age), "log_dead0": np.log(h.dead0), "dead_share": h.dead0 / h.gross0,
                     "log_catch": np.log(h.catchment_km2), "log_gross": np.log(h.gross0),
                     "c_over_catch": np.log(h.gross0 / h.catchment_km2), "year_built": h.year_built}, index=h.index)
states = pd.get_dummies(h.state.str.replace("Uttrakhand", "Uttarakhand").str.replace("Maharashta", "Maharashtra"),
                        prefix="st", dtype=float)
more = pd.DataFrame({"rain": np.log(h.rain_mm), "height": np.log(h.height_m), "lat": h.lat, "lon": h.lon}, index=h.index)
E = h[h.part == "EXPLORE"]
print(f"truth {len(h)}: EXPLORE {len(E)}, CONFIRM {(h.part=='CONFIRM').sum()} (locked); EXPLORE with register match {E.rain_mm.notna().sum()}")

def run(X, fit, tag, sub=None):
    idx = E.index if sub is None else sub
    XE, y = X.loc[idx].fillna(X.loc[idx].median()), E.loc[idx]
    preds = np.zeros((10, len(idx)))
    for rep in range(10):
        for tr, te in KFold(5, shuffle=True, random_state=rep).split(XE):
            sc = StandardScaler().fit(XE.iloc[tr])
            preds[rep, te] = fit(sc.transform(XE.iloc[tr]), y.iloc[tr], sc.transform(XE.iloc[te]), y.iloc[te])
    p = np.clip(preds.mean(0), 0.005, 1) * y.dead0.values
    e = np.abs(p / y.dead_loss.values - 1)
    print(f"{tag:46s} n={len(idx):3d} median err {100*np.median(e):5.1f}% | <=25% {100*np.mean(e<=.25):4.1f}% | <=50% {100*np.mean(e<=.5):4.1f}%")
    return e

ridge = lambda xt, yt, xs, ys: RidgeCV(alphas=np.logspace(-2, 3, 30)).fit(xt, yt.f).predict(xs)
gbm = lambda xt, yt, xs, ys: GradientBoostingRegressor(n_estimators=300, max_depth=2, learning_rate=.03, subsample=.8,
                                                       random_state=0).fit(xt, yt.f).predict(xs)
def phys(xt, yt, xs, ys, lam=1.0):
    """f = 1 - exp(-exp(a + X b) * age); fit on log f error, ridge penalty lam on b."""
    age_t, age_s = yt.age.values, ys.age.values
    def res(w):
        k = np.exp(w[0] + xt @ w[1:]); f = 1 - np.exp(-k * age_t)
        return np.r_[np.log(np.clip(f, 1e-4, 1)) - np.log(yt.f.values), np.sqrt(lam) * w[1:]]
    w = least_squares(res, np.r_[np.log(0.03), np.zeros(xt.shape[1])]).x
    return 1 - np.exp(-np.exp(w[0] + xs @ w[1:]) * age_s)

b_noage = base.drop(columns=["log_age"])
run(base, ridge, "ridge: facts")
run(base, gbm, "trees: facts")
run(b_noage, phys, "physics fill curve: facts")
run(pd.concat([base, states], axis=1), ridge, "ridge: facts + state")
run(pd.concat([b_noage, states], axis=1), phys, "physics fill curve: facts + state")
m = E.index[E.rain_mm.notna()]
print("-- on EXPLORE lakes matched to the register only --")
run(base, ridge, "ridge: facts", m)
run(pd.concat([base, more], axis=1), ridge, "ridge: facts + rain/height/lat/lon", m)
run(pd.concat([base, more], axis=1), gbm, "trees: facts + rain/height/lat/lon", m)
run(pd.concat([b_noage, more], axis=1), phys, "physics: facts + rain/height/lat/lon", m)
