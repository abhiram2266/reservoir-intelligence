"""Recompute the catchment of every reservoir with the whole-lake rule (catchment.outlet_basins) and keep a
log of old vs new area. Writes catchment, catchment_ids and upstream_dams; inlets are redone separately.

    python scripts/audit/redo_catchments.py [gdw ids ...]
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ThreadPoolExecutor
from ris import catalog, catchment, store
ids = [f"gdw-{i}" for i in sys.argv[1:]] or [r for r in sorted(store.processed_ids())
                                              if r.startswith("gdw-") and store.read_json(r, "summary")]
log = Path("data/benchmark/redo_catchments.log")
done = {l.split()[1] for l in log.read_text().splitlines() if l.startswith("DONE ")} if log.exists() else set()

def one(rid):
    if rid in done and len(sys.argv) == 1:
        return f"SKIP {rid}"
    try:
        res = catalog.get_reservoir(int(rid[4:]))
        old = store.read_json(rid, "catchment") or {}
        ids, meta = catchment.upstream_basin_ids(res)
        if sorted(ids) == sorted((store.read_json(rid, "catchment_ids") or {}).get("ids", [])) and old.get("geojson"):
            return f"DONE {rid} same {round(old.get('area_km2') or 0)}"
        gj = catchment.catchment_geometry(ids).simplify(500).getInfo()
        km2 = meta["found_area_km2"]
        ups = catchment.upstream_dams(res, gj)
        store.write_json(rid, "catchment", {"geojson": gj, "meta": meta, "area_km2": km2})
        store.write_json(rid, "catchment_ids", {"ids": ids, "area_km2": km2})
        store.write_df(rid, "upstream_dams", ups)
        return f"DONE {rid} changed {round(old.get('area_km2') or 0)} -> {round(km2)} outlets {meta['outlets']}"
    except Exception as e:  # noqa: BLE001
        return f"FAIL {rid} {type(e).__name__}: {str(e)[:150]}"

with ThreadPoolExecutor(6) as ex, log.open("a") as f:
    for line in ex.map(one, ids):
        print(line, flush=True); f.write(line + "\n"); f.flush()
