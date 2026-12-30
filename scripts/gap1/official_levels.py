"""Official full / lowest levels for dams that have none in the app: CWC's RSMS list and Andhra's reservoir list. No survey, no silt figure.
Match: within 5 km and the list's capacity within 15 % of ours, or the same name. -> data/benchmark/official_levels_found.csv"""
import json, re, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import satsilt, store  # noqa: E402
L = []
for r in json.load(open(ROOT / "data/official/cwc_rsms_registry.json", encoding="utf-8"))["reservoirs"]:
    if r.get("frl_m") and r.get("dsl_m"): L.append(("CWC", r["name"], r["latitude"], r["longitude"], r["frl_m"], r["dsl_m"], (r.get("gross_cap_bcm") or np.nan) * 1000, (r.get("live_cap_bcm") or np.nan) * 1000))
for r in pd.read_csv("D:/ris-tools/ap_levels/reservoirs.csv").itertuples():
    f = Path(f"D:/ris-tools/ap_levels/raw/{r.uuid}_ext.json")
    if not f.exists(): continue
    e = json.loads(f.read_text(encoding="utf-8"))
    try: L.append(("Andhra", r.name, r.lat, r.lon, float(e["fullreservoirlevel"]), float(e["deadstoragelevel"]), float(e["designcapacity"]) * 28.3168, (float(e["designcapacity"]) - float(e["deadstorage"])) * 28.3168))
    except (TypeError, ValueError, KeyError): pass
L = pd.DataFrame(L, columns=["src", "lname", "lat", "lon", "full", "low", "gross", "live"]); L = L[(L.full - L.low).between(1, 150)]
norm = lambda s: re.sub(r"[^a-z]", "", re.sub(r"\(.*|dam|reservoir|project|tank|lake|sagar", "", str(s).lower()))
R = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    f, l = satsilt.levels(rid); p = store.read_df(rid, "pairs", ["date"])
    if (f and l is not None) or p is None or len(p) < 10: continue
    j = store.read_json(rid, "reservoir"); cap = j["attrs"].get("cap_mcm") or np.nan; km = np.hypot((L.lat - j["lat"]) * 111, (L.lon - j["lon"]) * 105)
    k = L[(km < 5) & (((L.gross / cap - 1).abs() < .15) | (L.lname.map(norm) == norm(j["name"])))]
    if not len(k): continue
    q = k.loc[km[k.index].idxmin()]; g = set(p.level_source)
    R.append(dict(rid=rid, name=j["name"][:22], src=q.src, lname=q.lname, km=round(km[q.name], 1), cap=cap, gross=q.gross, live=q.live, full=q.full, low=q.low, had_full=f, seen_lo=p.level_m.quantile(.01), seen_hi=p.level_m.quantile(.99), n=len(p), sources="|".join(sorted(map(str, g))), surveyed=bool(((store.read_json(rid, "validation_survey") or {}).get("survey") or {}).get("gross"))))
d = pd.DataFrame(R); d.round(3).to_csv(ROOT / "data/benchmark/official_levels_found.csv", index=False); print(len(d)); print(d.round(1).to_string(index=False))
