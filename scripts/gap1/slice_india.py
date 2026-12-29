"""Same-slice method on every surveyed app dam with CWC bulletin tables (rule in docs/paper/gap1_results.md, written before scoring)."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
from sklearn.isotonic import IsotonicRegression
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, satsilt, scene, siltmodel, storage, store


def tab(rid):
    w = store.read_df(rid, "cwc_weekly", ["date"])
    if w is None or not len(w): return None
    sc = next((c for c in ("live_mcm", "storage_mcm", "live_storage_mcm", "storage_bcm", "live_bcm") if c in w), None)
    if sc is None: return None
    q = w[["date", "level_m", sc, "frl_m"]].dropna(); full = q.frl_m.median(); v = q[sc] * (1000 if sc.endswith("bcm") else 1); q = pd.DataFrame(dict(date=q.date, level=q.level_m, live=v)); q = q[q.level.between(full - 150, full + 3) & (q.live >= 0)]
    if len(q) < 40: return None
    cap0 = q.live.quantile(.995); keep = np.ones(len(q), bool)
    for _ in range(3): keep = (np.abs(IsotonicRegression(out_of_bounds="clip").fit(q.level[keep], q.live[keep]).predict(q.level) - q.live) / cap0 < .03).values
    q = q[keep]; return IsotonicRegression(out_of_bounds="clip").fit(q.level, q.live), float(full), q


R = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; s = scene.survey_record(res).get("gross") or {}; b, c = a.get("year_dam"), a.get("cap_mcm"); catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm")
    if not (b and c and catch) or not (s.get("loss_mcm") or 0) > 0 or s["year_survey"] <= b: continue
    tb = tab(rid); p = store.read_df(rid, "pairs", ["date"])
    if tb is None or p is None or not len(p): continue
    iso, full, q = tb; key = scene.lake_key(res); y = s["year_survey"]; live0 = scene._design_live(res); e0 = scene._estimate(res, b, c, catch, y, key); r = dict(rid=rid, name=res.name[:20], ys=y, truth=s["loss_mcm"], start=s["initial_mcm"], cap=c, model=e0.get("model_only_mcm", e0["loss_mcm"]), app=e0["loss_mcm"], appfix=bool(e0.get("corrected")), new=e0.get("model_only_mcm", e0["loss_mcm"]), used=False)
    p = p[(p.date.dt.year >= p.date.dt.year.max() - 9) & (p.level_m <= full + .5)]
    if len(p) < 10: R.append({**r, "why": "few pairs"}); continue
    h1 = max(p.level_m.quantile(.01), q.level.min()); lc = q.live[q.level >= full - .3]; cap = float(lc.median()) if len(lc) >= 3 else np.nan; orig = cap - float(iso.predict([h1])[0]); cv = storage.live_capacity(p, h1, full, n_boot=20); cover = orig / cap; top = (p.level_m >= full - .1 * (full - h1)).sum(); rat = cap / live0 if live0 else np.nan
    if cv and cover >= .8 and top >= 3 and abs(rat - 1) < .05 and e0.get("dead_loss_mcm") is not None:
        frac = (orig - cv["live_mcm"]) / orig; yr = sum(cv["years"]) / 2; sc = siltmodel.estimate(b, c, catch, y, live0, key)["loss_mcm"] / siltmodel.estimate(b, c, catch, yr, live0, key)["loss_mcm"] if yr > b else 1; meas = frac * cap * sc + e0["dead_loss_mcm"]
        r |= dict(new=satsilt.fuse(r["model"], meas, c)[0], used=True, meas=meas)
    R.append({**r, "cover": cover, "rat": rat, "top": top, "why": "" if r["used"] else f"cover {cover:.2f} top {top} ratio {rat:.2f}"})
d = pd.DataFrame(R); L = lambda v, k: np.abs(np.log(v[k].astype(float) / v.truth)); E = lambda v, k: (np.abs(v[k] / v.truth - 1) * 100).median()
for k in ("model", "app", "new", "meas"): d["e_" + k] = ((d[k] / d.truth - 1) * 100).round(0)
print(d[["rid", "name", "ys", "truth", "appfix", "used", "e_model", "e_app", "e_new", "e_meas", "why"]].round(2).to_string())
for lab, v in (("same-slice used", d[d.used]), ("used, survey 2015+", d[d.used & (d.ys >= 2015)]), ("used, app does not correct", d[d.used & ~d.appfix])):
    if len(v): print(f"{lab} n={len(v)}: " + "  ".join(f"{k}: median {E(v, k):.0f}% mean log {L(v, k).mean():.3f}" for k in ("model", "app", "new")), "| vs app better", (L(v, "new") < L(v, "app") - 1e-9).sum(), "worse", (L(v, "new") > L(v, "app") + 1e-9).sum(), "p", round(wilcoxon(L(v, "new"), L(v, "app")).pvalue, 3))
d.to_csv(ROOT / "data/benchmark/slice_india.csv", index=False)
