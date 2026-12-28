"""Learned silt PLACEMENT vs the USBR area-reduction map, scored against laser-measured bed rise.

Truth: data/benchmark/silt_map/cells.csv (1 km cells of ICESat-2 minus SRTM-2000 bed rise, 71 lakes built
before 2000). Target per cell = rank of its deposit within its own lake (0..1): placement, not amount.
Clues (all available for ANY dam, no laser needed): occ, relh, d_inlet, d_dam, d_any_inlet, slope, depth0, ear.

Lakes split once (seed 2026): EXPLORE 70 % / CONFIRM 30 %, saved to lake_split.csv. Variants are chosen on
EXPLORE with leave-one-lake-out; CONFIRM is scored once. Score = per-lake Spearman(prediction, measured).

usage: python place_model.py explore | confirm <variant>
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

D = Path(__file__).resolve().parents[2] / "data" / "benchmark" / "silt_map"
c = pd.read_csv(D / "cells.csv")
c = c.groupby("rid").filter(lambda x: len(x) >= 8)
c["y"] = c.groupby("rid").dep.rank(pct=True)
c["along"] = c.d_inlet / (c.d_inlet + c.d_dam)            # 0 at the main inlet, 1 at the dam
for f in ["occ", "relh", "depth0", "ear", "slope", "d_inlet", "d_dam", "d_any_inlet", "along"]:
    c[f + "_r"] = c.groupby("rid")[f].rank(pct=True)          # within-lake ranks: lakes compare fairly

sp = D / "lake_split.csv"
if not sp.exists():
    lakes = np.array(sorted(c.rid.unique())); rng = np.random.default_rng(2026)
    conf = set(rng.choice(lakes, int(round(0.3 * len(lakes))), replace=False))
    pd.DataFrame({"rid": lakes, "split": ["CONFIRM" if l in conf else "EXPLORE" for l in lakes]}).to_csv(sp, index=False)
split = pd.read_csv(sp).set_index("rid").split
c["split"] = c.rid.map(split)

BASE = ["occ_r", "relh_r", "depth0_r", "slope_r", "d_inlet_r", "d_dam_r", "d_any_inlet_r"]
VARIANTS = {
    "ear": None,                                   # today's map
    "ridge": ("ridge", BASE),
    "ridge+ear": ("ridge", BASE + ["ear_r"]),
    "hgb": ("hgb", BASE),
    "hgb+ear": ("hgb", BASE + ["ear_r"]),
    "occ_only": ("ridge", ["occ_r"]),
    "hgb+ear+along": ("hgb", BASE + ["ear_r", "along_r"]),
    "hgb+ear-slope": ("hgb", [b for b in BASE if b != "slope_r"] + ["ear_r"]),
    "ours_noear": ("hgb", [b for b in BASE if b != "slope_r"] + ["along_r"]),
    "ours_anydam": ("hgb", ["occ_r", "depth0_r", "along_r", "d_inlet_r", "d_dam_r", "d_any_inlet_r"]),
    "hgb+ear+along-slope": ("hgb", [b for b in BASE if b != "slope_r"] + ["ear_r", "along_r"]),
}


def fit_pred(kind, cols, tr, te):
    X, Xt = tr[cols].fillna(0.5), te[cols].fillna(0.5)
    if kind == "ridge":
        m = Ridge(alpha=1.0).fit(X, tr.y)
    else:
        m = HistGradientBoostingRegressor(max_depth=3, max_iter=150, learning_rate=0.05,
                                          min_samples_leaf=40, random_state=0).fit(X, tr.y)
    return m.predict(Xt)


def score(df, name, loo=True, train=None):
    out = []
    for rid, te in df.groupby("rid"):
        if VARIANTS[name] is None:
            p = te.ear.to_numpy()
        else:
            tr = (df[df.rid != rid] if loo else train)
            p = fit_pred(*VARIANTS[name], tr, te)
        ok = np.isfinite(p)
        if ok.sum() >= 6 and np.unique(p[ok]).size > 2:
            out.append((rid, stats.spearmanr(p[ok], te.dep.to_numpy()[ok])[0]))
    return pd.Series(dict(out), name=name)


if sys.argv[1] == "explore":
    e = c[c.split == "EXPLORE"]
    names = sys.argv[2:] or list(VARIANTS)
    res = pd.concat([score(e, n) for n in set(names) | {"ear"}], axis=1)
    print(f"EXPLORE lakes {e.rid.nunique()}, cells {len(e)}")
    for n in names:
        v = res[n].dropna()
        w = stats.wilcoxon(res[n], res["ear"], nan_policy="omit").pvalue if n != "ear" else np.nan
        print(f"  {n:10s} median rho {v.median():+.3f}  mean {v.mean():+.3f}  rho>0 in {(v > 0).sum()}/{len(v)}  "
              f"better than ear in {(res[n] > res['ear']).sum()}  wilcoxon vs ear p={w:.3f}")
else:
    n = sys.argv[2]
    tr, te = c[c.split == "EXPLORE"], c[c.split == "CONFIRM"]
    a = score(te, n, loo=False, train=tr); b = score(te, "ear")
    j = pd.concat([a, b], axis=1).dropna()
    print(f"CONFIRM lakes {len(j)}: {n} median rho {j[n].median():+.3f} (rho>0 in {(j[n] > 0).sum()}), "
          f"ear {j.ear.median():+.3f} (rho>0 in {(j.ear > 0).sum()}); {n} better in {(j[n] > j.ear).sum()}/{len(j)}, "
          f"wilcoxon p={stats.wilcoxon(j[n], j.ear).pvalue:.4f}")
    j.to_csv(D / f"confirm_{n}.csv")
