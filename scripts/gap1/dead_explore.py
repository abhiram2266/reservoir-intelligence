"""Gap 1: how predictable is DEAD-zone silt from facts known for every dam (no survey of that dam)?
Hydrographic truth only. Lakes split once (seed 2026): 70% EXPLORE (5-fold CV x10 here), 30% CONFIRM (untouched).
Target: fraction of the dead zone lost, f = dead_loss / dead0 (clipped 0..1); dead_loss = f * dead0.
Features: age, log dead0, dead share of gross (dead0/gross0), log catchment, log gross0, gross0/catchment,
year built. Error reported on dead_loss (MCM) as plain % error |pred/true - 1| and within 25 / 50 %.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import KFold
ROOT = Path(__file__).resolve().parents[2]
t = pd.read_csv(ROOT / "data/benchmark/gap1_truth.csv")
h = t[(t.method == "hydrographic") & t.dead0.notna() & (t.year_survey > t.year_built) & (t.dead0 > 0)
      & t.catchment_km2.gt(0) & t.gross0.gt(0)].copy()
h = h[(h.dead_loss > 0)]                                     # negative/zero losses = survey artefacts
h["f"] = (h.dead_loss / h.dead0).clip(0, 1)
h["age"] = h.year_survey - h.year_built
X = pd.DataFrame({"log_age": np.log(h.age), "log_dead0": np.log(h.dead0), "dead_share": h.dead0 / h.gross0,
                  "log_catch": np.log(h.catchment_km2), "log_gross": np.log(h.gross0),
                  "c_over_catch": np.log(h.gross0 / h.catchment_km2), "year_built": h.year_built})
rng = np.random.default_rng(2026)
lakes = h.name_river.unique(); rng.shuffle(lakes)
confirm = set(lakes[: int(0.3 * len(lakes))])
h["split"] = np.where(h.name_river.isin(confirm), "CONFIRM", "EXPLORE")
h.assign(**X).to_csv(ROOT / "data/benchmark/gap1_dead_split.csv", index=False)
E = h[h.split == "EXPLORE"]; XE = X.loc[E.index]
print(f"dead-zone truth: {len(h)} sonar surveys; EXPLORE {len(E)}, CONFIRM {len(h)-len(E)} (locked)")
print(f"fraction of dead zone lost: median {h.f.median():.2f}, quartiles {h.f.quantile(.25):.2f}-{h.f.quantile(.75):.2f}")

def scores(pred_loss, true_loss, tag):
    e = np.abs(pred_loss / true_loss - 1)
    print(f"{tag:42s} median error {100*np.median(e):5.1f}% | within 25% {100*np.mean(e<=.25):4.1f}% | within 50% {100*np.mean(e<=.5):4.1f}%")

def cv(model_fn, target="f"):
    preds = np.zeros((10, len(E)))
    for rep in range(10):
        for tr, te in KFold(5, shuffle=True, random_state=rep).split(XE):
            preds[rep, te] = model_fn(XE.iloc[tr], E.iloc[tr], XE.iloc[te])
    return preds.mean(0)

tl = E.dead_loss.values
scores(np.median(E.f) * E.dead0.values, tl, "A. same fraction for every dam")
p = cv(lambda xt, et, xs: np.full(len(xs), np.median(et.dead_loss / et.dead0 / et.age)) * np.exp(xs.log_age) )
scores(np.clip(p, 0, 1) * E.dead0.values, tl, "B. same fraction per year x age")
p = cv(lambda xt, et, xs: RidgeCV(alphas=np.logspace(-2, 3, 20)).fit(xt, et.f).predict(xs))
scores(np.clip(p, .01, 1) * E.dead0.values, tl, "C. ridge on facts -> fraction")
p = cv(lambda xt, et, xs: GradientBoostingRegressor(n_estimators=300, max_depth=2, learning_rate=.03, subsample=.8,
                                                     random_state=0).fit(xt, et.f).predict(xs))
scores(np.clip(p, .01, 1) * E.dead0.values, tl, "D. boosted trees on facts -> fraction")
lg = lambda xt, et, xs: RidgeCV(alphas=np.logspace(-2, 3, 20)).fit(xt, np.log(et.dead_loss)).predict(xs)
p = np.exp(cv(lg))
scores(np.minimum(p, E.dead0.values), tl, "E. ridge on facts -> log dead silt")
