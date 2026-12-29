"""Re-measure lakes whose water-area record was made with an old, wrong outline (docs/ROADMAP.md). usage: redo_wrong_area.py <gdw id>"""
import json, sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); warnings.filterwarnings("ignore")
from ris import catalog, levels, pipeline, store  # noqa: E402
g = int(sys.argv[1]); res = catalog.get_reservoir(g); rid = res.id; r = pipeline.Run(res, lambda f, m: print(f"{f:4.0%} {m}", flush=True), full=True)
if g == 7663:      # Mylavaram: the SWOT lake it overlaps is Gandikota (92 km2, 208 m), so keep the level record it has
    old = store.read_df(rid, "levels", ["date"]), store.read_json(rid, "levels_info"); levels.collect = lambda *_: old
if g == 1925:      # Kadra: levels were read off the sea; take gauge + SWOT first, then rebuild the outline from them
    lv, info = levels.collect(res); print(json.dumps(info["sources"])[:600], info["alignment"], flush=True); store.write_df(rid, "levels", lv)
    (store.folder(rid) / "zone.json").unlink(missing_ok=True)
for step in ("water", "levels", "storage"):
    try: print(step, json.dumps(getattr(r, "step_" + step)(), default=str)[:500], flush=True)
    except pipeline.SkipStep as e: print(step, "skipped:", e, flush=True)
print("REDO DONE", rid, flush=True)
