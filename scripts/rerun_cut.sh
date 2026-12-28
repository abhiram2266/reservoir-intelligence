#!/usr/bin/env bash
# After the failed-step redo finishes, re-run reservoirs whose zone was cut at another dam (Almatti: Hippargi pond).
cd "$(dirname "$0")/.."
until grep -q "ALL DONE" data/benchmark/rerun_failed.log 2>/dev/null; do sleep 300; done
.venv/Scripts/python -u scripts/benchmark.py --quick --redo --ids 352
.venv/Scripts/python -u scripts/finish_all.py --ids 352 --force --no-wait
.venv/Scripts/python -u scripts/benchmark.py --table-only
echo "CUT DONE $(date)"
