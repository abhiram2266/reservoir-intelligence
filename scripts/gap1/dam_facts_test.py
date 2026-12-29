"""Does correcting the dam facts (data/official/dam_facts.csv) bring today's capacity closer to the sonar surveys?
All analysed dams with a CWC survey. The survey is truth only; silt comes from the held-out model of each lake.
BEFORE = GDW capacity and year (dams without a GDW year gave no answer; scored here with the register year so the
capacity change can be compared). AFTER = dam_facts. The 1.5x rule was set after seeing surveyed dams of both
groups, so the CONFIRM row is a check, not a clean locked test."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, siltmodel, store  # noqa: E402
from ris.config import CATALOG_PATH  # noqa: E402
raw = pd.read_parquet(CATALOG_PATH).drop_duplicates("gdw_id").set_index("gdw_id"); F = catalog.dam_facts()
part = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake").part
rows = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"):
        continue
    g = int(rid[4:]); s = (store.read_json(rid, "validation_survey") or {}).get("survey") or {}; gr, lv = s.get("gross") or {}, s.get("live") or {}
    if not gr.get("initial_mcm") or not (gr.get("loss_mcm") or 0) > 0:
        continue
    f = F.get(g, {}); c = raw.loc[g]; key = (s["state"] + "|" + s["name"]).lower()
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or c.catch_skm
    yr = c.year_dam if pd.notna(c.year_dam) else f.get("year"); ys = gr["year_survey"]
    if yr is None or yr != yr or not catch or ys <= yr or pd.isna(c.cap_mcm):
        continue
    now = gr["initial_mcm"] - gr["loss_mcm"]; new = f.get("cap_mcm", c.cap_mcm)
    o = dict(rid=rid, name=s["name"], part=part.get(key), changed=f.get("cap_reason", "gdw") != "gdw", had_answer=pd.notna(c.year_dam))
    for t, cap in (("before", float(c.cap_mcm)), ("after", float(new))):
        e = siltmodel.estimate(float(yr), cap, float(catch), ys, None, key)["loss_mcm"]
        o[t] = abs((cap - e) / now - 1) * 100; o[t + "_silt"] = abs(e / gr["loss_mcm"] - 1) * 100
        o[t + "_start"] = abs(cap / gr["initial_mcm"] - 1) * 100
    rows.append(o)
d = pd.DataFrame(rows); d.to_csv(ROOT / "data/benchmark/dam_facts_test.csv", index=False)
print(f"{len(d)} surveyed dams; {(~d.had_answer).sum()} had no silt answer before")
for lab, x in (("all", d), ("EXPLORE", d[d.part == "EXPLORE"]), ("CONFIRM", d[d.part == "CONFIRM"]), ("capacity changed", d[d.changed])):
    for m, t in (("", "capacity today"), ("_start", "starting capacity"), ("_silt", "silt")):
        b, a = x["before" + m], x["after" + m]; q = (b - a).abs() > 1e-9
        p = wilcoxon(b[q], a[q]).pvalue if q.sum() > 5 else np.nan
        print(f"  {lab:17s} n={len(x):3d} {t:18s} median {b.median():5.1f} -> {a.median():5.1f}%   mean {b.mean():6.1f} -> {a.mean():6.1f}%   90th {b.quantile(.9):6.1f} -> {a.quantile(.9):6.1f}%"
              f"   within 10%: {np.mean(b <= 10):.0%} -> {np.mean(a <= 10):.0%}   better/worse {(a < b - 1e-9).sum()}/{(a > b + 1e-9).sum()}  p={p:.3f}")
