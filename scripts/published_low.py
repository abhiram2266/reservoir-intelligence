"""CWC's published dead storage level (RSMS list) for every app dam -> data/official/published_low.csv. No survey, no stored-water figure.
Rule: docs/paper/gap1_results.md, "Published lowest levels"."""
import json, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from ris import satsilt, store  # noqa: E402
L = pd.DataFrame(json.load(open(ROOT / "data/official/cwc_rsms_registry.json", encoding="utf-8"))["reservoirs"])
L = L[L.dsl_m.notna() & (L.frl_m - L.dsl_m).between(0, 150, inclusive="neither")]
R = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    full, _ = satsilt.levels(rid)
    if not full: continue
    j = store.read_json(rid, "reservoir")
    km = np.hypot((L.latitude - j["lat"]) * 111, (L.longitude - j["lon"]) * 105)
    k = km[(km < 5) & ((L.frl_m - full).abs() < .6)]
    if len(k):
        q = L.loc[k.idxmin()]; R.append(dict(rid=rid, name=j["name"], cwc_name=q["name"], km=round(k.min(), 2), full_m=q.frl_m, low_m=q.dsl_m))
d = pd.DataFrame(R); d.to_csv(ROOT / "data/official/published_low.csv", index=False); print(len(d), "dams")
