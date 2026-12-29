"""Silt estimate of every surveyed app dam, saved for before/after comparison. usage: score_snapshot.py <out.csv> [folder with old pairs/levels_info]"""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, store
if len(sys.argv) > 2:
    old, rd, rj = Path(sys.argv[2]), store.read_df, store.read_json
    def rdf(rid, n, dates=None):
        f = old / rid / f"{n}.csv"
        return pd.read_csv(f, parse_dates=dates) if n in ("pairs", "levels") and f.exists() and f.stat().st_size > 5 else rd(rid, n, dates)
    store.read_df = rdf
R = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; g = scene.survey_record(res).get("gross") or {}
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); b, cap = a.get("year_dam"), a.get("cap_mcm")
    if not (b and cap and catch): continue
    sv = (g.get("loss_mcm") or 0) > 0 and g["year_survey"] > b
    e = scene._estimate(res, b, cap, catch, g["year_survey"] if sv else 2026.5, scene.lake_key(res) if sv else None)
    if e: R.append(dict(rid=rid, name=res.name[:26], surveyed=sv, truth=g["loss_mcm"] if sv else None, start=g["initial_mcm"] if sv else None, cap=cap, model=e.get("model_only_mcm", e["loss_mcm"]), est=e["loss_mcm"], fixed=bool(e.get("corrected"))))
pd.DataFrame(R).to_csv(sys.argv[1], index=False)
