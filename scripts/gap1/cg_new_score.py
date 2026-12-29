"""Independent test of the same-slice method on surveyed Chhattisgarh dams outside the app. Frozen before any area was seen. Run once: `score` opens the surveys."""
import sys, warnings; warnings.filterwarnings("ignore")
from cg_new_areas import *
from cg_low_check import clean
from sklearn.isotonic import IsotonicRegression
from ris import satsilt, siltmodel, storage
T = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake"); t = table(); R = []
for dam, r in matched().items():
    f = ROOT / f"data/benchmark/cg_new/pairs_{int(r.g)}.csv"; s = T.loc[r.lake]; a = catalog.get_reservoir(int(r.g)).attrs; q, full, cap = clean(t, dam); c, live0, b, catch = s.gross0, s.live0, s.year_built, a.get("catch_skm") or s.catchment_km2; row = dict(dam=dam, g=int(r.g), cap=c, table=cap)
    e = siltmodel.estimate(b, c, catch, s.year_survey, live0, r.lake); row |= dict(model=e["loss_mcm"] if e else np.nan, new=e["loss_mcm"] if e else np.nan, used=False, why="no areas")
    if f.exists() and e:
        p = pd.read_csv(f, parse_dates=["date"]); p = p[(p.seen >= .9) & (p.level_m <= full + .5)]
        if len(p) >= 10:
            h1 = max(p.level_m.quantile(.01), q.level.min()); tab = IsotonicRegression(out_of_bounds="clip").fit(q.level, q.live); orig = cap - float(tab.predict([h1])[0]); cv = storage.live_capacity(p, h1, full, n_boot=20); cover = orig / cap; top = (p.level_m >= full - .1 * (full - h1)).sum()
            rho = p.level_m.corr(p.area_km2, method="spearman"); ok = bool(cv) and cover >= .8 and top >= 3 and abs(cap / live0 - 1) < .05; row |= dict(n=len(p), cover=cover, top=top, rho=rho, lost=(orig - cv["live_mcm"]) / orig * 100 if cv else np.nan, why="" if ok else "check")
            if ok:
                yr = sum(cv["years"]) / 2; sc = e["loss_mcm"] / siltmodel.estimate(b, c, catch, yr, live0, r.lake)["loss_mcm"]; meas = (orig - cv["live_mcm"]) / orig * cap * sc + (e.get("dead_loss_mcm") or 0); row |= dict(used=True, meas=meas, new=satsilt.fuse(e["loss_mcm"], meas, c)[0])
    R.append(row)
d = pd.DataFrame(R); print(d.round(2).to_string())
if "score" in sys.argv:
    from scipy.stats import wilcoxon
    d["truth"] = [T.loc[r.lake].gross_loss for r in matched().values()]
    for k in ("model", "new", "meas"): d["e_" + k] = ((d[k] / d.truth - 1) * 100).round(0)
    print(d[["dam", "truth", "used", "e_model", "e_new", "e_meas"]].to_string()); L = lambda v, k: np.abs(np.log(v[k].astype(float) / v.truth)); v = d[d.used]
    print(f"n={len(v)} model median {v.e_model.abs().median():.0f}% mean log {L(v, 'model').mean():.3f} -> new {v.e_new.abs().median():.0f}% mean log {L(v, 'new').mean():.3f} better {(L(v, 'new') < L(v, 'model')).sum()} worse {(L(v, 'new') > L(v, 'model')).sum()} p {wilcoxon(L(v, 'new'), L(v, 'model')).pvalue:.3f}"); d.to_csv(ROOT / "data/benchmark/cg_new_result.csv", index=False)
