"""Train the whole-lake silt model for what a boat survey delivers: today's capacity. EXPLORE lakes only, lake-grouped
5-fold CV x 5 repeats; book inputs, so only the silt model differs. Compared: what the model is trained to fit."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltmodel import total_X  # noqa: E402

t = pd.read_csv(ROOT / "data/benchmark/gap1_truth.csv"); t["lake"] = (t.state.fillna("").str.lower() + "|" + t.name_river.fillna("").str.lower()).str.strip()
H = t[(t.method == "hydrographic") & t.gross0.gt(0) & t.gross_loss.gt(0) & t.year_survey.gt(t.year_built) & t.catchment_km2.gt(0)].copy()
part = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake").part
H = H[H.lake.map(part) == "EXPLORE"].reset_index(drop=True)
H["f"] = (H.gross_loss / H.gross0).clip(1e-4, .95)
X = total_X(H.year_survey - H.year_built, H.gross0, H.catchment_km2, H.year_built)
hgb = lambda loss, **k: (lambda: HistGradientBoostingRegressor(loss=loss, max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, random_state=0, **k))
# name: (model maker, target transform, inverse)
V = {"now: abs loss, log silt share": (hgb("absolute_error"), np.log, np.exp),
     "abs loss, silt share": (hgb("absolute_error"), lambda f: f, lambda p: p),
     "abs loss, log capacity left": (hgb("absolute_error"), lambda f: np.log(1 - f), lambda p: 1 - np.exp(p)),
     "squared loss, silt share": (hgb("squared_error"), lambda f: f, lambda p: p),
     "abs loss, sqrt silt share": (hgb("absolute_error"), np.sqrt, lambda p: np.clip(p, 0, None) ** 2)}
R = {}
for name, (mk, fw, inv) in V.items():
    P = np.zeros((5, len(H)))
    for rep in range(5):
        g = H.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(H.lake.unique()))})
        for tr, te in GroupKFold(5).split(X, groups=g):
            P[rep, te] = inv(mk().fit(X.iloc[tr], fw(H.f.values[tr])).predict(X.iloc[te]))
    R[name] = np.clip(P.mean(0), 0, .95)
R["blend: now + abs share"] = (R["now: abs loss, log silt share"] + R["abs loss, silt share"]) / 2
last = H.sort_values("year_survey").drop_duplicates("lake", keep="last").index      # one survey per lake, as in the table
print(f"EXPLORE: {len(H)} surveys, {H.lake.nunique()} lakes; scored on latest survey per lake (n={len(last)})")
for name, p in R.items():
    cap = np.abs((1 - p) / (1 - H.f) - 1)[last] * 100; silt = np.abs(p / H.f - 1)[last] * 100
    print(f"  {name:34s} today's capacity: median {cap.median():4.1f}%  within 10% {np.mean(cap <= 10):.0%}  90th {cap.quantile(.9):5.1f}%"
          f"  | silt median {silt.median():5.1f}%")
