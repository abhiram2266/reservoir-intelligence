"""After redo_wrong_area.py: bring the summary, depth map and silt of a re-measured lake up to date. usage: redo_finish.py <gdw id>"""
import logging, sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parent)); warnings.filterwarnings("ignore")
import build_depthmaps  # noqa: E402
from ris import catalog, gee, pipeline, store  # noqa: E402
logging.basicConfig(format="%(asctime)s %(message)s", datefmt="%H:%M"); logging.getLogger("ris.gee").setLevel(logging.INFO)
g = int(sys.argv[1]); res = catalog.get_reservoir(g); rid = res.id; gee.init(); r = pipeline.Run(res, None, full=False)
w, raw = store.read_df(rid, "water", ["date"]), store.read_df(rid, "water_raw", ["date"])
lv, pairs, info = store.read_df(rid, "levels", ["date"]), store.read_df(rid, "pairs", ["date"]), store.read_json(rid, "levels_info")
n = lambda d: 0 if d is None else len(d)  # noqa: E731
r.status["water"] = {"status": "ok", "info": {"usable_dates": n(w), "all_dates": n(raw), "first_year": int(w.date.dt.year.min()), "last_year": int(w.date.dt.year.max())}}
r.status["levels"] = {"status": "ok" if n(lv) else "skipped", "info": {"levels": n(lv), "pairs": n(pairs), "sources": info["sources"]}}
r.run(["storage", "forecast"])
print(build_depthmaps.one(g, refresh=True), flush=True)
print("FINISH DONE", rid, flush=True)
