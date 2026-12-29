"""Rule 'filling missing full / lowest levels' (docs/paper/gap1_results.md): RSMS levels only where the app has none. Runs the app's own code."""
import warnings; warnings.filterwarnings("ignore")
from dsl_check import *
from ris import catalog, scene
M = d.set_index("rid"); old = satsilt.levels
def new(rid):
    fr, lo = old(rid)
    if rid not in M.index or (fr and lo is not None): return fr, lo
    r = M.loc[rid]; fr = fr or (r.rfrl if r.rfrl == r.rfrl else None)
    if lo is None and fr and r.dsl == r.dsl and 0 < fr - r.dsl < 150: lo = float(r.dsl)
    return fr, lo
S = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-") or new(rid) == old(rid): continue
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; g = scene.survey_record(res).get("gross") or {}
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); b, cap = a.get("year_dam"), a.get("cap_mcm"); p = store.read_df(rid, "pairs", ["date"])
    row = dict(rid=rid, name=res.name[:24], levels=new(rid), pairs=0 if p is None else len(p), src="" if p is None or not len(p) else p.level_source.mode()[0], surveyed=bool((g.get("loss_mcm") or 0) > 0))
    if p is not None and len(p): row |= dict(seen=f"{p.level_m.min():.0f}-{p.level_m.max():.0f}")
    if b and cap and catch:
        sv = row["surveyed"] and g["year_survey"] > b; y = g["year_survey"] if sv else 2026.5; key = scene.lake_key(res) if sv else None
        satsilt.levels = old; e0 = scene._estimate(res, b, cap, catch, y, key); satsilt.levels = new; e1 = scene._estimate(res, b, cap, catch, y, key); satsilt.levels = old
        row |= dict(cap=cap, model=round(e0["loss_mcm"], 1) if e0 else None, new=round(e1["loss_mcm"], 1) if e1 else None, fixed=bool((e1 or {}).get("corrected")), truth=g["loss_mcm"] if sv else None, ys=y)
    S.append(row)
s = pd.DataFrame(S); print(s.to_string())
x = s[s.surveyed & (s.fixed == True)]
if len(x): l = lambda v: abs(np.log(v.astype(float) / x.truth)); print("surveyed and newly corrected:", len(x), "mean log error, model", round(l(x.model).mean(), 3), "-> new", round(l(x.new).mean(), 3))
