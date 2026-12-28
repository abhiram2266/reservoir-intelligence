"""Bottom-part (dead zone) weak spot: the model over-predicts where the dead zone stays nearly empty.
Physical idea: in long, narrow lakes the river drops coarse silt as a delta far upstream (live zone), so less reaches
the dead zone near the dam. Clues (no survey data): lake length, elongation, shoreline development and mean depth
(GDW polygon), dead share, Churchill index. EXPLORE lakes only, grouped CV by lake (5 folds x 5 repeats).
Also: where do the big over-predictions sit (diagnosis)?

usage: python dead_weakspot.py
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltmodel import dead_X  # noqa: E402

d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
sh = pd.read_csv(ROOT / "data/benchmark/gap1_dam_shape.csv").drop_duplicates(["lake", "year_survey"])
d = d.merge(sh[["lake", "year_survey", "L_km", "elong", "sdi", "depth", "churchill", "log_ci", "hgt"]], on=["lake", "year_survey"], how="left")
E = d[d.part == "EXPLORE"].reset_index(drop=True)
E["f"] = (E.dead_loss / E.dead0).clip(.005, 1)
y = np.log(E.f.values)
print(f"EXPLORE dead-zone surveys {len(E)}; with lake shape {E.L_km.notna().sum()}")


def cv(extra):
    X = pd.concat([dead_X(E.age, E.dead0, E.gross0, E.catchment_km2, E.year_built), E[extra]], axis=1) if extra else \
        dead_X(E.age, E.dead0, E.gross0, E.catchment_km2, E.year_built)
    mono = [1] + [0] * (X.shape[1] - 1)
    P = np.zeros((5, len(E)))
    for rep in range(5):
        g = E.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
        for tr, te in GroupKFold(5).split(X, groups=g):
            m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300,
                                              monotonic_cst=mono, random_state=0)
            P[rep, te] = m.fit(X.iloc[tr], y[tr]).predict(X.iloc[te])
    p = np.clip(np.exp(P.mean(0)), .005, 1)
    return p


base = cv([])
err = np.abs(base / E.f.values - 1) * 100
E["pred"] = base; E["err"] = err; E["over"] = base / E.f.values
print(f"base median {np.median(err):.1f}%  (within 25% {np.mean(err <= 25):.0%})")
# diagnosis: who are the big over-predictions?
E["true_fill"] = E.f
q = E.over >= 3
print(f"\nbig over-predictions (>= 3x): {q.sum()} of {len(E)}")
for c in ["true_fill", "age", "dead0", "L_km", "elong", "depth", "churchill"]:
    a, b = E.loc[q, c], E.loc[~q, c]
    print(f"  {c:10s} over-predicted median {a.median():8.3f}   others {b.median():8.3f}")
E["dead_share"] = E.dead0 / E.gross0
print(f"  dead share over {E.loc[q, 'dead_share'].median():.3f} others {E.loc[~q, 'dead_share'].median():.3f}")
for extra in (["L_km"], ["elong"], ["L_km", "elong", "sdi", "depth"], ["churchill"], ["L_km", "elong", "depth", "churchill"]):
    p = cv(extra); e = np.abs(p / E.f.values - 1) * 100
    big = np.mean(p / E.f.values >= 3)
    print(f"+{'+'.join(extra):28s} median {np.median(e):5.1f}%  within 25% {np.mean(e <= 25):.0%}  big over-predictions {big:.0%} (base {np.mean(q):.0%})")
