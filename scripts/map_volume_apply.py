"""Give every saved depth map the volume of our own capacity answer (ris.depthmap.apply_capacity), then the laser fix, 3D view,
picture and silt map on top. Works on saved files, no download. usage: map_volume_apply.py [gdw ids]"""
import sys, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from ris import catalog, depthmap, scene, store, validate  # noqa: E402


def one(rid):
    try:
        res = catalog.get_reservoir(int(rid[4:])); g = depthmap.load(rid); info = store.read_json(rid, "depth_info")
        if g is None or not info or info.get("capacity_goal_mcm"):
            return rid, "skipped"
        base = g["depth_base"]; lat = (g["bbox"][1] + g["bbox"][3]) / 2; px = (g["step"] * 111.32) ** 2 * np.cos(np.radians(lat))
        only = bool((store.read_json(rid, "levels_info") or {}).get("terrain_only"))
        n = depthmap.apply_capacity(res, {**{k: v for k, v in g.items() if k not in ("depth_base", "laser_fix")}, "depth": base, "volume_mcm": float(np.nansum(base)) * px, "measured_only": only})
        if "capacity_goal_mcm" not in n:
            return rid, "no capacity answer: old way kept"
        depthmap.save(rid, n); f = validate.laser_fix(res) or {}; b = depthmap.basin3d(rid, refresh=True, keep_land=True)
        depthmap.preview_png(rid, str(ROOT / "data/benchmark/depth" / f"{rid}.png")); scene.model(res, refresh=True); i = store.read_json(rid, "depth_info")
        return rid, f"{info['volume_mcm']} -> {i['volume_mcm']} (goal {n['capacity_goal_mcm']}) laser {bool(f.get('applied'))} 3D {'ok' if b else 'NEEDS DOWNLOAD'}"
    except Exception as e:  # noqa: BLE001
        return rid, f"FAILED {type(e).__name__}: {str(e)[:150]}"


if __name__ == "__main__":
    ids = [f"gdw-{a}" for a in sys.argv[1:]] or [r for r in store.processed_ids() if r.startswith("gdw-")]
    with ProcessPoolExecutor(3) as ex:
        for r in ex.map(one, ids):
            print(*r, flush=True)
    print("APPLY DONE")
