"""The app's own code path (ris/satsilt.py) against the sonar surveys, corrected dams only and all dams."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, siltmodel, store  # noqa: E402
R = []; used = 0
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; g = scene.survey_record(res).get("gross") or {}
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); b, cap = a.get("year_dam"), a.get("cap_mcm")
    if not (b and cap and catch): continue
    if not (g.get("loss_mcm") or 0) > 0 or g["year_survey"] <= b:
        used += bool((scene._estimate(res, b, cap, catch, 2026.5, None) or {}).get("corrected")); continue
    e = scene._estimate(res, b, cap, catch, g["year_survey"], scene.lake_key(res)); used += bool(e.get("corrected"))
    R.append(dict(name=res.name, corrected=bool(e.get("corrected")), truth=g["loss_mcm"], start=g["initial_mcm"], cap=cap, old=e.get("model_only_mcm", e["loss_mcm"]), new=e["loss_mcm"], lo=e["loss_lo_mcm"], hi=e["loss_hi_mcm"]))
d = pd.DataFrame(R); print("dams in the app corrected by satellites:", used)
for lab, x in (("corrected dams", d[d.corrected]), ("all surveyed dams", d)):
    e0, e1 = abs(x.old / x.truth - 1) * 100, abs(x.new / x.truth - 1) * 100; now = x.start - x.truth
    c0, c1 = abs((x.cap - x.old) / now - 1) * 100, abs((x.cap - x.new) / now - 1) * 100
    print(f"{lab} n={len(x)}: silt median {e0.median():.1f} -> {e1.median():.1f}%  mean {e0.mean():.0f} -> {e1.mean():.0f}%  within 25% {(e0 < 25).mean():.0%} -> {(e1 < 25).mean():.0%} | capacity today median {c0.median():.1f} -> {c1.median():.1f}%  mean {c0.mean():.1f} -> {c1.mean():.1f}% | survey inside our 90% range {((x.truth >= x.lo) & (x.truth <= x.hi)).mean():.0%}")
