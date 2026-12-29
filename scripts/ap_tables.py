"""Level -> storage tables of Andhra Pradesh reservoirs from the state's public dashboard (apwrims.ap.gov.in, no login).
Read-only calls the public pages make themselves; raw answers kept in D:/ris-tools/ap_levels. usage: ap_tables.py"""
import json, subprocess, time
from pathlib import Path
import pandas as pd
OUT = Path("D:/ris-tools/ap_levels"); (OUT / "raw").mkdir(parents=True, exist_ok=True); B = "https://apwrims.ap.gov.in/api"; TMC = 28.3168


def get(u, p):
    if not p.exists():
        r = subprocess.run(["curl", "-sg", "-f", "-m", "40", f"{B}/{u}"], capture_output=True); time.sleep(.7)
        if r.returncode: return None
        json.loads(r.stdout); p.write_bytes(r.stdout)
    return json.loads(p.read_text(encoding="utf-8"))


rows, tab = [], []
for x in get("reservoir/map/all", OUT / "raw/map.json")["locationTypeLocationList"][0]["locationList"]:
    d = x["locationData"]; u = d["locationUuid"]; e = get(f"v2/reservoir/extension/{u}", OUT / f"raw/{u}_ext.json") or {}; t = get(f"reservoir/ratingdata/fetch/{u}", OUT / f"raw/{u}_table.json") or []
    v = sorted({(r["ratingValue"], r["storageValue"]) for r in t if not r["deleted"] and r["storageValueUnit"] == "TMC"}); tab += [(u, a, round(b * TMC, 4)) for a, b in v]
    rows.append(dict(uuid=u, name=d["displayName"], lat=d["extensions"]["latitude"], lon=d["extensions"]["longitude"], frl=e.get("fullreservoirlevel"), design_tmc=e.get("designcapacity"), dead_tmc=e.get("deadstorage"), n=len(v), table_top_mcm=round(v[-1][1] * TMC, 2) if v else None, table_top_m=v[-1][0] if v else None))
d = pd.DataFrame(rows); d.to_csv(OUT / "reservoirs.csv", index=False); pd.DataFrame(tab, columns=["uuid", "level_m", "mcm"]).to_csv(OUT / "tables.csv", index=False)
print(len(d), "reservoirs,", int((d.n > 5).sum()), "with a table"); print(d.drop(columns=["uuid", "lat", "lon"]).to_string())
