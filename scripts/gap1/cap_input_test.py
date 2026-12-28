"""Which capacity INPUT (no survey) gives the lowest capacity-today error? Surveys are truth only.
A: GDW capacity (app today)   B: register gross if high-confidence match, else GDW   C: geometric mean of the two
D: the one closer to the satellite depth-map volume (an independent measurement of the lake)."""
import json, glob, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, siltmodel, store  # noqa: E402
from ris.catalog import REGISTER_MATCH_PATH  # noqa: E402
m = pd.read_csv(REGISTER_MATCH_PATH); nr = pd.read_parquet(REGISTER_MATCH_PATH.parent / "nrld.parquet").set_index("nrld_id")
rows = []
for p in glob.glob(str(ROOT / "data/results/*/sediment.json")):
    j = json.load(open(p)); c = j.get("survey_check")
    if not c: continue
    rid = Path(p).parent.name; gid = int(rid.split("-")[1]); res = catalog.get_reservoir(gid); a = res.attrs
    s = scene.survey_record(res); g = s["gross"]; orig = g["initial_mcm"]; ys = g["year_survey"]; key = scene.lake_key(res)
    now_s = orig - g["loss_mcm"]
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); yb = a["year_dam"]
    r = m[(m.gdw_id == gid) & (m.confidence == "high")]
    reg = float(nr.loc[r.nrld_id.iloc[0], "gross_storage_mcm"]) if len(r) else np.nan
    dm = (store.read_json(rid, "depth_info") or {}).get("volume_mcm")
    gdw = float(a["cap_mcm"])
    cands = {"A": gdw, "B": reg if reg == reg and reg > 0 else gdw,
             "C": float(np.sqrt(gdw * reg)) if reg == reg and reg > 0 else gdw,
             "D": (min([x for x in (gdw, reg) if x == x and x > 0], key=lambda x: abs(np.log(x / dm))) if dm else gdw)}
    row = {"name": res.name}
    for k, cap in cands.items():
        e = siltmodel.estimate(float(yb), cap, float(catch), ys, None, key)
        frac = e["loss_mcm"] / cap                       # silt as a share of capacity, applied to the true original
        row[k] = abs(100 * ((orig * (1 - frac)) - now_s) / now_s)
        row[k + "_silt"] = abs(100 * (orig * frac - g["loss_mcm"]) / g["loss_mcm"])
    rows.append(row)
d = pd.DataFrame(rows)
for k in "ABCD":
    print(f"{k}: capacity-today median {d[k].median():.1f}%  within 10% {np.mean(d[k] <= 10):.0%}  90th {d[k].quantile(.9):.1f}%   silt median {d[k + '_silt'].median():.1f}%")
