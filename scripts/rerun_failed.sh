#!/usr/bin/env bash
# Wait for the three re-run groups, then redo steps that failed on Earth Engine congestion.
cd "$(dirname "$0")/.."
L=data/benchmark
until grep -q "^\[10/10\]" $L/rerun_a.log && grep -q "^\[9/9\]" $L/rerun_b.log && grep -q "^\[9/9\]" $L/rerun_c.log; do sleep 120; done
echo "groups done $(date)"
.venv/Scripts/python -u scripts/benchmark.py --quick --redo --ids 1666 1885
.venv/Scripts/python -u -c "
import sys; sys.path.insert(0,'.')
from ris import catalog, pipeline
print(pipeline.run(catalog.get_reservoir(336), steps=['history'])['steps']['history'])"
.venv/Scripts/python -u scripts/finish_all.py --ids 1666 1885 336 --force --no-wait
.venv/Scripts/python -u scripts/benchmark.py --table-only
echo "ALL DONE $(date)"
