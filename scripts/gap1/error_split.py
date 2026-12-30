"""Where does the remaining silt error come from: the usable part (satellites see it) or the bottom part (they do not)? Diagnosis only: surveys are used to check, never as input.
Dams whose survey gives both a gross and a live loss for the same year; app estimate as shown."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, store
R = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; sv = scene.survey_record(res); g, l = sv.get("gross") or {}, sv.get("live") or {}
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); b, cap = a.get("year_dam"), a.get("cap_mcm")
    if not (b and cap and catch and (g.get("loss_mcm") or 0) > 0 and g["year_survey"] > b): continue
    e = scene._estimate(res, b, cap, catch, g["year_survey"], scene.lake_key(res))
    if not e: continue
    r = dict(rid=rid, name=res.name[:24], total=g["loss_mcm"], est=e["loss_mcm"], fixed=bool(e.get("corrected")), est_bottom=e.get("dead_loss_mcm"))
    if l.get("loss_mcm") is not None and l.get("year_survey") == g["year_survey"] and g["loss_mcm"] >= l["loss_mcm"]:
        r.update(usable=l["loss_mcm"], bottom=g["loss_mcm"] - l["loss_mcm"], bottom0=(g["initial_mcm"] or np.nan) - (l["initial_mcm"] or np.nan))
    R.append(r)
d = pd.DataFrame(R); q = d.dropna(subset=["usable", "est_bottom"]).copy(); q["est_usable"] = q.est - q.est_bottom
q["miss"] = (q.est / q.total - 1) * 100; q["from_usable"] = (q.est_usable - q.usable) / q.total * 100; q["from_bottom"] = (q.est_bottom - q.bottom) / q.total * 100
print(len(d), "surveyed;", len(q), "with both parts\n", q[["rid", "name", "fixed", "total", "usable", "bottom", "bottom0", "miss", "from_usable", "from_bottom"]].sort_values("miss", key=abs).round(0).to_string(index=False))
for k, x in [("all", q), ("corrected", q[q.fixed]), ("model only", q[~q.fixed])]:
    print(k, len(x), "median |miss| %.0f%%; part due to usable %.0f, to bottom %.0f points; miss if bottom were perfect %.0f%%, if usable were perfect %.0f%%; bottom miss is the larger one in %d dams" % (x.miss.abs().median(), x.from_usable.abs().median(), x.from_bottom.abs().median(), x.from_usable.abs().median(), x.from_bottom.abs().median(), (x.from_bottom.abs() > x.from_usable.abs()).sum()))
s = d[d.rid == "gdw-341"].iloc[0]; print("Sriram Sagar: survey total", s.total, "| estimate", round(s.est), "of which bottom", round(s.est_bottom))
