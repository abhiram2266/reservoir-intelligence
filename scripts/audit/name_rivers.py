"""Fill in names of river lines that have none (OpenStreetMap, via ris.rivers.river_at at the inlet).

    python scripts/audit/name_rivers.py [gdw ids ...]
"""
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
warnings.filterwarnings("ignore")
from ris import rivers, store  # noqa: E402

ids = [f"gdw-{i}" for i in sys.argv[1:]] or [r for r in sorted(store.processed_ids())
                                              if r.startswith("gdw-") and store.read_json(r, "summary")]
for rid in ids:
    rv = store.read_json(rid, "rivers") or []
    todo = [r for r in rv if not r.get("name")]
    if not todo:
        continue
    got = []
    for r in todo:
        try:
            n = rivers.river_at(*r["inlet"])
        except Exception as e:  # noqa: BLE001
            n = None
            print(f"{rid} map server: {str(e)[:60]}", flush=True)
        if n:
            r["name"], r["name_source"] = n, "OpenStreetMap"
            got.append(n)
    store.write_json(rid, "rivers", rv)
    print(f"{rid}: named {len(got)} of {len(todo)} {got}", flush=True)
print("NAMES DONE", flush=True)
