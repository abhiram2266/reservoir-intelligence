"""Build again, with new satellite grids, every depth map drawn from levels that have since changed by over 1 m; then capacity rule,
laser fix, 3D view, picture and silt map. Needs Earth Engine. A failed dam keeps its old files. usage: rebuild_old_maps.py [--list] [gdw ids]"""
import sys, time, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from map_upper_apply import out_of_date  # noqa: E402
from ris import catalog, depthmap, gee, satsilt, scene, store, validate  # noqa: E402
want = [f"gdw-{a}" for a in sys.argv[1:] if a.isdigit()]; todo = []
for rid in [r for r in store.processed_ids() if r.startswith("gdw-")]:
    i, p = store.read_json(rid, "depth_info"), store.read_df(rid, "pairs", ["date"])
    if i and p is not None and len(p) >= 12 and (rid in want if want else out_of_date(i, p)): todo.append((catalog.get_reservoir(int(rid[4:])).attrs.get("area_skm") or 0, rid))
todo = [r for _, r in sorted(todo)]                        # small lakes first: most maps repaired soonest
print("out of date:", len(todo), *todo, flush=True)
if "--list" in sys.argv: sys.exit()
gee.init()
for rid in todo:
    t = time.time()
    try:
        res = catalog.get_reservoir(int(rid[4:])); old = store.read_json(rid, "depth_info"); p = store.read_df(rid, "pairs", ["date"])
        q = p[p.date.dt.year >= p.date.dt.year.max() - 9].level_m; hi, lo = float(q.quantile(.98)), float(q.quantile(.02)); full = satsilt.levels(rid)[0]
        full = full if full and -1 <= full - hi <= 5 + .5 * (hi - lo) else None          # else: highest seen level
        g = depthmap.build(res, p, full, refresh=True)
        if g is None: print(rid, "no curve: old map kept", flush=True); continue
        depthmap.save(rid, g); f = validate.laser_fix(res) or {}
        b = depthmap.basin3d(rid, refresh=True, keep_land=True) or depthmap.basin3d(rid, refresh=True)
        depthmap.preview_png(rid, str(ROOT / "data/benchmark/depth" / f"{rid}.png")); scene.model(res, refresh=True); i = store.read_json(rid, "depth_info")
        print(rid, res.name[:22], f"{old['volume_mcm']} -> {i['volume_mcm']} (goal {i.get('capacity_goal_mcm')}, design {res.attrs.get('cap_mcm')}) full {i['full_level_m']:.1f} laser {bool(f.get('applied'))} 3D {bool(b)} {time.time() - t:.0f} s", flush=True)
    except Exception as e:  # noqa: BLE001
        print(rid, f"FAILED {type(e).__name__}: {str(e)[:150]}", flush=True)
print("REBUILD DONE")
