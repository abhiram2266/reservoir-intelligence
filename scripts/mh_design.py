"""Designed dead / live / gross storage of Maharashtra's major dams (WRD daily report, parsed by github.com/devdattaT/Maharashtra_Dam_status, MIT)
linked to the app's dams by place and name. The report's "storage today" columns are NOT read: only the design figures are.
usage: mh_design.py -> data/official/mh_design.csv"""
import re, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
from rapidfuzz import fuzz
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from ris import catalog, store  # noqa: E402
RAW = Path("D:/ris-tools/mh_reports")
dead, live, gross = "dead_mcum", "live_design_mcum", "gross_design_mcum"
d = pd.read_csv(RAW / "dams_daily.csv", usecols=["dam", "district", dead, live, gross]); L = pd.read_csv(RAW / "dam_locations.csv")
g = d.groupby(["dam", "district"])[[dead, live, gross]].agg(["median", "nunique"]); g.columns = ["dead", "nd", "live", "nl", "gross", "ng"]; g = g.reset_index().merge(L, on=["dam", "district"], how="left")
lat, lon = next(x for x in g if x.startswith("lat")), next(x for x in g if x.startswith("lon"))
norm = lambda s: re.sub(r"\b(dam|reservoir|lake|project|tank|stage|major|sagar|near|dr)\b|\(.*?\)|[^a-z ]", " ", str(s).lower()).strip()  # noqa: E731
R = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    r = catalog.get_reservoir(int(rid[4:]))
    if not (72 < r.lon < 81 and 15.5 < r.lat < 22.2): continue
    km = 111.3 * np.hypot((g[lon] - r.lon) * np.cos(np.radians(r.lat)), g[lat] - r.lat); names = [x for x in (r.name, r.attrs.get("alt_name"), r.attrs.get("dam_name"), r.attrs.get("res_name")) if x]
    s = g.dam.map(lambda n: max(fuzz.token_set_ratio(norm(n), norm(x)) for x in names)); ok = ((km < 12) & (s >= 75)) | (km < 3)
    if not ok.any(): continue
    j = (s - 3 * km.fillna(20))[ok].idxmax(); t = g.loc[j]
    R.append(dict(rid=rid, name=r.name, mh_name=t.dam, km=round(float(km[j]), 1), name_score=round(float(s[j])), dead=t.dead, live=t.live, gross=t.gross, changes=int(max(t.nd, t.nl, t.ng)), ours=r.attrs.get("cap_mcm")))
o = pd.DataFrame(R); o["ratio"] = (o.ours / o.gross).round(3); o.to_csv(ROOT / "data/official/mh_design.csv", index=False)
print(len(o), "linked"); print(o.sort_values("ratio").to_string(index=False))
