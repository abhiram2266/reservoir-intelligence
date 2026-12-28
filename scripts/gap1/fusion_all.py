"""Combine the survey-free silt model with satellite measurements, to cut the error. Surveys are truth only.

For every app dam with a CWC hydrographic survey:
  truth  : survey gross loss (MCM) in the survey year
  model  : ris.siltmodel estimate for the survey year, held-out fold (the dam's survey never seen), app inputs
  laser  : ICESat-2 minus SRTM-2000 bed rise (docs/paper/results/laser_silt_v2.jsonl): whole-lake rate since 2000
  band   : satellite area-level curve vs the ORIGINAL design capacity table in the band the satellite sees
           (data/benchmark/gap1_ear_band.csv); tables revised after a survey are dropped (they carry survey data)
Fusion = ridge regression in log space with "is this measurement available / detected" indicators; scored with
leave-one-lake-out. Metric: median |error| % of the survey loss, also within 25 / 50 %.

usage: python fusion_all.py
"""
import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ris import catalog, scene, siltmodel, store  # noqa: E402

t = pd.read_csv(ROOT / "data/benchmark/gap1_truth.csv")
t["lake"] = (t.state.fillna("").str.lower() + "|" + t.name_river.fillna("").str.lower()).str.strip()
hyd = set(t[t.method == "hydrographic"].lake)
laser = {}
for l in open(ROOT / "docs/paper/results" / __import__("os").environ.get("LASER_FILE", "laser_silt_v2.jsonl")):
    j = json.loads(l); laser[j["rid"]] = j
band = pd.read_csv(ROOT / "data/benchmark/gap1_ear_band.csv").set_index("rid")

rows = []
for p in glob.glob(str(ROOT / "data/results/*/validation_survey.json")):
    rid = Path(p).parent.name
    if not rid.startswith("gdw-"):
        continue
    res = catalog.get_reservoir(int(rid.split("-")[1]))
    if res is None:
        continue
    s = scene.survey_record(res); g = s.get("gross") or {}
    key = scene.lake_key(res)
    if not g.get("loss_mcm") or key not in hyd:
        continue
    a = res.attrs
    yb, cap = a.get("year_dam"), a.get("cap_mcm")
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm")
    ys = float(g["year_survey"])
    if not (yb and cap and catch) or ys <= yb:
        continue
    e = siltmodel.estimate(float(yb), float(cap), float(catch), ys, scene._design_live(res), key)
    r = {"rid": rid, "name": res.name, "lake": key, "truth": float(g["loss_mcm"]), "model": e["loss_mcm"],
         "cap": float(cap), "age": ys - float(yb), "yb": float(yb)}
    L = laser.get(rid) or {}
    if L.get("whole_rate") is not None and float(yb) <= 1999:
        r["laser_loss"] = float(L["whole_rate"]) * (ys - float(yb))
        r["laser_det"] = bool(L.get("detected")) and L["whole_rate"] > 0
    if rid in band.index:
        b = band.loc[rid]
        b = b.iloc[0] if isinstance(b, pd.DataFrame) else b
        if not bool(b.flag_table_revised) and not bool(b.flag_impossible) and b.band_cover == b.band_cover:
            r["band_pct"] = float(b.band_silt_pct); r["band_cover"] = float(b.band_cover)
    rows.append(r)
d = pd.DataFrame(rows).drop_duplicates("rid")
d.to_csv(ROOT / "data/benchmark/gap1_fusion_all.csv", index=False)
print(f"dams {len(d)}; with laser {d.laser_loss.notna().sum()} (detected {int(d.get('laser_det', pd.Series()).fillna(False).sum())}); "
      f"with clean band {d.band_pct.notna().sum()}")


def err(pred, truth):
    return np.abs(100 * (pred - truth) / truth)


def feats(df):
    X = pd.DataFrame({"lm": np.log(df.model / df.cap)}, index=df.index)
    det = df.get("laser_det", pd.Series(False, index=df.index)).fillna(False).astype(bool)
    X["has_laser"] = det.astype(float)
    X["ll"] = np.where(det, np.log(np.clip(df.laser_loss, 1e-6, None) / df.cap) - X.lm, 0.0)
    hb = df.band_pct.notna() & (df.get("band_cover", pd.Series(0, index=df.index)).fillna(0) >= 0.5)
    X["has_band"] = hb.astype(float)
    X["lb"] = np.where(hb, np.log(np.clip(df.band_pct.fillna(0) / 100, 0.002, None)) - X.lm, 0.0)
    return X


def loo(df, cols, alpha=1.0):
    X = feats(df); y = np.log(df.truth / df.cap) - X.lm             # learn a correction to the model
    pred = np.zeros(len(df))
    for i, lk in enumerate(df.lake):
        tr = (df.lake != lk).to_numpy()
        m = Ridge(alpha=alpha).fit(X.loc[tr, cols], y[tr]) if cols else None
        corr = m.predict(X.iloc[[i]][cols])[0] if cols else np.median(y[tr])
        pred[i] = np.exp(X.lm.iloc[i] + corr) * df.cap.iloc[i]
    return pred


base = d.model.to_numpy()
variants = {"model only": base, "model + bias": loo(d, []), "model + laser": loo(d, ["has_laser", "ll"]),
            "model + band": loo(d, ["has_band", "lb"]), "model + laser + band": loo(d, ["has_laser", "ll", "has_band", "lb"])}
for name, p in variants.items():
    e = err(p, d.truth.to_numpy())
    sub = {k: np.median(e[m]) for k, m in (("laser dams", d.get("laser_det", pd.Series(False, index=d.index)).fillna(False).to_numpy(bool)),
                                             ("band dams", d.band_pct.notna().to_numpy()))}
    print(f"{name:22s} all n={len(e)} median {np.median(e):5.1f}%  within25 {np.mean(e <= 25):.0%}  within50 {np.mean(e <= 50):.0%}"
          f"  | laser dams {sub['laser dams']:.1f}%  band dams {sub['band dams']:.1f}%")
