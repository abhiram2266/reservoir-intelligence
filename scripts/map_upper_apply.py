"""Redraw saved depth maps with the dry-land fix, then laser fix, 3D view, picture and silt map. Saved files only, no download.
Maps drawn from levels that have since changed by over 1 m are listed for a new build instead (they need new satellite grids).
usage: map_upper_apply.py [gdw ids]"""
import sys, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from ris import catalog, depthmap, scene, store, validate  # noqa: E402


def out_of_date(info, pr):
    q = pr[pr.date.dt.year >= pr.date.dt.year.max() - 9].level_m
    return abs(q.quantile(.02) - info["lowest_seen_m"]) > 1 or abs(q.quantile(.98) - info["highest_seen_m"]) > 1


def one(rid):
    try:
        res = catalog.get_reservoir(int(rid[4:])); info = store.read_json(rid, "depth_info"); pr = store.read_df(rid, "pairs", ["date"])
        if not info or pr is None or not len(pr) or not (store.folder(rid) / "depth_raw.npz").exists(): return rid, "skipped: no map"
        if out_of_date(info, pr): return rid, "OUT OF DATE"
        g = depthmap.build(res, pr, info["full_level_m"])
        if g is None: return rid, "skipped: too few pairs"
        depthmap.save(rid, g); f = validate.laser_fix(res) or {}; b = depthmap.basin3d(rid, refresh=True, keep_land=True)
        depthmap.preview_png(rid, str(ROOT / "data/benchmark/depth" / f"{rid}.png")); scene.model(res, refresh=True); i = store.read_json(rid, "depth_info")
        return rid, f"{info['volume_mcm']} -> {i['volume_mcm']} (goal {i.get('capacity_goal_mcm')}) laser {bool(f.get('applied'))} 3D {'ok' if b else 'NEEDS DOWNLOAD'}"
    except Exception as e:  # noqa: BLE001
        return rid, f"FAILED {type(e).__name__}: {str(e)[:150]}"


if __name__ == "__main__":
    ids = [f"gdw-{a}" for a in sys.argv[1:]] or [r for r in store.processed_ids() if r.startswith("gdw-")]
    with ProcessPoolExecutor(3) as ex:
        for r in ex.map(one, ids): print(*r, flush=True)
    print("APPLY DONE")
