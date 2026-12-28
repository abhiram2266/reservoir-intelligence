#!/usr/bin/env bash
# Re-measure every reservoir's whole image record with the gauge-tested water test (water.WATER_TEST =
# otsu_m_dark, chosen 2026-12-13 by scripts/water_benchmark.py), then everything that depends on it:
# levels, storage, outlines and comparisons, depth map, sediment, trust. Gauged reservoirs first.
# Serial; pauses over the nightly Wi-Fi outage. Skips reservoirs already logged as done (restartable).
cd "$(dirname "$0")/.."
LOG=data/benchmark/redo_all_water.log
IDS=$(.venv/Scripts/python -c "
import sys; sys.path.insert(0, '.')
from ris import store
ids = [r for r in store.processed_ids() if r.startswith('gdw-') and store.read_json(r, 'summary')]
gauged = [r for r in ids if (store.RESULTS_DIR / r / 'official_daily.csv').exists() or (store.RESULTS_DIR / r / 'cwc_weekly.csv').exists()]
print(' '.join(r[4:] for r in gauged + [r for r in ids if r not in gauged]))")
echo "== REDO-ALL-WATER $(date '+%F %T'): $(echo $IDS | wc -w) reservoirs" >> $LOG
for g in $IDS ; do
  grep -q "^REDONE gdw-$g " $LOG && continue
  h=$(date +%H%M); while [ "$h" -ge 0145 ] && [ "$h" -lt 0300 ] || ! curl -s -m 15 -o /dev/null https://github.com; do sleep 300; h=$(date +%H%M); done
  echo "== gdw-$g $(date '+%F %T')" >> $LOG
  .venv/Scripts/python -u scripts/run_reservoir.py --gdw-id $g --steps water levels storage --full 2>&1 | grep -v -i warn | tail -4 >> $LOG
  .venv/Scripts/python -u scripts/redo_recent_water.py --outlines-only $g 2>&1 | grep -v -i warn | grep -v "DONE" >> $LOG
  .venv/Scripts/python -u scripts/finish_all.py --ids $g --force --no-wait 2>&1 | grep -v -i warn | tail -1 >> $LOG
  echo "REDONE gdw-$g $(date '+%F %T')" >> $LOG
done
echo "REDO-ALL-WATER DONE $(date '+%F %T')" >> $LOG
