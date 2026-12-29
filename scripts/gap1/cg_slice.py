"""Same-slice method (rule in docs/paper/gap1_results.md, written before scoring)."""
import warnings; warnings.filterwarnings("ignore")
from cg_score import *
from cg_low_check import clean
from sklearn.isotonic import IsotonicRegression
from ris import siltmodel, storage
KEYS = {"Murumsilli": "chhattisgarh|moorumsilli siliyari", "Gondli": "chhattisgarh|gondali juar", "Ravishankar": "chhattisgarh|ravi shankar sagar dam mahanadi", "Sikasar": "chhattisgarh|sikaser pairy", "Minimata": "chhattisgarh|minimata bango hasdeo", "Kharkhara": "chhattisgarh|kharkhara kharkhara", "Sondur": "chhattisgarh|sondur sondur"}
T = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").set_index("lake"); t = table(); R = []
for dam, g in DAMS.items():
    rid = f"gdw-{g}"; res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; q, full, cap = clean(t, dam); x = q[["date", "level"]].rename(columns={"level": "level_m"}).assign(level_unc_m=.01, source="State gauge (CG WRD)")
    tab = IsotonicRegression(out_of_bounds="clip").fit(q.level, q.live); s = scene.survey_record(res).get("gross") or {}; key = KEYS.get(dam) or scene.lake_key(res); truth = s.get("loss_mcm") or T.gross_loss.get(key)
    cur = store.read_df(rid, "levels", ["date"]); parts = [x] + [z.drop(columns="offset_m", errors="ignore") for _, z in cur.groupby("source") if not str(z.source.iloc[0]).startswith(("Terrain", "ICESat"))]
    m = levels.align_sources(parts)[0]; p = levels.pair_with_areas(store.read_df(rid, "water", ["date"]), m); p = p[(p.date.dt.year >= p.date.dt.year.max() - 9) & (p.level_m <= full + .5)]; h1 = max(p.level_m.quantile(.01), q.level.min())
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); b, c = a["year_dam"], a["cap_mcm"]; live0 = scene._design_live(res) or T.live0.get(key); e0 = scene._estimate(res, b, c, catch, 2021, key)
    v1 = float(tab.predict([h1])[0]); orig = cap - v1; cv = storage.live_capacity(p, h1, full, n_boot=20); cover = orig / cap; top = (p.level_m >= full - .1 * (full - h1)).sum()
    why = "" if cv and cover >= .8 and top >= 3 and (live0 != live0 or live0 is None or abs(cap / live0 - 1) < .05) else f"check: cover {cover:.2f} top {top} table/start {cap / live0 if live0 else np.nan:.2f}"
    now = cv["live_mcm"] if cv else np.nan; frac = (orig - now) / orig; new, meas = e0["loss_mcm"], np.nan
    if not why and e0.get("dead_loss_mcm") is not None:
        mod = e0.get("model_only_mcm", e0["loss_mcm"]); yr = (cv["years"][0] + cv["years"][1]) / 2; scale = siltmodel.estimate(b, c, catch, 2021, live0, key)["loss_mcm"] / siltmodel.estimate(b, c, catch, yr, live0, key)["loss_mcm"]
        meas = frac * cap * scale + e0["dead_loss_mcm"]; new = satsilt.fuse(mod, meas, c)[0]
    R.append(dict(dam=dam, n=len(p), h1=round(h1, 1), full=full, orig=orig, now=now, lost=round(frac * 100, 1), cover=round(cover, 2), why=why, truth=truth, model=e0.get("model_only_mcm", e0["loss_mcm"]), app=e0["loss_mcm"], meas=meas, new=new, used=not why and meas == meas))
d = pd.DataFrame(R)
for k in ("model", "app", "new"): d["e_" + k] = ((d[k] / d.truth - 1) * 100).round(0)
print(d.round(1).to_string()); L = lambda v, k: np.abs(np.log(v[k].astype(float) / v.truth))
for lab, v in (("corrected", d[d.used]), ("all 11", d)): print(f"{lab} n={len(v)}: " + "   ".join(f"{k}: median {v['e_' + k].abs().median():.0f}% mean log {L(v, k).mean():.3f}" for k in ("model", "app", "new")), "| new better than model", (L(v, "new") < L(v, "model") - 1e-9).sum(), "worse", (L(v, "new") > L(v, "model") + 1e-9).sum())
d.to_csv(ROOT / "data/benchmark/cg_slice.csv", index=False)
