"""Silt answer and check result for a few dams. usage: one_dam_check.py <gdw> ... (survey = check only)"""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, satsilt, scene, storage, store  # noqa: E402
for g in sys.argv[1:]:
    rid = f"gdw-{g}"; res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); s = scene.survey_record(res).get("gross") or {}; a = res.attrs; catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm")
    e = scene._estimate(res, a["year_dam"], a["cap_mcm"], catch, s.get("year_survey") or 2026.9, scene.lake_key(res) if s else None); full, low = satsilt.levels(rid); p = satsilt.pairs(rid); live = scene._design_live(res); q = p[p.date.dt.year >= p.date.dt.year.max() - 9] if p is not None else None
    c = storage.live_capacity(q, low, full, n_boot=2) if q is not None and full and low is not None else None
    print(rid, res.name[:16], "levels", full, low, "| heights usable", p is not None, "| seen", None if q is None else (round(q.level_m.quantile(.01), 2), round(q.level_m.quantile(.99), 2), len(q)), "| start usable", live and round(live, 1), "| space now", c and (c["live_mcm"], c["measured_share"]), "| silt", round(e["loss_mcm"], 1), "corrected" if e.get("corrected") else "model only", "| survey", s.get("loss_mcm"))
