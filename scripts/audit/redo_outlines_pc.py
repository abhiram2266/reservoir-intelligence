"""Redraw every reservoir's water outlines (today + the comparison dates) and save today's photo, from
Planetary Computer (ris.pc). Restartable: a reservoir logged as REDONE is skipped. Pauses over the nightly
Wi-Fi outage (01:50-03:00) and while the internet is down.

    python scripts/audit/redo_outlines_pc.py [gdw ids ...]
"""
import sys
import time
import warnings
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
warnings.filterwarnings("ignore")
import requests  # noqa: E402

from ris import catalog, monitor, scene, store, water  # noqa: E402

LOG = Path("data/benchmark/redo_outlines_pc.log")


def online():
    h = datetime.now().hour * 100 + datetime.now().minute
    if 150 <= h < 300:
        return False
    try:
        return requests.get("https://planetarycomputer.microsoft.com/api/stac/v1", timeout=20).ok
    except requests.RequestException:
        return False


ids = [f"gdw-{i}" for i in sys.argv[1:]] or [r for r in sorted(store.processed_ids())
                                              if r.startswith("gdw-") and store.read_json(r, "summary")]
import os  # noqa: E402
if os.environ.get("SHARD"):                      # SHARD=k/N: this worker takes every N-th reservoir (parallel runs)
    k, n = map(int, os.environ["SHARD"].split("/"))
    ids = ids[k::n]
done = {l.split()[1] for l in LOG.read_text().splitlines() if l.startswith("REDONE ")} if LOG.exists() else set()
with LOG.open("a", encoding="utf-8") as f:
    for rid in ids:
        if rid in done:
            continue
        while not online():
            time.sleep(300)
        t = time.time()
        try:
            res = catalog.get_reservoir(int(rid[4:]))
            for p in store.folder(rid).glob("outline_*.json"):
                p.unlink()
            now = scene.water_now(res, refresh=True) or {}
            water.day_photo(res, now["sensor"], now["date"])
            bad = []
            for m in monitor.BACK_MONTHS:
                try:
                    c = monitor.compare_back(res, m, refresh=True)
                    if c.get("available"):
                        water.day_photo(res, c["from_sensor"], c["from_date"])
                except Exception as e:  # noqa: BLE001
                    bad.append(f"{m}m {type(e).__name__}: {str(e)[:80]}")
            line = (f"REDONE {rid} {res.name}: {now.get('date')} seen {now.get('seen_km2')} km2, hidden "
                    f"{now.get('hidden_km2')} km2, {round(time.time() - t)} s{'; ' + '; '.join(bad) if bad else ''}")
        except Exception as e:  # noqa: BLE001
            line = f"FAIL {rid} {type(e).__name__}: {str(e)[:200]}"
        print(line, flush=True)
        f.write(line + "\n")
        f.flush()
print("REDO-OUTLINES DONE", flush=True)
