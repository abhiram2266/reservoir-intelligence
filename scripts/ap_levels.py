"""Daily level + storage of Andhra Pradesh reservoirs since 2016 from the state's public dashboard (the read-only query its public
report page makes; no login). One month per call, kept as D:/ris-tools/ap_levels/months/YYYYMM.csv. usage: ap_levels.py"""
import calendar, datetime as dt, json, subprocess, time
from pathlib import Path
import pandas as pd
OUT = Path("D:/ris-tools/ap_levels"); M = OUT / "months"; M.mkdir(parents=True, exist_ok=True)
AP = "6f86292b-dd9a-4987-bb8f-c3940263b349"; bad = 0; today = dt.date.today(); y, m = today.year, today.month
while (y, m) >= (2015, 1):
    p = M / f"{y}{m:02d}.csv"
    if not p.exists() or (y, m) == (today.year, today.month):
        q = dict(pEUUID=AP, pType="RESERVOIR", cType="RESERVOIR", src="STATE_AND_CENTRAL_STATIONS", format="DAILY", sDate=f"{y}{m:02d}01", eDate=f"{y}{m:02d}{calendar.monthrange(y, m)[1]}", classification=["AGGREGATED_DATA"], aggr="LATEST")
        r = subprocess.run(["curl", "-s", "-f", "-m", "90", "-H", "Content-Type: application/json", "-X", "POST", "https://apwrims.ap.gov.in/api/reservoir/timeseries", "-d", json.dumps(q)], capture_output=True)
        try: j = json.loads(r.stdout)
        except ValueError: j = None
        if j is None:
            bad += 1; print(y, m, "no answer", flush=True)
            if bad >= 5: raise SystemExit("STOP: five failures")
            time.sleep(60); continue
        bad = 0; rows = [(u, k, v.get("level"), v.get("storage")) for u, x in j.items() if isinstance(x, dict) for k, v in x.items() if k.isdigit()]
        pd.DataFrame(rows, columns=["uuid", "date", "level_m", "storage_tmc"]).to_csv(p, index=False); print(y, m, len(rows), flush=True); time.sleep(3)
    y, m = (y, m - 1) if m > 1 else (y - 1, 12)
d = pd.concat([pd.read_csv(p) for p in sorted(M.glob("*.csv"))]); d["date"] = pd.to_datetime(d.date.astype(str)); d.drop_duplicates(["uuid", "date"]).to_csv(OUT / "levels.csv", index=False); print("AP DONE", len(d))
