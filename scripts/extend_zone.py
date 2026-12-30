"""Repair a lake boundary that cuts off real water, then measure the areas again (rule: docs/paper/gap1_results.md, "Lake water outside the saved boundary"). usage: extend_zone.py <gdw id>
Adds water seen outside in at least two of three separate Sentinel-2 image sets. Keeps a copy of the old results first. No survey is used."""
import shutil, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import ee
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "gap1")]
import zone_check as Z  # noqa: E402
from shapely.geometry import shape  # noqa: E402
from shapely.ops import unary_union  # noqa: E402
from ris import catalog, gee, pipeline, store, water  # noqa: E402
rid = f"gdw-{sys.argv[1]}"; res = catalog.get_reservoir(int(sys.argv[1])); gee.init(); keep = Path("D:/reservoir-intelligence-backup-2026-12-28/before-zone") / rid
if not keep.exists(): shutil.copytree(store.folder(rid), keep)
if not store.read_json(rid, "zone_extra"):
    z, shp, near, ims, days, top = Z.setup(res); assert len(ims) == 3, "fewer than three clear image sets"
    two = ims[0][1].add(ims[1][1]).add(ims[2][1]).gte(2).selfMask().toByte()
    fc = gee.getinfo_retry(two.reduceToVectors(geometry=near.bounds(), scale=30, maxPixels=1e10, geometryType="polygon", eightConnected=True, tileScale=4))["features"]
    g = unary_union([shape(f["geometry"]).buffer(0) for f in fc]); km2 = round(gee.getinfo_retry(two.multiply(ee.Image.pixelArea()).divide(1e6).reduceRegion(ee.Reducer.sum(), near, 30, maxPixels=1e10)).popitem()[1], 2)
    store.write_json(rid, "zone_extra", {"km2": km2, "dates": [str(d.date()) for d in days], "source": "Sentinel-2, water in 2+ of 3 image sets", "geojson": g.__geo_interface__})
    z["top_m"] = top; new = water.add_extra(res, z); print(rid, res.name[:22], "zone", keep and store.json.loads((keep / "zone.json").read_text(encoding="utf8"))["zone_km2"] if hasattr(store, "json") else "", "->", new["zone_km2"], "added", km2, flush=True)
r = pipeline.Run(res, lambda f, m: print(__import__("time").strftime("%H:%M"), m, flush=True), full=True); r.run(["water", "levels", "storage"]); w = store.read_df(rid, "water", ["date"]); print("EXTEND DONE", rid, "largest area now", round(w.area_km2.max(), 1), {k: v.get("status") for k, v in r.status.items()}, flush=True)
