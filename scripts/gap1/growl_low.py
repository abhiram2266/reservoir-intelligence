"""Full and lowest usable level from CWC records in GROWL: full level from its notes; lowest = level where CWC's usable storage reaches zero.
Checked against CEA's official lowest levels. No survey read; the storage figures are used only to find the zero, never as a capacity."""
import re, sys, warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from growl_feasible import M, series, store
from ris import satsilt
R = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    j = store.read_json(rid, "reservoir"); km = np.hypot((M.Latitude - j["lat"]) * 111, (M.Longitude - j["lon"]) * 105); f, l = satsilt.levels(rid)
    cea = (((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}).get("mddl_m"); p = store.read_df(rid, "pairs", ["date"])
    for k in km[km < 12].sort_values().index:
        r = M.loc[k]; note = str(r.Other_Metadata); fr = re.search(r"FRL:([\d.]+)", note); cap = re.search(r"Live Cap FRL:([\d.]+)", note)
        d = series(r.RES_ID); z = np.nan; low_share = np.nan
        if "Storage_Raw" in d and d.Storage_Raw.notna().sum() > 20 and cap and float(cap[1]) > 0:
            s = d[d.Storage_Raw.notna() & (d.Flag_Storage == 0) & (d.Storage_Raw >= 0)]; c = float(cap[1]) * 1000; x = s[(s.Storage_Raw > .002 * c) & (s.Storage_Raw < .12 * c)]; low_share = s.Storage_Raw.min() / c
            if len(x) >= 5 and x.Storage_Raw.min() < .04 * c: z = np.polyval(np.polyfit(np.sqrt(x.Storage_Raw), x.Level_Raw, 2 if len(x) > 11 else 1), 0)
        R.append(dict(rid=rid, name=j["name"][:20], station=str(r.Name)[:22], km=round(km[k], 1), id=r.RES_ID, n=len(d), g_full=float(fr[1]) if fr else np.nan, g_cap=float(cap[1]) * 1000 if cap else np.nan, cap=j["attrs"].get("cap_mcm"), g_low=z, low_share=low_share, app_full=f, app_low=l, cea_low=cea, seen_lo=p.level_m.quantile(.01) if p is not None and len(p) else np.nan, seen_hi=p.level_m.quantile(.99) if p is not None and len(p) else np.nan))
d = pd.DataFrame(R); d.to_csv("D:/ris-tools/growl/low.csv", index=False); same = (d.g_full - d.app_full).abs() < 1.5
c = d[same & d.cea_low.notna() & d.g_low.notna()].drop_duplicates("rid"); e = c.g_low - c.cea_low
print("check against CEA:", len(c), "dams; median miss m", round(e.abs().median(), 2), "bias", round(e.median(), 2), "; within 1 m", (e.abs() < 1).sum(), "; miss as share of usable depth", round((e.abs() / (c.app_full - c.cea_low)).median() * 100, 1), "%"); print(c.assign(miss=e)[["name", "station", "g_low", "cea_low", "miss", "low_share"]].round(2).to_string(index=False))
x = d[d.app_full.isna() | d.app_low.isna()]; print("\nDams without official levels that have a station:"); print(x.drop(columns=["cea_low", "app_low"]).round(2).to_string(index=False))
