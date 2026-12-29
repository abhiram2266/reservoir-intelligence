"""Survey-free quality signs for the satellite-measured usable capacity, one row per analysed dam with level pairs.
  top_ratio  lake area our curve gives at full level / independent mapped lake area (GDW polygon; JRC occurrence > 0)
  scatter    median distance of the area-level pairs from the curve, share of the area
  cover      share of the usable range actually seen; mono = how monotone area is with level (Spearman)"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import scene, storage, store, catalog  # noqa: E402
est = pd.read_csv(ROOT / "data/benchmark/gap1_mddl_est.csv").set_index("rid")
def levels(rid):
    cea = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}
    wk = store.read_df(rid, "cwc_weekly", ["date"])
    frl = cea.get("frl_m") or (float(wk.frl_m.dropna().median()) if wk is not None and "frl_m" in wk and wk.frl_m.notna().any() else None)
    m = cea.get("mddl_m")
    if m is not None and frl and not (frl - 150 < m < frl): m = None
    if m is None and rid in est.index: m = float(est.loc[rid, "mddl_est"])
    return frl, m, "CEA" if cea.get("mddl_m") else "weekly"
def row(rid):
    frl, m, src = levels(rid); pr = store.read_df(rid, "pairs", ["date"])
    if not frl or m is None or not m < frl or pr is None or not len(pr): return None
    p = pr[pr.date.dt.year >= pr.date.dt.year.max() - 9]; L = storage.live_capacity(p, m, frl, n_boot=20)
    if not L: return None
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; live = scene._design_live(res)
    hi = p[p.level_m >= frl - .1 * (frl - m)]; z = p.level_m; q = p.assign(b=pd.qcut(z, min(20, max(3, len(p) // 12)), duplicates="drop"))
    scat = (q.area_km2 / q.groupby("b", observed=True).area_km2.transform("median") - 1).abs().median()
    return dict(rid=rid, name=res.name, frl=frl, mddl=m, msrc=src, pairs=len(p), cap=a.get("cap_mcm"), area=a.get("area_skm"), live=live, slive=L["live_mcm"],
        top=hi.area_km2.median() if len(hi) > 2 else np.nan, n_top=len(hi), top_ratio=(hi.area_km2.median() / a["area_skm"]) if len(hi) > 2 and a.get("area_skm") else np.nan,
        cover=L["measured_share"], scatter=scat, mono=p.level_m.corr(p.area_km2, method="spearman"),
        need=live / ((frl - m)) if live else np.nan)      # mean lake area the design table implies over the usable range
if __name__ == "__main__":
    d = pd.DataFrame([x for x in ThreadPoolExecutor(8).map(row, [r for r in store.processed_ids() if r.startswith("gdw")]) if x])
    d["mean_area"] = d.slive / (d.frl - d.mddl); d["impl"] = d.need / d.top
    d.to_csv(ROOT / "data/benchmark/sat_quality.csv", index=False); print(len(d))
