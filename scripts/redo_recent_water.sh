#!/usr/bin/env bash
# One-off: re-measure the last 32 months of water on every reservoir with the dark-water test, one at a time,
# pausing over the nightly Wi-Fi outage. Log: data/benchmark/redo_water.log
cd "$(dirname "$0")/.."
LOG=data/benchmark/redo_water.log
IDS=$(.venv/Scripts/python -c "
import sys; sys.path.insert(0, '.')
from ris import store
print(' '.join(r[4:] for r in store.processed_ids() if r.startswith('gdw-') and r != 'gdw-351' and store.read_json(r, 'summary')))")
echo "== REDO-WATER $(date '+%F %T'): $(echo $IDS | wc -w) reservoirs" >> $LOG
for g in $IDS ; do
  h=$(date +%H%M); while [ "$h" -ge 0145 ] && [ "$h" -lt 0300 ] || ! curl -s -m 15 -o /dev/null https://github.com; do sleep 300; h=$(date +%H%M); done
  .venv/Scripts/python -u scripts/redo_recent_water.py $g 2>&1 | grep -v -i warn | grep -v "^REDO-WATER DONE" >> $LOG
done
echo "REDO-WATER DONE $(date '+%F %T')" >> $LOG
