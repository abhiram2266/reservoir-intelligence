"""Score the method against official surveys for every reservoir that has official daily levels.

For each reservoir linked in ris/links.py: run water -> levels -> storage -> catchment -> history, then
collect the satellite live storage, the CWC survey, the historical-level accuracy and the change between
decades into one table: data/benchmark/india.csv (+ .json with the details).

    python scripts/benchmark.py                 # all linked reservoirs, skipping those already scored
    python scripts/benchmark.py --ids 336 1959   # just these
    python scripts/benchmark.py --table-only     # rebuild the table from saved results

Network: everything heavy runs on Earth Engine; each reservoir downloads only a few MB to ~30 MB.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd  # noqa: E402

from ris import catalog, links, pipeline, store  # noqa: E402

CORE = ["water", "levels", "storage", "catchment", "history"]
QUICK = ["water", "levels", "storage"]      # recent images only: enough to score live storage vs surveys
QUICK_START_YEAR = 2015
OUT = Path(__file__).resolve().parent.parent / "data" / "benchmark"


def scored(rid: str, steps: list[str] = CORE) -> bool:
    s = store.read_json(rid, "summary") or {}
    return all(s.get("steps", {}).get(k, {}).get("status") in ("ok", "skipped") for k in steps)


def row(gid: int) -> dict:
    rid = f"gdw-{gid}"
    res = store.read_json(rid, "reservoir") or {}
    link = links.LINKS[gid]
    info = (store.read_json(rid, "levels_info") or {}).get("sources", {})
    cea = info.get("CEA official", {})
    vs = store.read_json(rid, "validation_survey") or {}
    sat, comp, sv = vs.get("satellite") or {}, vs.get("comparison") or {}, vs.get("survey") or {}
    live = sv.get("live") or {}
    shore = store.read_json(rid, "shore_levels_check") or {}
    vo = store.read_json(rid, "validation_official") or {}
    ch = store.read_df(rid, "capacity_change")
    era = None
    if ch is not None and len(ch):
        first = ch[ch.from_era == ch.from_era.iloc[0]].tail(1).iloc[0] if "from_era" in ch else ch.iloc[-1]
        era = {k: (first[k].item() if hasattr(first[k], "item") else first[k]) for k in ch.columns}
    steps = (store.read_json(rid, "summary") or {}).get("steps", {})
    return {
        "gdw_id": gid, "name": (link["cea"].title() if str(res.get("name", "")).startswith("Unnamed")
                                else res.get("name")), "cea_name": link["cea"], "state": sv.get("state"),
        "frl_m": cea.get("frl_m"), "mddl_m": cea.get("mddl_m"),
        "survey_year": live.get("year_survey"), "survey_built": live.get("year_built"),
        "survey_initial_live_mcm": live.get("initial_mcm"), "survey_loss_mcm": live.get("loss_mcm"),
        "survey_live_now_mcm": comp.get("survey_live_now_mcm"),
        "satellite_live_mcm": sat.get("live_mcm"), "satellite_p05": sat.get("live_p05_mcm"),
        "satellite_p95": sat.get("live_p95_mcm"), "measured_share": sat.get("measured_share"),
        "observed_levels_m": sat.get("observed_levels_m"), "satellite_years": sat.get("years"),
        "difference_pct": comp.get("difference_pct"),
        "official_curve_error_pct": vo.get("difference_pct"),
        "history_usable": shore.get("usable"), "history_matched_days": shore.get("matched_days"),
        "history_median_err_m": shore.get("median_abs_error_m"), "history_rmse_m": shore.get("rmse_m"),
        "history_within_1m": shore.get("share_within_1m"),
        "era_change": era,
        "errors": {k: v.get("reason") for k, v in steps.items() if k in CORE and v.get("status") == "error"},
    }


def table(ids: list[int]) -> pd.DataFrame:
    rows = [row(g) for g in ids if (store.folder(f"gdw-{g}") / "summary.json").exists()]
    df = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "india.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    flat = df.drop(columns=["era_change", "errors", "observed_levels_m", "satellite_years"], errors="ignore")
    flat.to_csv(OUT / "india.csv", index=False)
    return flat


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*", type=int)
    ap.add_argument("--table-only", action="store_true")
    ap.add_argument("--redo", action="store_true", help="re-run reservoirs that were already scored")
    ap.add_argument("--quick", action="store_true",
                    help=f"images from {QUICK_START_YEAR} only, no historical levels (about 4x cheaper)")
    a = ap.parse_args()
    steps = QUICK if a.quick else CORE
    if a.quick:
        from ris import water
        water.START_YEAR = QUICK_START_YEAR
    ids = a.ids or list(links.LINKS)
    if not a.table_only:
        todo = [g for g in ids if a.redo or not scored(f"gdw-{g}", steps)]
        print(f"{len(todo)} of {len(ids)} reservoirs to run", flush=True)
        for i, gid in enumerate(todo, 1):
            res = catalog.get_reservoir(gid)
            t0 = time.time()
            try:
                s = pipeline.run(res, steps)
                st = {k: s["steps"][k]["status"] for k in steps}
                print(f"[{i}/{len(todo)}] {res.name}: {time.time() - t0:.0f}s {st}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"[{i}/{len(todo)}] {res.name}: FAILED {type(e).__name__}: {e}", flush=True)
            table(list(links.LINKS))      # the national table always covers every linked reservoir
    t = table(list(links.LINKS))
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(t[["name", "survey_year", "survey_live_now_mcm", "satellite_live_mcm", "measured_share",
                 "difference_pct", "history_median_err_m", "history_matched_days"]].to_string(index=False))


if __name__ == "__main__":
    main()
