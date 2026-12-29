"""Score official lowest levels (dsl_check.py) through the app's own code. All surveyed app dams; what changes, and is it better?"""
import warnings; warnings.filterwarnings("ignore")
from dsl_check import *
from ris import catalog, scene
from scipy.stats import wilcoxon
M = d.set_index("rid"); old = satsilt.levels
def new(rid):
    fr, lo = old(rid); r = M.loc[rid] if rid in M.index else None
    if r is None: return fr, lo
    cea = r.cea if r.cea == r.cea and fr and fr - 150 < r.cea < fr else None; fr = fr or r.rfrl
    if cea is None and r.dsl == r.dsl and 0 < fr - r.dsl < 150: lo = r.dsl
    return fr, lo
S = []; n0 = n1 = 0
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; g = scene.survey_record(res).get("gross") or {}; catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); b, cap = a.get("year_dam"), a.get("cap_mcm")
    if not (b and cap and catch): continue
    sv = (g.get("loss_mcm") or 0) > 0 and g["year_survey"] > b; y = g["year_survey"] if sv else 2026.5; key = scene.lake_key(res) if sv else None
    satsilt.levels = old; e0 = scene._estimate(res, b, cap, catch, y, key); satsilt.levels = new; e1 = scene._estimate(res, b, cap, catch, y, key); c0, c1 = bool((e0 or {}).get("corrected")), bool((e1 or {}).get("corrected")); n0 += c0; n1 += c1
    if sv and e0: S.append(dict(rid=rid, name=res.name[:22], c0=c0, c1=c1, truth=g["loss_mcm"], start=g["initial_mcm"], cap=cap, model=e0.get("model_only_mcm", e0["loss_mcm"]), old=e0["loss_mcm"], new=e1["loss_mcm"]))
s = pd.DataFrame(S); print("app dams corrected: old levels", n0, "-> official levels", n1)
def show(lab, x):
    e = lambda v: abs(v / x.truth - 1) * 100; l = lambda v: abs(np.log(v / x.truth)); c = lambda v: abs((x.cap - v) / (x.start - x.truth) - 1) * 100
    for t, v in (("model alone", x.model), ("app now", x.old), ("official levels", x.new)): print(f"{lab:26s} {t:16s} n={len(x):2d} silt median {e(v).median():5.1f}% mean {e(v).mean():6.1f}%  mean log {l(v).mean():.3f}  within25 {(e(v) < 25).mean():.0%} | capacity median {c(v).median():.1f}% mean {c(v).mean():.1f}%")
    for t, v in (("model", x.model), ("app now", x.old)): p, q = l(v), l(x.new); print(f"      new vs {t}: better {(q < p - 1e-9).sum()} worse {(q > p + 1e-9).sum()} p={wilcoxon(p, q).pvalue if (abs(p - q) > 1e-9).any() else 1:.3f}")
show("corrected by either", s[s.c0 | s.c1]); show("corrected with new levels", s[s.c1]); show("all surveyed dams", s)
x = s[abs(s.new / s.old - 1) > .02]; print(x.assign(e_model=(x.model / x.truth - 1) * 100, e_old=(x.old / x.truth - 1) * 100, e_new=(x.new / x.truth - 1) * 100)[["rid", "name", "c0", "c1", "e_model", "e_old", "e_new"]].round(0).to_string())
