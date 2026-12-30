"""Silt at the four Damodar dams with their original design storage. Rule: docs/paper/gap1_results.md. Survey = check only."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, satsilt, scene, siltmodel, store  # noqa: E402
AF = 1233.48184e-6
D = {1788: (60680, 114800, 363.32), 1794: (49530, 178770, 410.57), 1798: (168090, 495540, 132.59), 1801: (148060, 184930, 119.48)}
lev = satsilt.levels; R = []
for g, (dead, cons, low) in D.items():
    rid = f"gdw-{g}"; res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); s = scene.survey_record(res)["gross"]; y = s["year_survey"]; key = scene.lake_key(res)
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or res.attrs.get("catch_skm"); b, c0 = res.attrs["year_dam"], res.attrs["cap_mcm"]
    now = scene._estimate(res, b, c0, catch, y, key); cap, live = (dead + cons) * AF, cons * AF
    m = siltmodel.estimate(float(b), cap, float(catch), y, live, key); satsilt.levels = lambda r, L=low: (lev(r)[0], L)
    sat = satsilt.measured(rid, live); e = satsilt.correct(rid, dict(m), float(b), cap, float(catch), y, live, key, None); satsilt.levels = lev; t = s["loss_mcm"]
    R.append(dict(rid=rid, name=res.name[:12], survey=y, full=lev(rid)[0], low=low, old_cap=c0, cap=cap, book_start=s["initial_mcm"], live0=live, sat_live=sat and sat["live_mcm"], truth=t, now=now["loss_mcm"], model=m["loss_mcm"], new=e["loss_mcm"], corrected=bool(e.get("corrected")), now_pct=(now["loss_mcm"] / t - 1) * 100, new_pct=(e["loss_mcm"] / t - 1) * 100))
d = pd.DataFrame(R); print(d.round(1).to_string(index=False)); f = lambda k: np.log(d[k] / d.truth).abs().mean()
print("mean log error now", round(f("now"), 3), "new", round(f("new"), 3), "| new model only", round(f("model"), 3))
