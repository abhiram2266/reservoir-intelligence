"""Re-apply the ICESat-2 deep-bed fix (validate.laser_fix) and the sediment model on the fixed depth map.

    python scripts/refix_laser.py 326 1952 ...

Used after the fix's volume rule changed (2026-12-12): the old rule could pile the deep part's volume into
a few untouched cells (Rihand: +10,000%). Each fix starts again from the stored depth_base."""
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")
from ris import catalog, scene, store, validate  # noqa: E402

for g in sys.argv[1:]:
    res = catalog.get_reservoir(int(g))
    try:
        f = validate.laser_fix(res) or {}
        scene.model(res, refresh=True)
        d = store.read_json(res.id, "depth_info") or {}
        print(f"gdw-{g} {res.name}: max {d.get('max_depth_before_laser_m')} -> {d.get('max_depth_m')} m, "
              f"volume {d.get('volume_mcm')} MCM, dropped {f.get('volume_dropped_mcm')} MCM, "
              f"deep x{f.get('deep_scaled_by')}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"gdw-{g} failed: {type(e).__name__}: {e}", flush=True)
print("REFIX DONE", flush=True)
