"""Would a neural network (deep learning) beat our tree model? Same inputs, same lake-grouped CV (5 folds x 5 repeats),
EXPLORE lakes only. Networks: small and medium MLPs (scaled inputs, early stopping), an ensemble of 5, and a
tree + network average. Error: median |% error| of the silt fraction.

usage: python nn_vs_trees.py
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltmodel import total_X, dead_X  # noqa: E402

t = pd.read_csv(ROOT / "data/benchmark/gap1_truth.csv")
t["lake"] = (t.state.fillna("").str.lower() + "|" + t.name_river.fillna("").str.lower()).str.strip()
part = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")[["lake", "part"]].drop_duplicates("lake")
H = t[(t.method == "hydrographic") & t.gross0.gt(0) & t.gross_loss.gt(0) & t.year_survey.gt(t.year_built) & t.catchment_km2.gt(0)].copy()
H = H.merge(part, on="lake", how="left"); H = H[H.part.ne("CONFIRM")].reset_index(drop=True)   # locked lakes never touched
H["f"] = H.gross_loss / H.gross0
D = H[H.dead0.gt(0) & H.dead_loss.gt(0)].reset_index(drop=True); D["f"] = (D.dead_loss / D.dead0).clip(.005, 1)


def tree(mono):
    return lambda: HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300,
                                                 min_samples_leaf=15, monotonic_cst=mono, random_state=0)


def mlp(h, seed=0):
    return lambda: make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=h, alpha=1e-2, learning_rate_init=3e-3, max_iter=3000,
                                                                early_stopping=True, n_iter_no_change=50, random_state=seed))


def cv(df, X, makers):
    y = np.log(df.f.values); P = np.zeros((5, len(df)))
    for rep in range(5):
        g = df.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(df.lake.unique()))})
        for tr, te in GroupKFold(5).split(X, groups=g):
            P[rep, te] = np.mean([m().fit(X.iloc[tr], y[tr]).predict(X.iloc[te]) for m in makers], axis=0)
    p = np.clip(np.exp(P.mean(0)), .001, 1)
    return np.median(np.abs(p / df.f.values - 1) * 100), np.mean(np.abs(p / df.f.values - 1) <= .25)


for lab, df, X, mono in (("whole lake", H, total_X(H.age if "age" in H else H.year_survey - H.year_built, H.gross0, H.catchment_km2, H.year_built), None),
                         ("bottom part", D, dead_X(D.year_survey - D.year_built, D.dead0, D.gross0, D.catchment_km2, D.year_built), [1, 0, 0, 0, 0, 0, 0])):
    print(f"\n{lab} silt (n={len(df)} surveys, {df.lake.nunique()} lakes):")
    for name, mk in (("our tree model", [tree(mono)]), ("network small (16)", [mlp((16,))]),
                     ("network deep (64,32,16)", [mlp((64, 32, 16))]),
                     ("5 networks averaged", [mlp((32, 16), s) for s in range(5)]),
                     ("tree + network average", [tree(mono), mlp((32, 16))])):
        m, w = cv(df, X, mk)
        print(f"  {name:26s} median error {m:5.1f}%   within 25% {w:.0%}")
