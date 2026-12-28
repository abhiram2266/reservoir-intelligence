"""Re-measure the recent water record with the current water test, then redraw the outlines and comparisons.

    python scripts/redo_recent_water.py [--months 32] [gdw ids ...]

Used after the dark-water test was added to water.water_bands (2026-12-12): Sentinel-2 missed clear,
near-black water in narrow arms, so "What changed" showed lakebed drying where water still stood.
The last ``--months`` cover every comparison on the page (up to 30 months back)."""
import argparse
import sys
import warnings
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")
from ris import catalog, gee, monitor, scene, store, water  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("ids", nargs="*")
ap.add_argument("--months", type=int, default=32)
ap.add_argument("--outlines-only", action="store_true", help="areas already re-measured: redraw outlines and comparisons")
a = ap.parse_args()
ids = [f"gdw-{i}" for i in a.ids] or [r for r in store.processed_ids()
                                      if r.startswith("gdw-") and store.read_json(r, "summary")]
start = (pd.Timestamp(date.today()) - pd.DateOffset(months=a.months)).strftime("%Y-%m-%d")
gee.init()
for rid in ids:
    try:
        res = catalog.get_reservoir(int(rid[4:]))
        raw = store.read_df(rid, "water_raw", ["date"])
        if raw is None or raw.empty:
            continue
        before = store.read_json(rid, "water_now") or {}
        if a.outlines_only:
            fresh = raw.iloc[:0]
        else:
            fresh = water.area_since(res, start)
        if not a.outlines_only:
            raw = (pd.concat([raw[raw.date < start], fresh]).drop_duplicates(["date", "sensor"], keep="last")
                   .sort_values(["date", "sensor"]).reset_index(drop=True))
            raw["date"] = pd.to_datetime(raw["date"])
            store.write_df(rid, "water_raw", raw)
            clean = water.clean_series(raw)
            store.write_df(rid, "water", clean)
            store.write_df(rid, "water_lowest", water.yearly_lowest(clean))
        for f in store.folder(rid).glob("outline_*.json"):
            f.unlink()
        now = scene.water_now(res, refresh=True) or {}
        for m in monitor.BACK_MONTHS:
            monitor.compare_back(res, m, refresh=True)
        print(f"{rid} {res.name}: {len(fresh)} images re-measured; now {before.get('area_km2')} -> "
              f"{now.get('area_km2')} km2 ({now.get('date')})", flush=True)
    except Exception as e:  # noqa: BLE001 - one failure must not stop the round
        print(f"{rid} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
print("REDO-WATER DONE", flush=True)
