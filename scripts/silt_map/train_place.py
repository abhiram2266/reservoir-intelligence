"""Train the product silt-PLACEMENT model on all 71 laser lakes; saves data/models/silt_place.joblib + meta.

Clues (any dam): within-lake ranks of occ (JRC water occurrence), depth0 (pre-laser depth map), along (0 main inlet
-> 1 dam), d_inlet, d_dam, d_any_inlet. Target: within-lake rank of the laser-measured bed rise.
Contrast: how much thicker silt is where the model says "most" vs "least", measured on the laser truth with
leave-one-lake-out predictions (top 30 % vs bottom 30 % of predicted cells, mean deposit / lake mean deposit).
A model without occ is saved as the fallback for dams with no occurrence grid.
"""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data" / "benchmark" / "silt_map"
FULL = ["occ_r", "depth0_r", "along_r", "d_inlet_r", "d_dam_r", "d_any_inlet_r"]
NOOCC = FULL[1:]

c = pd.read_csv(D / "cells.csv").groupby("rid").filter(lambda x: len(x) >= 8).copy()
c["y"] = c.groupby("rid").dep.rank(pct=True)
c["along"] = c.d_inlet / (c.d_inlet + c.d_dam)
for f in ["occ", "depth0", "along", "d_inlet", "d_dam", "d_any_inlet"]:
    c[f + "_r"] = c.groupby("rid")[f].rank(pct=True)


def hgb():
    return HistGradientBoostingRegressor(max_depth=3, max_iter=150, learning_rate=0.05, min_samples_leaf=40, random_state=0)


def contrast(cols):
    diffs = []
    for rid, te in c.groupby("rid"):
        tr = c[c.rid != rid]
        p = hgb().fit(tr[cols].fillna(0.5), tr.y).predict(te[cols].fillna(0.5))
        r = pd.Series(p).rank(pct=True).to_numpy()
        m = te.dep.mean()
        if m <= 0.2 or len(te) < 10:                  # lakes with ~no measured rise carry no contrast information
            continue
        diffs.append((te.dep[r >= 0.7].mean() - te.dep[r <= 0.3].mean()) / m)
    return float(np.median(diffs)), len(diffs)


out = {}
for name, cols in (("full", FULL), ("noocc", NOOCC)):
    m = hgb().fit(c[cols].fillna(0.5), c.y)
    d, n = contrast(cols)
    out[name] = {"model": m, "cols": cols, "contrast": d, "contrast_lakes": n}
    print(name, "contrast top30-bottom30 / mean =", round(d, 3), "over", n, "lakes")

meta = {"trained_lakes": int(c.rid.nunique()), "cells": int(len(c)),
        "truth": "ICESat-2 2018-26 minus SRTM 2000 bed rise, 1 km cells, lakes built before 2000",
        "locked_test": "21 CONFIRM lakes: per-lake Spearman +0.151 vs USBR curves +0.159 (9/21 better, p = 0.25): "
                       "as good as the standard curves, not better",
        "contrast": {k: v["contrast"] for k, v in out.items()}}
(ROOT / "data" / "models").mkdir(exist_ok=True)
joblib.dump({k: {kk: vv for kk, vv in v.items()} for k, v in out.items()}, ROOT / "data" / "models" / "silt_place.joblib")
(ROOT / "data" / "models" / "silt_place_meta.json").write_text(json.dumps(meta, indent=1))
print(meta)
