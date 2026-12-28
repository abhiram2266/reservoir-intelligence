"""Rebuild every analysed reservoir's silt model with the new placement (ris/siltplace.py). Log: refresh_all.log"""
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, store  # noqa: E402
ids = [r for r in sorted(store.processed_ids()) if r.startswith("gdw-") and store.exists(r, "depth_info")]
ok = fail = 0
for rid in ids:
    t = time.time()
    try:
        m = scene.model(catalog.get_reservoir(int(rid.split("-")[1])), refresh=True)
        ok += bool(m); print(rid, "ok" if m else "none", m and m.get("placement"), m and m.get("dead_share_source"), f"{time.time() - t:.0f}s", flush=True)
    except Exception as e:  # noqa: BLE001
        fail += 1; print(rid, "ERROR", type(e).__name__, str(e)[:120], flush=True)
print(f"DONE ok {ok} fail {fail} of {len(ids)}", flush=True)
