"""Accuracy scoreboard: every check against measured truth, for every reservoir, in one table.

    python scripts/scoreboard.py [--tag before]

Truth used (never our own model):
  storage   CEA daily bulletin live storage vs our area-level-storage curve at the same gauge level
  survey    CWC capacity resurvey vs our live capacity
  laser_bed ICESat-2 heights on dry exposed bed vs our depth map
  laser_crv ICESat-2 bed heights vs the height our area-level curve predicts
Writes data/benchmark/scoreboard_<tag>.csv and prints medians, so a change can be judged by
re-running and comparing tags."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "data" / "results"


def js(d: Path, k: str):
    p = d / f"{k}.json"
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="now")
    a = ap.parse_args()
    rows = []
    for d in sorted(RES.glob("gdw-*")):
        r = {"rid": d.name, "name": (js(d, "reservoir") or {}).get("name")}
        vo = js(d, "validation_official") or {}
        if vo.get("error_pct_of_range") is not None:
            r.update(storage_err_pct_range=vo["error_pct_of_range"], storage_diff_pct=vo.get("difference_pct"),
                     storage_days=vo.get("days"))
        vs = (js(d, "validation_survey") or {}).get("comparison") or {}
        if vs.get("difference_pct") is not None:
            r.update(survey_diff_pct=vs["difference_pct"])
        vi = js(d, "validation_icesat2") or {}
        if vi.get("usable"):
            m = vi.get("measured_part") or vi.get("all") or {}
            r.update(laser_bed_mae_m=m.get("median_abs_error_m"), laser_bed_bias_m=m.get("bias_m"),
                     laser_bed_pts=m.get("points"))
        vc = js(d, "validation_icesat2_curve") or {}
        if vc.get("usable"):
            r.update(laser_crv_mae_m=vc.get("median_abs_error_m"), laser_crv_bias_m=vc.get("bias_m"))
        di = js(d, "depth_info") or {}
        r.update(measured_share=di.get("measured_share"))
        li = js(d, "levels_info") or {}
        r.update(terrain_only=bool(li.get("terrain_only")))
        rows.append(r)
    t = pd.DataFrame(rows)
    out = ROOT / "data" / "benchmark" / f"scoreboard_{a.tag}.csv"
    t.to_csv(out, index=False)
    def line(col, label, absval=False, unit="%"):
        v = t[col].dropna() if col in t else pd.Series(dtype=float)
        if absval:
            v = v.abs()
        if len(v):
            print(f"{label:<46} n={len(v):>3}  median {v.median():6.2f}{unit}  p90 {v.quantile(.9):6.2f}{unit}")
    print(f"scoreboard {a.tag}: {len(t)} reservoirs -> {out.name}")
    line("storage_err_pct_range", "storage vs CEA bulletin (rmse, % of range)")
    line("storage_diff_pct", "storage vs CEA bulletin (|total diff|)", True)
    line("survey_diff_pct", "live capacity vs CWC resurvey (|diff|)", True)
    line("laser_bed_mae_m", "depth map vs ICESat-2 dry bed (median |err|)", unit=" m")
    line("laser_crv_mae_m", "area-level curve vs ICESat-2 bed (median |err|)", unit=" m")
    line("measured_share", "share of depth map measured (not modelled)", unit="")


if __name__ == "__main__":
    main()
