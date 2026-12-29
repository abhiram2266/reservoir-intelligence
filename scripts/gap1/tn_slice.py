"""Same-slice method on Tamil Nadu's daily reports (rule in docs/paper/gap1_results.md, written before scoring). usage: tn_slice.py [score]"""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from sklearn.isotonic import IsotonicRegression  # noqa: E402
from ris import catalog, satsilt, scene, store  # noqa: E402
M = .0283168
DAMS = {"krishna raja": "gdw-1946", "kabini": "gdw-1950", "hemavathy": "gdw-1940", "sathanur": "gdw-7669", "mettur": "gdw-367", "parambikulam": "gdw-1956"}
q = pd.read_csv("D:/ris-tools/tn_levels/levels.csv", parse_dates=["date"]).dropna(subset=["level_ft", "storage_mcft", "full_ft", "cap_mcft"]); T, R = [], []
for k, rid in DAMS.items():
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); gross, live = res.attrs["cap_mcm"], scene._design_live(res); frl = satsilt.levels(rid)[0]
    g = q[q.dam.str.startswith(k)].copy(); g["cap"] = g.cap_mcft * M
    kind = "gross" if not live or abs(g.cap.median() / gross - 1) < abs(g.cap.median() / live - 1) else "usable"; ref = gross if kind == "gross" else live
    row = dict(dam=k, rid=rid, n=len(g), kind=kind, listed=g.cap.median(), ref=ref, live=live, frl=frl)
    if not (ref and live and frl): R.append({**row, "why": "no full level or usable start"}); continue
    g = g[((g.cap / ref - 1).abs() < .05) & (g.level_ft <= g.full_ft + .5)]
    g["m"] = frl - (g.full_ft - g.level_ft) * .3048; g["v"] = g.storage_mcft * M - (gross - live if kind == "gross" else 0)
    for _ in range(3):
        iso = IsotonicRegression(out_of_bounds="clip").fit(g.m, g.v); g = g[(iso.predict(g.m) - g.v).abs() < .03 * ref]
    lv = store.read_df(rid, "levels", ["date"]); j = g.merge(lv.groupby("date", as_index=False).level_m.median(), on="date"); gap = (j.m - j.level_m).abs().median()
    tab = pd.DataFrame({"level_m": np.round(np.linspace(g.m.min(), frl, 120), 3)}); tab["live_mcm"] = np.clip(iso.predict(tab.level_m), 0, None).round(3); tab["rid"], tab["full_m"] = rid, frl
    tab.loc[tab.index[-1], "live_mcm"] = g.cap.median() - (gross - live if kind == "gross" else 0)
    R.append({**row, "used_n": len(g), "same_days": len(j), "gap_m": gap, "low_m": g.m.min(), "high_m": g.m.max(), "why": "" if gap <= .5 else "levels disagree"})
    if gap <= .5: T.append(tab)
print(pd.DataFrame(R).round(2).to_string()); T = {t.rid.iloc[0]: t for t in T}
if "score" in sys.argv:
    old = satsilt._tables(); O = []
    for rid in DAMS.values():
        res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; s = scene.survey_record(res)["gross"]; key = scene.lake_key(res)
        catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); f = lambda: scene._estimate(res, a["year_dam"], a["cap_mcm"], catch, s["year_survey"], key)  # noqa: E731
        satsilt._tables = lambda: old; e0 = f(); satsilt._tables = lambda: {**old, **T}; e1 = f(); sl = satsilt.sliced(rid, scene._design_live(res))
        O.append(dict(rid=rid, dam=a.get("dam_name") or res.name, truth=s["loss_mcm"], model=e0.get("model_only_mcm", e0["loss_mcm"]), app=e0["loss_mcm"], new=e1["loss_mcm"], used=bool(sl), cover=sl and sl["seen_share"]))
    d = pd.DataFrame(O)
    for k in ("model", "app", "new"): d["e_" + k] = ((d[k] / d.truth - 1) * 100).round(0); d["l_" + k] = np.log(d[k] / d.truth).abs()
    print(d.round(2).to_string()); u = d[d.used]
    print("passed checks", len(u), "| mean log app", round(u.l_app.mean(), 3), "new", round(u.l_new.mean(), 3), "| better", int((u.l_new < u.l_app - 1e-9).sum()), "worse", int((u.l_new > u.l_app + 1e-9).sum()))
    d.to_csv(ROOT / "data/benchmark/tn_slice.csv", index=False); pd.concat(T.values()).to_csv(ROOT / "data/benchmark/tn_tables.csv", index=False)
