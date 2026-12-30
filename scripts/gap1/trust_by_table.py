"""Test of the rule "Trust each satellite reading by how well it meets the official table" (docs/paper/gap1_results.md). Surveys only score it."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.isotonic import IsotonicRegression
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, satsilt as s, scene, storage, store
plain, K = s.measured, {}


def factor(rid, live0):
    full, lo = s.levels(rid); w = store.read_df(rid, "cwc_weekly", ["date"]); p = store.read_df(rid, "pairs", ["date"])
    if w is None or not len(w): return None
    w = w.dropna(subset=["level_m", "live_bcm"]); cap = w.live_cap_bcm.median() * 1000
    if abs(cap / live0 - 1) >= .05: return None
    h = full - .25 * (full - lo); t = w[w.level_m <= full + .05].groupby(w.level_m.round(1)).live_bcm.median() * 1000; top = t[(t.index >= h) & (t.index <= full + .05)]
    p = p[p.date.dt.year >= p.date.dt.year.max() - 9]
    if len(top) < 8 or p.level_m.between(h, full + .5).sum() < 4: return None
    f = IsotonicRegression().fit(np.r_[t.index.values, full], np.r_[t.values, cap]); part = cap - float(f.predict([max(h, t.index.min())])[0]); c = storage.live_capacity(p, h, full, n_boot=2)
    if not c or not c["live_mcm"]: return None
    return part / c["live_mcm"]


plain_fuse, NOW = s.fuse, {}


def noted(rid, live0):
    """same reading as the app; remembers this dam's own error for the fusion"""
    m = plain(rid, live0); k = factor(rid, live0) if m else None; NOW["sigma"] = .07
    if k: K[rid] = k; NOW["sigma"] = float(np.hypot(.07, (k - 1) * live0 / NOW["cap"]))
    return m


def fuse(model, meas, cap):
    s.SIGMA = NOW.get("sigma", .07)
    try: return plain_fuse(model, meas, cap)
    finally: s.SIGMA = .07


R = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; g = scene.survey_record(res).get("gross") or {}; catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); b, cap = a.get("year_dam"), a.get("cap_mcm")
    if not (b and cap and catch and (g.get("loss_mcm") or 0) > 0 and g["year_survey"] > b): continue
    e = []
    for f in (plain, noted):
        s.measured, s.fuse = f, (fuse if f is noted else plain_fuse); NOW.clear(); NOW["cap"] = cap; x = scene._estimate(res, b, cap, catch, g["year_survey"], scene.lake_key(res)); e.append(x and x["loss_mcm"])
    if e[0]: R.append(dict(rid=rid, name=res.name[:22], truth=g["loss_mcm"], old=e[0], new=e[1], k=K.get(rid)))
d = pd.DataFrame(R)
for c in ("old", "new"): d["err_" + c] = (d[c] / d.truth - 1) * 100; d["log_" + c] = np.log(d[c] / d.truth).abs()
q = d[(d.old - d.new).abs() > 1e-6]; print(q[["rid", "name", "truth", "k", "err_old", "err_new"]].round(2).to_string(index=False))
print(len(q), "changed: mean log %.3f -> %.3f, median %.1f -> %.1f %%, better %d worse %d" % (q.log_old.mean(), q.log_new.mean(), q.err_old.abs().median(), q.err_new.abs().median(), (q.log_new < q.log_old).sum(), (q.log_new > q.log_old).sum()))
print("all", len(d), "median %.1f -> %.1f %%, mean log %.3f -> %.3f" % (d.err_old.abs().median(), d.err_new.abs().median(), d.log_old.mean(), d.log_new.mean()))
from scipy.stats import wilcoxon
if len(q) > 5: print("Wilcoxon p = %.3f" % wilcoxon(q.log_old, q.log_new).pvalue)
