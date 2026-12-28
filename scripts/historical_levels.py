"""Reconstruct historical water levels from stable banks (no gauge needed), calibrate and test them
against official levels, and save them as a level source ("Satellite shoreline").

    python scripts/historical_levels.py --gdw-id 367
    python scripts/historical_levels.py --gdw-id 367 --start-year 1985 --end-year 2016
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from ris import bedmap, catalog, gee, store, waterline  # noqa: E402


def reference(res, rid, ref_years: tuple[int, int] | None, tag: str):
    path = store.folder(rid) / f"shore_ref{tag}.npz"
    if path.exists():
        g = np.load(path)
        t = g["transform"]
        return {k: g[k] for k in g.files if k != "transform"} | {"minx": t[0], "maxy": t[1], "step": t[2]}
    pairs = store.read_df(rid, "pairs", parse_dates=["date"])
    if ref_years:
        pairs = pairs[(pairs.date.dt.year >= ref_years[0]) & (pairs.date.dt.year <= ref_years[1])]
    else:
        pairs = pairs[pairs.date.dt.year >= pairs.date.dt.year.max() - 9]
    inlets = store.read_json(rid, "inlets") or []
    idx, _ = bedmap.potential_deposition(res, inlets)
    grid = waterline.reference_grid(res, waterline.reference_image(res, pairs, inlets, idx))
    np.savez_compressed(path, ref=grid["ref"], stable=grid["stable"], slope=grid["slope"], keep=grid["keep"],
                        transform=np.array([grid["minx"], grid["maxy"], grid["step"]]))
    return grid


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gdw-id", type=int, required=True)
    ap.add_argument("--start-year", type=int, default=1985)
    ap.add_argument("--end-year", type=int, default=None)
    ap.add_argument("--ref-years", type=int, nargs=2, default=None,
                    help="build the reference surface only from these years (for out-of-sample tests)")
    ap.add_argument("--tag", default="", help="suffix for output files (tests)")
    a = ap.parse_args()
    gee.init()
    res = catalog.get_reservoir(a.gdw_id)
    rid = res.id
    grid = reference(res, rid, a.ref_years, a.tag)
    pairs = store.read_df(rid, "pairs", parse_dates=["date"])
    pts = waterline.stable_points(grid, pairs.level_m.min() - 2, pairs.level_m.max() + 4)
    print(f"{len(pts)} stable-bank points", flush=True)
    split = waterline.split_levels(res, pts, a.start_year, a.end_year)
    store.write_df(rid, f"shore_split{a.tag}", split)
    off = store.read_df(rid, "official_daily", parse_dates=["date"])
    summary, cal = waterline.calibrate_split(split, off)
    if a.ref_years:
        summary["reference_years"] = a.ref_years
    store.write_df(rid, f"shore_levels{a.tag}", cal)
    store.write_json(rid, f"shore_levels_check{a.tag}", summary)
    print(json.dumps(summary, indent=1))
    print(cal.groupby(cal.date.dt.year).size().to_string())


if __name__ == "__main__":
    main()
