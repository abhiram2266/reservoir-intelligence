"""Drop saved dam-wall lines that do not touch the lake (ris.scene.wall_on_lake), for every dam. Offline."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ris import catalog, scene, store  # noqa: E402

n_dams = n_drop = 0
for rid in sorted(r for r in store.processed_ids() if r.startswith("gdw-")):
    w = store.read_json(rid, "dam_wall") or {}
    feats = (w.get("geojson") or {}).get("features") or []
    if not feats:
        continue
    keep = scene.wall_on_lake(catalog.get_reservoir(int(rid[4:])), feats)
    if len(keep) < len(feats):
        n_dams += 1; n_drop += len(feats) - len(keep)
        w["geojson"] = {"type": "FeatureCollection", "features": keep} if keep else None
        w["trimmed"] = f"{len(feats) - len(keep)} line(s) away from the lake dropped (scene.wall_on_lake)"
        store.write_json(rid, "dam_wall", w)
        print(rid, f"{len(feats)} -> {len(keep)}", flush=True)
print("dams changed", n_dams, "lines dropped", n_drop)
