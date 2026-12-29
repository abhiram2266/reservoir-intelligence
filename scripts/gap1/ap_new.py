"""Second independent test of the same-slice method: surveyed Andhra dams outside the app (rule in docs/paper/gap1_results.md). usage: ap_new.py check | areas | score"""
import sys, warnings; warnings.filterwarnings("ignore")
import cg_new_areas as C, fresh_areas as F
import numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, str(C.ROOT / "scripts")); from ap_gauges import clean  # noqa: E402
from ris import catalog, satsilt, siltmodel, storage
ROOT = C.ROOT; A = "D:/ris-tools/ap_levels/"; TMC = 28.3168
DAMS = {"RAIWADA RESERVOIR": "andhra pradesh|raiwada", "TANDAVA RESERVOIR": "andhra pradesh|thandava", "YELERU RESERVOIR": "andhra pradesh|yeleswaram"}
T = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake"); cand = pd.read_csv(ROOT / "data/benchmark/fresh_candidates_raw.csv").drop_duplicates("g")
res, tabs = pd.read_csv(A + "reservoirs.csv").set_index("name"), pd.read_csv(A + "tables.csv"); F.D = ROOT / "data/benchmark/ap_new"; F.D.mkdir(exist_ok=True); F.dates = C.dates


def setup():
    lv = pd.read_csv(A + "levels.csv", parse_dates=["date"]); out = {}
    for n, k in DAMS.items():
        r = res.loc[n]; key = [i for i in T.index if i.startswith(k)][0]; c = cand[cand.lake == key]; t = tabs[tabs.uuid == r.uuid].sort_values("level_m")
        t = t[(t.level_m > 1) & (t.mcm.cummax() <= t.mcm + 1e-9)].drop_duplicates("level_m"); q = lv[(lv.uuid == r.uuid) & (lv.level_m > t.level_m.min() - 5) & (lv.level_m < t.level_m.max() + 3)]
        q = clean(q, float(r.frl))
        out[n] = dict(key=key, g=int(c.g.iloc[0]) if len(c) else 21959, tab=t, lev=q, full=float(r.frl), gross=T.loc[key].gross0, live0=T.loc[key].live0)
    return out


S = setup()
if sys.argv[1] == "check":
    for n, d in S.items():
        t, q = d["tab"], d["lev"]; a = catalog.get_reservoir(d["g"]) if d["g"] else None
        print(n, "| gdw", d["g"], a and (a.name, a.attrs.get("dam_name"), a.attrs.get("cap_mcm"), round(a.lat, 3), round(a.lon, 3)), "| site lat/lon", res.loc[n].lat, res.loc[n].lon, "| full", d["full"], "table", len(t), t.level_m.min(), t.level_m.max(), "top", t.mcm.max(), "at full", round(float(np.interp(d["full"], t.level_m, t.mcm)), 1), "gross0", d["gross"], "usable0", d["live0"], "| readings", len(q), q.date.min(), q.level_m.quantile([0, .01, .5, .99, 1]).round(2).tolist())
if sys.argv[1] == "areas":
    for d in S.values(): d["lev"][["date", "level_m"]].sort_values("date").to_csv(F.D / f"levels_{d['g']}.csv", index=False)
    with ThreadPoolExecutor(3) as ex: print(*ex.map(lambda d: F.dam(d["g"], 40), S.values()), sep="\n")
if sys.argv[1] in ("dry", "score"):
    R = []
    for n, d in S.items():
        f = F.D / f"pairs_{d['g']}.csv"; s = T.loc[d["key"]]; a = catalog.get_reservoir(d["g"]).attrs; c, live0, b, catch, full, t = d["gross"], d["live0"], s.year_built, a.get("catch_skm") or s.catchment_km2, d["full"], d["tab"]
        e = siltmodel.estimate(b, c, catch, s.year_survey, live0, d["key"]); top_cap = float(np.interp(full, t.level_m, t.mcm)); row = dict(dam=n, g=d["g"], cap=c, table=top_cap, model=e["loss_mcm"], new=e["loss_mcm"], used=False, why="no areas")
        if f.exists():
            p = pd.read_csv(f, parse_dates=["date"]); p = p[(p.seen >= .9) & (p.level_m <= full + .5)]; row["n"] = len(p)
            if len(p) >= 10:
                h1 = max(p.level_m.quantile(.01), t.level_m.min()); orig = top_cap - float(np.interp(h1, t.level_m, t.mcm)); cv = storage.live_capacity(p, h1, full, n_boot=20); cover = orig / live0; top = (p.level_m >= full - .1 * (full - h1)).sum()
                ok = bool(cv) and cover >= .8 and top >= 3 and abs(top_cap / c - 1) < .05; row |= dict(cover=cover, top=top, rho=p.level_m.corr(p.area_km2, method="spearman"), lost=(orig - cv["live_mcm"]) / orig * 100 if cv else np.nan, why="" if ok else "check")
                if ok:
                    yr = sum(cv["years"]) / 2; sc = e["loss_mcm"] / siltmodel.estimate(b, c, catch, yr, live0, d["key"])["loss_mcm"]; meas = (orig - cv["live_mcm"]) / orig * live0 * sc + (e.get("dead_loss_mcm") or 0); row |= dict(used=True, meas=meas, new=satsilt.fuse(e["loss_mcm"], meas, c)[0])
        R.append(row)
    d = pd.DataFrame(R); print(d.round(2).to_string())
    if sys.argv[1] == "score":
        d["truth"] = [T.loc[x["key"]].gross_loss for x in S.values()]; d.to_csv(ROOT / "data/benchmark/ap_new_result.csv", index=False)
        cg = pd.read_csv(ROOT / "data/benchmark/cg_new_result.csv"); v = pd.concat([cg[cg.used], d[d.used]]); L = lambda k: np.abs(np.log(v[k].astype(float) / v.truth))  # noqa: E731
        for k in ("model", "new"): v["e_" + k] = ((v[k] / v.truth - 1) * 100).round(0); d["e_" + k] = ((d[k] / d.truth - 1) * 100).round(0)
        print(d[["dam", "truth", "used", "e_model", "e_new"]].to_string()); from scipy.stats import wilcoxon
        print(f"POOLED n={len(v)} model median {v.e_model.abs().median():.0f}% mean log {L('model').mean():.3f} -> new {v.e_new.abs().median():.0f}% mean log {L('new').mean():.3f} better {(L('new') < L('model')).sum()} worse {(L('new') > L('model')).sum()} p {wilcoxon(L('new'), L('model')).pvalue:.3f}")
