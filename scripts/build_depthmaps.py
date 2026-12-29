"""Build the depth (bathymetry) map and the 3D basin for every benchmark reservoir, plus a preview picture.

    python scripts/build_depthmaps.py                  # all linked reservoirs that have water levels
    python scripts/build_depthmaps.py --ids 336 1666 --refresh

Network: Earth Engine does the per-pixel work; each reservoir downloads a few MB (bed grid + land heights).
Writes data/results/<rid>/depth.npz, depth_info.json, basin3d_*.png and data/benchmark/depth/<rid>.png;
also the 3D-scene data: catchment + inlets (if missing), dam_wall.json, water_now.json, sediment model;
data/benchmark/depthmaps.csv lists depth-map volume next to the official gross storage.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pandas as pd  # noqa: E402

from ris import catalog, depthmap, links, pipeline, scene, store  # noqa: E402

OUT = ROOT / "data" / "benchmark" / "depth"


STALE = ("depth.npz", "depth_raw.npz", "freq_raw.npz", "depth_info.json", "basin3d.json", "basin3d_elev.png", "basin3d_photo.jpg", "basin3d_tex.jpg", "sediment.npz", "sediment.json")


def one(gid, refresh: bool, res=None) -> dict:
    res = res or catalog.get_reservoir(gid)
    rid = res.id
    pairs = store.read_df(rid, "pairs", ["date"])
    off = store.read_df(rid, "official_daily", ["date"])
    frl = float(off.frl_m.dropna().iloc[-1]) if off is not None and off.frl_m.notna().any() else None
    t0 = time.time()
    g = depthmap.build(res, pairs, frl, refresh=refresh)
    if g is None:
        for f in STALE:                      # a map drawn from levels that no longer exist must not stay on the page
            (store.folder(rid) / f).unlink(missing_ok=True)
        return {"gdw_id": gid, "name": res.name, "status": "no depth map (too few level-area pairs)"}
    depthmap.save(rid, g)
    depthmap.basin3d(rid, refresh=True)
    OUT.mkdir(parents=True, exist_ok=True)
    depthmap.preview_png(rid, str(OUT / f"{rid}.png"))
    extras = _scene(res, rid)
    info = store.read_json(rid, "depth_info") or {}
    deep = (store.read_json(rid, "validation_survey") or {}).get("deep") or {}
    gross = (deep.get("gross_comparison") or {}).get("survey_gross_now_mcm")
    return {"gdw_id": gid, "name": res.name, "status": "ok", "seconds": round(time.time() - t0),
            "max_depth_m": info.get("max_depth_m"), "mean_depth_m": info.get("mean_depth_m"),
            "measured_share": info.get("measured_share"), "deep_source": info.get("deep_source"),
            "map_volume_mcm": info.get("volume_mcm"), "survey_gross_mcm": gross,
            "difference_pct": round(100 * (info["volume_mcm"] / gross - 1), 1) if gross and info.get("volume_mcm") else None,
            **extras}


def _scene(res, rid: str) -> dict:
    """Data for the 3D overview, hotspot and timeline views (each part optional)."""
    out = {}
    try:
        if store.read_json(rid, "catchment") is None:
            pipeline.run(res, steps=["catchment"])
        out["catchment_km2"] = (store.read_json(rid, "catchment") or {}).get("area_km2")
    except Exception as e:  # noqa: BLE001
        out["catchment_km2"] = f"failed: {str(e)[:80]}"
    out["dam_wall_lines"] = len(((scene.dam_wall(res, refresh=True) or {}).get("geojson") or {}).get("features", []))
    try:
        w = scene.water_now(res, refresh=True)
        out["water_now"] = w and w["date"]
    except Exception as e:  # noqa: BLE001
        out["water_now"] = f"failed: {str(e)[:80]}"
    sed = scene.model(res, refresh=True)
    if sed:
        out.update(sediment_type=sed["type"], sediment_loss_now_mcm=sed["loss_now_mcm"],
                   sediment_from=sed["kind"])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*", type=int)
    ap.add_argument("--refresh", action="store_true", help="download the Earth Engine grids again")
    a = ap.parse_args()
    rows = []
    for gid in a.ids or list(links.LINKS):
        try:
            r = one(gid, a.refresh)
        except Exception as e:  # noqa: BLE001
            r = {"gdw_id": gid, "status": f"FAILED {type(e).__name__}: {str(e)[:150]}"}
        print(r, flush=True)
        rows.append(r)
    p = ROOT / "data" / "benchmark" / "depthmaps.csv"
    old = pd.read_csv(p) if p.exists() else pd.DataFrame()
    new = pd.DataFrame(rows)
    if len(old):
        new = pd.concat([old[~old.gdw_id.isin(new.gdw_id)], new], ignore_index=True)
    new.to_csv(p, index=False)


if __name__ == "__main__":
    main()
