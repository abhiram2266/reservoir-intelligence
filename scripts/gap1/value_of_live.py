"""Gap 1: value of knowing the LIVE-zone silt for predicting DEAD-zone silt (EXPLORE lakes only).
Adds the live-zone silt (as % of live capacity) to the facts model, with no noise (perfect measurement) and with
Gaussian noise of 2, 5 and 8 % of live capacity (our satellite measurement is ~5 %). 10 noise draws each.
"""
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.model_selection import KFold
ROOT = Path(__file__).resolve().parents[2]
h = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
h = h[(h.part == "EXPLORE") & h.live0.gt(0) & h.live_loss.notna()].copy()
base = pd.DataFrame({"log_age": np.log(h.age), "log_dead0": np.log(h.dead0), "dead_share": h.dead0 / h.gross0,
                     "log_catch": np.log(h.catchment_km2), "log_gross": np.log(h.gross0),
                     "c_over_catch": np.log(h.gross0 / h.catchment_km2), "year_built": h.year_built}, index=h.index)
live_pct = 100 * h.live_loss / h.live0

def run(X, tag, reps=10):
    preds = np.zeros((reps, len(h)))
    for rep in range(reps):
        for tr, te in KFold(5, shuffle=True, random_state=rep).split(X):
            m = GradientBoostingRegressor(n_estimators=300, max_depth=2, learning_rate=.03, subsample=.8, random_state=0)
            preds[rep, te] = m.fit(X.iloc[tr], h.f.iloc[tr]).predict(X.iloc[te])
    p = np.clip(preds.mean(0), .005, 1) * h.dead0.values
    e = np.abs(p / h.dead_loss.values - 1)
    return np.median(e), np.mean(e <= .25), np.mean(e <= .5)

print(f"EXPLORE lakes with live truth: {len(h)}")
r = run(base, "facts only"); print(f"{'facts only':38s} median err {100*r[0]:5.1f}% | <=25% {100*r[1]:4.1f}% | <=50% {100*r[2]:4.1f}%")
rng = np.random.default_rng(0)
for sd in [0, 2, 5, 8]:
    rs = []
    for k in range(1 if sd == 0 else 10):
        noisy = live_pct + rng.normal(0, sd, len(h))
        rs.append(run(base.assign(live_pct=noisy.values), "", reps=3))
    r = np.mean(rs, 0)
    print(f"{'facts + live silt, noise ' + str(sd) + '% of live':38s} median err {100*r[0]:5.1f}% | <=25% {100*r[1]:4.1f}% | <=50% {100*r[2]:4.1f}%")
