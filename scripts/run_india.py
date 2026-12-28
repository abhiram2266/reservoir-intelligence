"""Analyse every Indian reservoir above a size, largest first, unattended: full analysis then the finishing
steps (depth map, laser checks, sediment, trust). Skips reservoirs that already have a depth map.
Run several workers side by side with --worker k --workers n (each takes every n-th reservoir).

    python scripts/run_india.py --min-km2 10 --worker 0 --workers 2
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ris import catalog  # noqa: E402

PY = sys.executable


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-km2", type=float, default=10.0)
    ap.add_argument("--worker", type=int, default=0)
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    cat = catalog.load_catalog()
    india = cat[(cat.country == "India") & (cat.area_skm >= a.min_km2)].sort_values("area_skm", ascending=False)
    ids = [int(g) for g in india.gdw_id][a.worker::a.workers]
    log = ROOT / "data" / "benchmark" / f"india_run_{a.worker}.log"
    # two passes: the second retries anything left incomplete (e.g. a network outage mid-run)
    for n, gid in list(enumerate(ids, 1)) * 2:
        if (ROOT / "data" / "results" / f"gdw-{gid}" / "depth_info.json").exists():
            continue
        t = time.time()
        with open(log, "a", encoding="utf-8") as f:
            r1 = subprocess.run([PY, "-u", "scripts/benchmark.py", "--quick", "--redo", "--ids", str(gid)],
                                cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
            r2 = subprocess.run([PY, "-u", "scripts/finish_all.py", "--ids", str(gid), "--no-wait"],
                                cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
            ok = (ROOT / "data" / "results" / f"gdw-{gid}" / "depth_info.json").exists()
            f.write(f"INDIA [{n}/{len(ids)}] gdw-{gid} {'ok' if ok else 'INCOMPLETE'} "
                    f"(exit {r1.returncode}/{r2.returncode}) {time.time() - t:.0f}s\n")
    with open(log, "a", encoding="utf-8") as f:
        f.write("INDIA WORKER DONE\n")


if __name__ == "__main__":
    main()
