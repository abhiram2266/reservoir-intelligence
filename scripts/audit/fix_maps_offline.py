"""Redo catchment, river inlets and feeding-river lines for every reservoir from local HydroSHEDS files
(ris.hydro_local). No network. Logs old vs new to data/benchmark/fix_maps.log.

    python scripts/audit/fix_maps_offline.py [gdw ids ...]

Rivers: rebuilt where rivers.json is missing, has no line, or its biggest line misses the lake; a line
already drawn from OpenStreetMap that reaches the lake is kept (it carries the river's real name). The
first inlet's name comes from the dam catalogue's river when the new line has none; names for the rest are
looked up later (scripts/audit/name_rivers.py, needs the map server).
"""
import json
import math
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
warnings.filterwarnings("ignore")
from shapely.geometry import mapping, shape  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from ris import catalog, hydro_local as hl, store  # noqa: E402
from ris.catchment import upstream_dams  # noqa: E402

LOG = Path("data/benchmark/fix_maps.log")


def lake_of(res):
    parts = [res.polygon] if res.polygon is not None else []
    for k in ("water_now", "zone"):
        g = (store.read_json(res.id, k) or {}).get("geojson")
        if g:
            parts.append(shape(g).buffer(0))
    return unary_union(parts).buffer(0) if parts else None


def river_ok(rid, lake, catch):
    rv = store.read_json(rid, "rivers") or []
    lines = [r for r in rv if r.get("geometry")]
    if not lines or any(r.get("source") == "HydroRIVERS v1.0" for r in rv):
        return False
    big = shape(max(lines, key=lambda r: r.get("share") or 0)["geometry"])
    return big.distance(lake) * 111 <= 2 and big.intersects(catch.buffer(0.01))


def one(rid):
    res = catalog.get_reservoir(int(rid[4:]))
    lake = lake_of(res)
    if lake is None:
        return f"SKIP {rid} no lake outline"
    old = store.read_json(rid, "catchment") or {}
    c = hl.catchment(lake, (res.lon, res.lat))
    catch = shape(c["geojson"])
    inside = lake.intersection(catch).area / lake.area
    store.write_json(rid, "catchment", {"geojson": c["geojson"], "meta": c["meta"], "area_km2": c["area_km2"]})
    store.write_json(rid, "catchment_ids", {"ids": c["basin_ids"], "area_km2": c["area_km2"]})
    store.write_df(rid, "upstream_dams", upstream_dams(res, c["geojson"]))
    inl = hl.inlets(lake, (res.lon, res.lat))
    store.write_json(rid, "inlets", inl)
    kept = river_ok(rid, lake, catch)
    if not kept:
        out = []
        for k, i in enumerate(inl, 1):
            g = hl.main_stem(i["hyriv_id"], catch, lake)
            name = res.river if (k == 1 and isinstance(res.river, str) and res.river.strip()) else None
            out.append({"index": k, "name": name, "share": i["share_of_dam_catchment"], "upstream_km2": i["upstream_km2"],
                        "inlet": [i["lon"], i["lat"]], "cell": [i["lon"], i["lat"]],
                        "geometry": mapping(g) if g is not None else None, "source": "HydroRIVERS v1.0",
                        "name_source": "dam catalogue" if name else None})
        store.write_json(rid, "rivers", out)
    return (f"DONE {rid} catchment {round(old.get('area_km2') or 0)} -> {round(c['area_km2'])} km2, lake inside "
            f"{inside:.3f}, outlets {c['meta']['outlets']}, inlets {len(inl)}, rivers {'kept' if kept else 'rebuilt'}")


if __name__ == "__main__":
    ids = [f"gdw-{i}" for i in sys.argv[1:]] or [r for r in sorted(store.processed_ids())
                                                  if r.startswith("gdw-") and store.read_json(r, "summary")]
    hl.links()
    with LOG.open("a", encoding="utf-8") as f:
        for rid in ids:
            try:
                line = one(rid)
            except Exception as e:  # noqa: BLE001
                line = f"FAIL {rid} {type(e).__name__}: {str(e)[:200]}"
            print(line, flush=True)
            f.write(line + "\n")
