"""Silt with full and lowest levels taken from space. Rule: docs/paper/gap1_results.md. Survey = check only."""
import sys, warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from space_levels import load, volume  # noqa: F401
from space_levels_locked import answer, cols
from ris import catalog, levels, satsilt, scene, store
D = load(0); f, l, hi, lo, H, _, _ = cols(D); kh = float(np.nanmedian((f - l) / H)); ks = float(np.median((f - l) / np.maximum(hi - lo, .5)))
GAP = satsilt.SWOT_GAP_M; rd, lv0 = store.read_df, satsilt.levels; satsilt._tables = lambda: {}; R = []; why = {}
def no(g, w): why[(g, w)] = why.get((g, w), 0) + 1
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); s = scene.survey_record(res).get("gross") or {}; b, cap = res.attrs.get("year_dam"), res.attrs.get("cap_mcm")
    if not (s.get("loss_mcm") or 0) > 0 or not b or s["year_survey"] <= b: continue
    full, low = lv0(rid); p = rd(rid, "pairs", ["date"]); sw = rd(rid, "swot_levels", ["date"]); w = rd(rid, "water", ["date"])
    if sw is None or not len(sw) or w is None or p is None or not len(p): continue
    g = "A" if full and low is not None else "B"
    if g == "B" and set(p.level_source) != {"SWOT"}: no(g, "has other heights"); continue
    sw = sw[["date", "level_m"]].dropna().sort_values("date").assign(source="SWOT"); sw["level_m"] -= GAP; q = levels.pair_with_areas(w, sw)
    if len(q) < 12 or not res.attrs.get("dam_hgt_m"): no(g, "few heights or no dam height"); continue
    w10 = w[w.date.dt.year >= w.date.dt.year.max() - 9]; d = dict(q=q, hi=q.level_m.quantile(.99), lo=q.level_m.quantile(.01), dam_h=float(res.attrs["dam_hgt_m"]), a_hi=w10.area_km2.quantile(.98))
    V, ok = answer(d, kh, ks)
    if not ok: no(g, "not trusted"); continue
    dep = np.sqrt(kh * d["dam_h"] * ks * max(d["hi"] - d["lo"], .5)); L = (float(d["hi"]), float(min(d["hi"] - dep, d["lo"])))
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or res.attrs.get("catch_skm"); key = scene.lake_key(res)
    satsilt.levels = lambda r, L=L: L; satsilt.pairs = lambda r, q=q: q; e = scene._estimate(res, b, cap, catch, s["year_survey"], key)
    if not e.get("corrected"): no(g, "app's checks"); continue
    R.append(dict(group=g, rid=rid, name=res.name[:20], truth=s["loss_mcm"], cap=cap, model=e["model_only_mcm"], space=e["loss_mcm"]))
r = pd.DataFrame(R); print("left out:", why); r["model%"] = (r.model / r.truth - 1) * 100; r["space%"] = (r.space / r.truth - 1) * 100; r.to_csv("D:/ris-tools/space_levels_silt.csv", index=False)
for t, x in (("A", r[r.group == "A"]), ("B", r[r.group == "B"]), ("A+B", r)):
    if len(x): L = lambda k: np.log(x[k] / x.truth).abs(); print(f"{t:4s} n {len(x)} | median model {x['model%'].abs().median():.1f} space {x['space%'].abs().median():.1f} | log model {L('model').mean():.3f} space {L('space').mean():.3f} | better {(L('space') < L('model')).sum()}")  # noqa: E731
print(r.round(1).to_string(index=False))
