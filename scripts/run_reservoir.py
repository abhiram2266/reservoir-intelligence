"""Analyse one reservoir from the command line.

    python scripts/run_reservoir.py --query "Mettur"
    python scripts/run_reservoir.py --gdw-id 367 --steps water levels storage
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ris import catalog, pipeline  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--gdw-id", type=int)
    g.add_argument("--query")
    ap.add_argument("--steps", nargs="*", choices=pipeline.STEPS)
    ap.add_argument("--full", action="store_true", help="recompute everything instead of updating")
    a = ap.parse_args()
    if a.query:
        hits = catalog.search(a.query, 5)
        if hits.empty:
            sys.exit(f"No reservoir matches {a.query!r}")
        print("Matches:\n" + "\n".join(f"  {r.gdw_id}: {r.display_name}" for r in hits.itertuples()))
        gid = int(hits.iloc[0].gdw_id)
    else:
        gid = a.gdw_id
    res = catalog.get_reservoir(gid)
    print(f"\nAnalysing {res.name} ({res.id})")
    summary = pipeline.run(res, a.steps, progress=lambda f, m: print(f"  [{f:4.0%}] {m}", flush=True), full=a.full)
    for step, s in summary["steps"].items():
        if a.steps and step not in a.steps:
            continue
        print(f"  {step:10} {s['status']:8} {s.get('seconds', '')}s  {s.get('reason') or json.dumps(s.get('info', {}), default=str)[:150]}")
    print(f"\n{summary['availability']['level_name']}")


if __name__ == "__main__":
    main()
