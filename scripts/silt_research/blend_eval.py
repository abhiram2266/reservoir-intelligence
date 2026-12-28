"""Survey-free silt rate per lake: combine the laser estimate with the national-yield estimate, each weighted by
its own uncertainty (in log space). Scored against each lake's CWC survey, which is NEVER used for that lake:
the national yield is recomputed leaving that lake's own survey out.

usage: python blend_eval.py <laser_results.jsonl> [more.jsonl ...]
"""
import sys
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence")
sys.path.insert(0, str(ROOT))
from ris import surveys, store, catalog  # noqa: E402


def national_table():
    d = surveys.load()
    g = d[(d.kind == "gross") & (d.year_survey > d.year_built) & (d.loss_mcm > 0) & (d.catchment_km2 > 0)].copy()
    g["y"] = g.loss_mcm / (g.year_survey - g.year_built) / g.catchment_km2
    return g


def catchment(rid):
    c = (store.read_json(rid, "catchment") or {}).get("area_km2")
    if not c:
        r = catalog.get_reservoir(int(rid.split("-")[1])); a = r.attrs if hasattr(r, "attrs") else r
        c = a.get("catch_skm")
    return float(c) if c else None


def own_rows(g, rid):
    """Rows of the national table that are this lake's own survey: same survey year and same loss (+-1 MCM)."""
    vs = (store.read_json(rid, "validation_survey") or {}).get("survey") or {}
    idx = g.index[:0]
    for kind in ("gross", "live"):
        s = vs.get(kind) or {}
        if s.get("loss_mcm") and s.get("year_survey"):
            m = (g.year_survey == float(s["year_survey"])) & ((g.loss_mcm - float(s["loss_mcm"])).abs() <= 1)
            idx = idx.union(g.index[m])
    return idx


def run(paths):
    g = national_table()
    rows = []
    for p in paths:
        for l in open(p):
            rows.append(json.loads(l))
    t = pd.DataFrame(rows).drop_duplicates("rid", keep="last")
    t = t[t.survey_rate.notna() & (t.survey_rate > 0)]
    # score only lakes with a REAL survey (the national-yield model's records also mention "CWC surveys")
    real = t.rid.apply(lambda r: (store.read_json(r, "sediment") or {}).get("kind") == "observed")
    t = t[real]
    out, n_own = [], []
    for _, r in t.iterrows():
        c = catchment(r.rid)
        if not c:
            continue
        own = own_rows(g, r.rid)
        n_own.append(len(own))
        gg = g.drop(own, errors="ignore")
        y = np.log(gg.y)
        base = float(np.exp(y.median()) * c)
        sd_b = float((y.quantile(0.75) - y.quantile(0.25)) / 1.349)
        est, sd_l = np.nan, np.nan
        w = r.get("whole_rate"); ci = r.get("whole_ci90")
        if isinstance(ci, list) and w and w > 0 and ci[0] and ci[0] > 0 and bool(r.get("detected")):
            est, sd_l = float(w), float((np.log(ci[1]) - np.log(ci[0])) / (2 * 1.645))
        if np.isfinite(est) and sd_l > 0:
            wb, wl = 1 / sd_b ** 2, 1 / sd_l ** 2
            blend = float(np.exp((wb * np.log(base) + wl * np.log(est)) / (wb + wl)))
        else:
            blend = base
        out.append({"rid": r.rid, "survey": r.survey_rate, "base": base, "laser": est, "blend": blend,
                    "laser_used": bool(np.isfinite(est))})
    o = pd.DataFrame(out)
    def score(col, d):
        x = d[d[col].notna() & (d[col] > 0)]
        ratio = x[col] / x.survey
        return len(x), round(float(((ratio > 0.5) & (ratio < 2)).mean() * 100), 1), round(float(np.exp(np.abs(np.log(ratio)).median())), 2)
    print(f"lakes scored: {len(o)}  (laser informative on {int(o.laser_used.sum())}); own survey left out for "
          f"{sum(1 for k in n_own if k > 0)} of {len(n_own)} lakes")
    for name, d in (("all lakes", o), ("lakes where laser is informative", o[o.laser_used])):
        print(f"  {name}:")
        for col in ("base", "laser", "blend"):
            n, w2, fac = score(col, d)
            print(f"    {col:6s} n={n:3d}  within 2x: {w2:5.1f}%   typical factor off: {fac}")
    return o


if __name__ == "__main__":
    o = run(sys.argv[1:])
    o.to_csv(Path(__file__).parent / "blend_eval.csv", index=False)
