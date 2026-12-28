"""Bring every benchmark reservoir up to date after its re-run: map data, depth map, sediment, laser checks.

    python scripts/finish_all.py                     # all linked reservoirs, waiting for running re-runs
    python scripts/finish_all.py --ids 336 1666      # just these, now
    python scripts/finish_all.py --bedmap            # also the measured bed change (Earth Engine heavy)

Each step is skipped when its result already exists (pass --force to redo), so the script can be stopped and
started again. While re-runs are going (data/benchmark/rerun_*.log), a reservoir is taken only once its
re-run has finished. Writes data/benchmark/finish.csv (one row per reservoir, the status of every step).
"""
from __future__ import annotations

import argparse
import re
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import pandas as pd  # noqa: E402

from ris import catalog, links, pipeline, scene, store, validate  # noqa: E402

BENCH = ROOT / "data" / "benchmark"
# the re-runs started with these id lists (scripts/benchmark.py --quick --redo --ids ...), in this order
RERUNS = {"rerun_a.log": [352, 344, 1666, 1883, 325, 336, 7673, 1959, 1961, 6951],
          "rerun_b.log": [340, 1921, 1895, 1885, 367, 351, 315, 323, 1705],
          "rerun_c.log": [1643, 7434, 326, 334, 363, 355, 1687, 337, 1880],
          "rerun_datum.log": [326, 344]}        # re-run after the laser-measured datum moved their water zone


def rerun_pending() -> set[int]:
    """Reservoirs whose re-run has not finished yet (nothing pending when the logs are gone)."""
    pending = set()
    for name, ids in RERUNS.items():
        p = BENCH / name
        if not p.exists():
            continue
        done = len(re.findall(r"^\[\d+/\d+\] ", p.read_text(encoding="utf-8", errors="ignore"), re.M))
        pending |= set(ids[done:])
    return pending


def step(row: dict, name: str, fn) -> None:
    t = time.time()
    try:
        r = fn()
        row[name] = r if isinstance(r, str) else "ok"
    except Exception as e:  # noqa: BLE001 - record and go on with the next step
        row[name] = f"error {type(e).__name__}: {str(e)[:90]}"
        traceback.print_exc(limit=1)
    row[name + "_s"] = round(time.time() - t)


def finish(gid, force: bool, with_bedmap: bool) -> dict:
    """gid: a GDW id, or a Reservoir (e.g. an OpenStreetMap dam opened from the map)."""
    import build_depthmaps
    res = gid if isinstance(gid, catalog.Reservoir) else catalog.get_reservoir(gid)
    rid = res.id
    row = {"gdw_id": gid if not isinstance(gid, catalog.Reservoir) else rid, "name": res.name}
    has = lambda k: store.exists(rid, k) and not force  # noqa: E731

    if not store.exists(rid, "curves"):
        row["status"] = "no storage curves (water/levels step failed); re-run the reservoir first"
        return row
    step(row, "dam_wall", lambda: "kept" if has("dam_wall") and (store.read_json(rid, "dam_wall") or {}).get("geojson")
         else scene.dam_wall(res, refresh=True) and "ok")
    step(row, "catchment", lambda: "kept" if has("catchment") else pipeline.run(res, steps=["catchment"])["steps"]["catchment"]["status"])
    step(row, "forecast", lambda: pipeline.run(res, steps=["forecast"])["steps"]["forecast"]["status"])
    if with_bedmap:
        step(row, "bedmap", lambda: "kept" if has("bed_change") else pipeline.run(res, steps=["bedmap"])["steps"]["bedmap"]["status"])
    # depth map + water today + sediment model (build_depthmaps does all three)
    step(row, "depthmap", lambda: "kept" if has("depth_info") and has("water_now") and has("sediment")
         else build_depthmaps.one(gid, refresh=False, res=res)["status"])
    # laser: curve + datum first (the depth map uses the datum), then the deep-bed fix and the bed check
    step(row, "laser_curve", lambda: (validate.icesat2_curve(res) or {}).get("usable") and "ok" or "no laser data yet")
    step(row, "laser_fix", lambda: (validate.laser_fix(res) or {}).get("applied") and "applied" or "not needed / no data")
    step(row, "laser_bed", lambda: (validate.icesat2_bed(res) or {}).get("usable") and "ok" or "no dry-bed points")
    step(row, "sediment", lambda: scene.model(res, refresh=True) and "ok")       # on the (fixed) depth map
    sed = store.read_json(rid, "sediment")
    if sed and store.exists(rid, "bed_change"):
        step(row, "model_check", lambda: (validate.model_check(res, sed) or {}).get("verdict", "n/a"))
    row["trust"] = "; ".join(f"{t['result']}: {t['grade']}" for t in validate.trust(rid))
    row["status"] = "done"
    return row


def save(rows: list[dict]) -> None:
    p = BENCH / "finish.csv"
    old = pd.read_csv(p) if p.exists() else pd.DataFrame()
    new = pd.DataFrame(rows)
    if len(old):
        new = pd.concat([old[~old.gdw_id.isin(new.gdw_id)], new], ignore_index=True)
    new.to_csv(p, index=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*", type=int)
    ap.add_argument("--force", action="store_true", help="redo steps whose results exist")
    ap.add_argument("--bedmap", action="store_true", help="also measure bed change between eras (Earth Engine heavy)")
    ap.add_argument("--no-wait", action="store_true", help="skip reservoirs still being re-run instead of waiting")
    a = ap.parse_args()
    todo = list(a.ids or links.LINKS)
    rows = []
    while todo:
        pending = rerun_pending()
        ready = [g for g in todo if g not in pending]
        if not ready:
            if a.no_wait:
                break
            print(f"waiting for re-runs: {sorted(pending & set(todo))}", flush=True)
            time.sleep(600)
            continue
        gid = ready[0]
        todo.remove(gid)
        t = time.time()
        try:
            row = finish(gid, a.force, a.bedmap)
        except Exception as e:  # noqa: BLE001
            row = {"gdw_id": gid, "status": f"FAILED {type(e).__name__}: {str(e)[:120]}"}
        row["seconds"] = round(time.time() - t)
        print({k: v for k, v in row.items() if not k.endswith("_s")}, flush=True)
        rows.append(row)
        save(rows)


if __name__ == "__main__":
    main()
