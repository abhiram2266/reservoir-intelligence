"""CWC's official dead storage level (RSMS list, via the MIT-licensed wrislib registry) against the levels used so far."""
import json, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); from ris import store, satsilt
w = pd.DataFrame(json.load(open(ROOT / "data/official/cwc_rsms_registry.json", encoding="utf-8"))["reservoirs"]); R = []
for rid in store.processed_ids():
    j = store.read_json(rid, "reservoir"); fr, lo = satsilt.levels(rid); d = np.hypot((w.latitude - j["lat"]) * 111, (w.longitude - j["lon"]) * 105); 
    wk = store.read_df(rid, "cwc_weekly", ["date"]); f2 = float(wk.frl_m.dropna().median()) if wk is not None and "frl_m" in wk and wk.frl_m.notna().any() else fr
    k = w[(d < 40) & ((w.frl_m - (f2 or -999)).abs() < .6)] if f2 else w[d < 8]       # same place and same full level
    if len(k): r = k.loc[d[k.index].idxmin()]; cea = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}; R.append(dict(rid=rid, name=j["name"][:24], rsms=r["name"], km=round(d[r.name], 1), frl=f2, rfrl=r.frl_m, used=lo, dsl=r.dsl_m, cea=cea.get("mddl_m"), live=r.live_cap_bcm * 1000, gross=r.gross_cap_bcm * 1000, dead=r.dead_cap_bcm * 1000, cap=j["attrs"].get("cap_mcm")))
d = pd.DataFrame(R); d.to_csv(ROOT / "data/benchmark/rsms_match.csv", index=False)
if __name__ == "__main__":
    print(len(d), "app dams matched;", d.dsl.notna().sum(), "with an official dead storage level;", (d.dsl.notna() & d.cea.isna()).sum(), "of these had no published level before")
    x = d[d.dsl.notna()].assign(vs_used=lambda v: v.dsl - v.used, vs_cea=lambda v: v.dsl - v.cea); print("official vs CEA-published:", x.vs_cea.describe().round(2).to_dict()); print(x[["rid", "name", "rsms", "km", "frl", "rfrl", "used", "dsl", "vs_used", "vs_cea", "live", "gross", "cap"]].round(1).sort_values("vs_used").to_string())
