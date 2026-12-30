"""Bring levels (and the lowest-usable-level estimate) of newly linked weekly-bulletin dams up to date. usage: link_bulletin.py levels <gdw id> | mddl <gdw id> ..."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from ris import catalog, gee, pipeline, store  # noqa: E402


def lowest(c):
    """Level at which the bulletin's usable storage reaches zero (same method as the rest of gap1_mddl_est.csv)."""
    c = c.dropna(subset=["level_m", "live_bcm"]); c = c[c.live_bcm > 0]
    if len(c) < 8: return None
    lo = c.nsmallest(max(8, len(c) // 5), "level_m")
    return float(np.polyval(np.polyfit(lo.live_bcm, lo.level_m, 2 if len(lo) >= 12 else 1), 0)), float(lo.live_bcm.min() / c.live_cap_bcm.max())


if sys.argv[1] == "levels":
    res = catalog.get_reservoir(int(sys.argv[2])); gee.init(); r = pipeline.Run(res, None, full=False); r.run(["levels"])
    p, i = store.read_df(res.id, "pairs", ["date"]), store.read_json(res.id, "levels_info")
    print(res.id, res.name[:24], r.status.get("levels", {}).get("status"), "pairs", len(p), {k: v.get("points", v.get("status")) for k, v in i["sources"].items()}, flush=True)
else:
    f = ROOT / "data/benchmark/gap1_mddl_est.csv"; t = pd.read_csv(f)
    for g in sys.argv[2:]:
        rid = f"gdw-{g}"; z = lowest(store.read_df(rid, "cwc_weekly", ["date"])); cea = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}
        if z and rid not in set(t.rid): t.loc[len(t)] = [rid, z[0], cea.get("mddl_m"), z[1]]; print(rid, "lowest", round(z[0], 2), "published", cea.get("mddl_m"), "lowest share seen", round(z[1], 3))
    t.to_csv(f, index=False)
