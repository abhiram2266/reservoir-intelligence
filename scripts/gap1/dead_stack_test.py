"""Bottom part, new clues (EXPLORE only, lake-grouped CV 5x3, clean book inputs and app-like noisy inputs):
  +total : our held-out whole-lake silt estimate (fraction and MCM relative to the bottom size) as a clue
  +place : latitude, longitude, rainfall (regional soil/rain regime)
  +knn   : median bottom fill of the 5 nearest TRAINING dams (distance on the map)
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltmodel import dead_X, total_X  # noqa: E402

d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
E = d[(d.part == "EXPLORE") & d.gross_loss.gt(0)].reset_index(drop=True)
E["fd"] = (E.dead_loss / E.dead0).clip(.005, 1); E["ft"] = E.gross_loss / E.gross0
rng = np.random.default_rng(11)


def hgb(mono=None):
    return HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300,
                                         min_samples_leaf=10, monotonic_cst=mono, random_state=0)


def knn_fill(tr_idx, te_idx, k=5):
    out = np.full(len(te_idx), np.nan); T = E.iloc[tr_idx].dropna(subset=["lat", "lon"])
    for j, i in enumerate(te_idx):
        if np.isnan(E.lat[i]):
            continue
        dd = np.hypot(T.lat - E.lat[i], (T.lon - E.lon[i]) * np.cos(np.radians(E.lat[i])))
        out[j] = np.log(T.fd.values[np.argsort(dd.values)[:k]]).mean()
    return out


def run(clues, noise):
    errs = []
    for rep in range(3):
        g = E.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
        gz, dz = E.gross0.values, E.dead0.values
        if noise:
            gz = E.gross0.values * np.exp(rng.normal(0, .03, len(E)))
            dz = np.clip(gz - (E.gross0 - E.dead0).values * np.exp(rng.normal(0, .06, len(E))), .005 * gz, None)
        P = np.zeros(len(E))
        for tr, te in GroupKFold(5).split(E, groups=g):
            def feats(idx, g0, d0, inner):
                X = dead_X(E.age.values[idx], d0[idx], g0[idx], E.catchment_km2.values[idx], E.year_built.values[idx])
                if "total" in clues:
                    X["tot_hat"] = inner
                    X["tot_vs_dead"] = inner + np.log(g0[idx] / d0[idx])
                if "place" in clues:
                    for c in ("lat", "lon", "rain_mm"):
                        X[c] = E[c].values[idx]
                return X
            inner_tr = inner_te = None
            if "total" in clues:   # held-out total-silt estimate: inner CV on training dams, outer model for test
                Xt = total_X(E.age, E.gross0, E.catchment_km2, E.year_built)
                inner_tr = np.zeros(len(tr))
                for a, b in GroupKFold(5).split(tr, groups=g.values[tr]):
                    inner_tr[b] = hgb().fit(Xt.iloc[tr[a]], np.log(E.ft.values[tr[a]])).predict(Xt.iloc[tr[b]])
                Xtn = total_X(E.age, gz, E.catchment_km2, E.year_built)
                inner_te = hgb().fit(Xt.iloc[tr], np.log(E.ft.values[tr])).predict(Xtn.iloc[te])
            Xtr = feats(tr, E.gross0.values, E.dead0.values, inner_tr); Xte = feats(te, gz, dz, inner_te)
            if "knn" in clues:
                ktr = np.zeros(len(tr))
                for a, b in GroupKFold(5).split(tr, groups=g.values[tr]):
                    ktr[b] = knn_fill(tr[a], tr[b])
                Xtr["knn"] = ktr; Xte["knn"] = knn_fill(tr, te)
            mono = [1] + [0] * (Xtr.shape[1] - 1)
            P[te] = np.exp(hgb(mono).fit(Xtr, np.log(E.fd.values[tr])).predict(Xte)).clip(.005, 1) * dz[te]
        errs.append(np.abs(P / E.dead_loss.values - 1) * 100)
    e = np.concatenate(errs)
    return f"median {np.median(e):5.1f}%  >3x {np.mean(e > 200):.0%}  within 25% {np.mean(e <= 25):.0%}"


for clues in ((), ("total",), ("place",), ("knn",), ("total", "place"), ("total", "knn"), ("total", "place", "knn")):
    print(f"+{'+'.join(clues) or 'none':18s} clean: {run(clues, False)}   app-like: {run(clues, True)}")
