"""Analyse (or update) a list of reservoirs so the dashboard opens them instantly.

    python scripts/precompute.py --india-top 100          # 100 largest Indian reservoirs by capacity
    python scripts/precompute.py --update                 # refresh every reservoir already analysed
    python scripts/precompute.py --ids 367 1234

Mind the free Earth Engine quota (Community tier: 150 EECU-hours/month). A first full analysis of a
reservoir costs much more than a weekly update, which only fetches new images.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ris import catalog, pipeline, store  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--india-top", type=int, default=0)
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--ids", nargs="*", type=int, default=[])
    ap.add_argument("--max", type=int, default=1000, help="stop after this many reservoirs")
    a = ap.parse_args()
    ids: list[int] = list(a.ids)
    if a.update:
        ids += [int(r.split("-")[1]) for r in store.processed_ids() if r.startswith("gdw-")]
    if a.india_top:
        cat = catalog.load_catalog()
        top = cat[(cat.country == "India") & cat.has_polygon].sort_values("cap_mcm", ascending=False)
        ids += top.gdw_id.head(a.india_top).astype(int).tolist()
    ids = list(dict.fromkeys(ids))[: a.max]
    print(f"{len(ids)} reservoirs")
    failures = 0
    for i, gid in enumerate(ids, 1):
        res = catalog.get_reservoir(gid)
        t0 = time.time()
        try:
            s = pipeline.run(res)
            bad = [k for k, v in s["steps"].items() if v["status"] == "error"]
            print(f"[{i}/{len(ids)}] {res.name}: {time.time() - t0:.0f}s, errors: {bad or 'none'}", flush=True)
        except Exception as e:  # noqa: BLE001
            failures += 1
            print(f"[{i}/{len(ids)}] {res.name}: FAILED {e}", flush=True)
    sys.exit(1 if failures == len(ids) and ids else 0)


if __name__ == "__main__":
    main()
