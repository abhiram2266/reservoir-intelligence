"""Test terrain-shoreline levels on reservoirs that have measured levels (altimetry / official / shoreline).
For each, compare the DEM level with the measured level on the same image dates. Writes
data/benchmark/demlevels_check.csv. Usage: python scripts/check_demlevels.py [gdw ids...]"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ris import catalog, demlevels, store  # noqa: E402

ids = [int(x) for x in sys.argv[1:]] or [int(p.parent.name[4:]) for p in (ROOT / "data" / "results").glob("gdw-*/pairs.csv")]
rows = []
for gid in ids:
    rid = f"gdw-{gid}"
    pairs, water = store.read_df(rid, "pairs", ["date"]), store.read_df(rid, "water", ["date"])
    if pairs is None or water is None or len(pairs) < 8 or not store.exists(rid, "zone"):
        continue
    try:
        res = catalog.get_reservoir(gid)
        dl, info = demlevels.levels_from_areas(res, water)
    except Exception as e:  # noqa: BLE001
        rows.append({"gdw_id": gid, "status": f"error {type(e).__name__}: {str(e)[:80]}"}); continue
    m = pairs[["date", "level_m", "level_source"]].merge(dl[["date", "level_m", "level_unc_m"]], on="date", suffixes=("_meas", "_dem"))
    r = {"gdw_id": gid, "name": res.name, "status": info.get("status"), "h0_m": info.get("h0_m"), "n": len(m)}
    if len(m) >= 5:
        d = m.level_m_dem - m.level_m_meas
        r.update(bias_m=round(d.median(), 2), rmse_m=round((d ** 2).mean() ** .5, 2),
                 rmse_after_bias_m=round(((d - d.median()) ** 2).mean() ** .5, 2), unc_med_m=round(m.level_unc_m.median(), 2),
                 within_unc=round(((d - d.median()).abs() <= m.level_unc_m).mean(), 2), sources=",".join(sorted(m.level_source.unique())))
    rows.append(r); print(r, flush=True)
out = pd.DataFrame(rows)
out.to_csv(ROOT / "data" / "benchmark" / "demlevels_check.csv", index=False)
print(out.to_string())
