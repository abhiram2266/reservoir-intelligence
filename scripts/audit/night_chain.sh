#!/usr/bin/env bash
# Map fix for every dam: catchment/inlets/rivers offline, river names, audit, then outlines + photos online.
cd "$(dirname "$0")/../.."
PY=.venv/Scripts/python
echo "== offline fix $(date '+%F %T')"
$PY -u scripts/audit/fix_maps_offline.py 2>&1 | grep -E "^(DONE|FAIL|SKIP)" > data/benchmark/fix_maps_run.txt
echo "done $(grep -c ^DONE data/benchmark/fix_maps_run.txt), failed $(grep -c ^FAIL data/benchmark/fix_maps_run.txt)"
grep ^FAIL data/benchmark/fix_maps_run.txt | head
echo "== names $(date '+%F %T')"
$PY -u scripts/audit/name_rivers.py > data/benchmark/name_rivers_run.txt 2>&1; tail -1 data/benchmark/name_rivers_run.txt
$PY scripts/audit/map_audit.py --out data/benchmark/map_audit_after_offline.csv
echo "== outlines $(date '+%F %T')"
$PY -u scripts/audit/redo_outlines_pc.py 2>&1 | grep -E "^(REDONE|FAIL)|DONE" | tail -3
$PY scripts/audit/map_audit.py --out data/benchmark/map_audit_after_all.csv
echo "NIGHT CHAIN DONE $(date '+%F %T')"
