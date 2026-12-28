"""Draw every dam's feeding rivers over the WHOLE catchment from HydroRIVERS v1.0 (local file, no network).

Before: each river line came from OpenStreetMap by name and was cut at ~150 km (ris.rivers.MAX_REACH_DEG), so a
big basin showed a stub (Bhakra: the Sutlej stopped at 78.0 E; its source near Mansarovar is at 82.4 E, where it
carries another name). Now: each river keeps its name, share and inlet, but its line is the main stem traced up
to the catchment edge (ris.hydro_local.main_stem), plus its big side rivers (ris.hydro_local.branches).

    python scripts/audit/full_rivers.py [gdw ids ...]
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import warnings; warnings.filterwarnings("ignore")
from shapely.geometry import Point, mapping, shape  # noqa: E402
from ris import hydro_local as hl, store  # noqa: E402


def lake_of(rid):
    w = (store.read_json(rid, "water_now") or {}).get("geojson")
    return shape(w).buffer(0) if w else None


def one(rid):
    rv = store.read_json(rid, "rivers") or []
    inl = [i for i in (store.read_json(rid, "inlets") or []) if i.get("hyriv_id")]
    c = (store.read_json(rid, "catchment") or {}).get("geojson")
    lake = lake_of(rid)
    if not rv or not inl or not c or lake is None:
        return f"SKIP {rid} (rivers {len(rv)}, inlets {len(inl)}, catchment {bool(c)}, lake {lake is not None})"
    catch = shape(c).buffer(0)
    done = 0
    # pair each river with its lake inlet: by size order when both lists are the same length (a river's saved
    # point can be the river-flow model's cell, tens of km up the valley), else the nearest inlet within 8 km
    ranked = dict(zip(sorted(range(len(rv)), key=lambda k: -(rv[k].get("share") or 0)),
                      sorted(inl, key=lambda x: -x["upstream_km2"]))) if len(rv) == len(inl) else {}
    for k, r in enumerate(rv):
        i = ranked.get(k)
        if i is None:
            p = Point(*r["inlet"])
            i = min(inl, key=lambda x: p.distance(Point(x["lon"], x["lat"])))
            if p.distance(Point(i["lon"], i["lat"])) * 111 > 8:      # no traced inlet near this river: keep it
                continue
        g = hl.main_stem(i["hyriv_id"], catch, lake)
        if g is None:
            continue
        r["geometry"] = mapping(g); r["line_source"] = "HydroRIVERS v1.0, main stem to the catchment edge"
        r["branches"] = [{"upstream_km2": round(a, 1), "geometry": mapping(b)} for a, b in hl.branches(i["hyriv_id"], catch, lake)]
        done += 1
    store.write_json(rid, "rivers", rv)
    return f"DONE {rid} rivers {done}/{len(rv)}, side rivers {sum(len(r.get('branches') or []) for r in rv)}"


if __name__ == "__main__":
    ids = [f"gdw-{i}" for i in sys.argv[1:]] or sorted(r for r in store.processed_ids() if r.startswith("gdw-"))
    for rid in ids:
        try:
            print(one(rid), flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"FAIL {rid} {type(e).__name__}: {str(e)[:150]}", flush=True)
