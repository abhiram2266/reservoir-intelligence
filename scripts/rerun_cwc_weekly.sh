#!/usr/bin/env bash
# One-off: re-run reservoirs that gain measured dam-gauge levels from the CWC weekly bulletins
# (ris/cwcweekly.py) and so far had only terrain / laser levels (deep part "not measured").
# For each: levels + storage, then the finishing steps (depth map, sediment, trust), forced. Serial.
cd "$(dirname "$0")/.."
LOG=data/benchmark/cwc_weekly_rerun.log
IDS=$(.venv/Scripts/python -c "
import sys; sys.path.insert(0, '.')
from ris import store, catalog, cwcweekly
for r in store.processed_ids():
    if not r.startswith('gdw-') or 'CWC weekly bulletin' in ((store.read_json(r, 'levels_info') or {}).get('sources') or {}):
        continue
    if (store.read_json(r, 'levels_info') or {}).get('terrain_only') and cwcweekly.match(catalog.get_reservoir(int(r[4:]))):
        print(r[4:])
")
echo "== CWC-WEEKLY RERUN $(date '+%F %T'): $(echo $IDS | wc -w) reservoirs: $IDS" >> $LOG
for g in $IDS ; do
  h=$(date +%H%M); while [ "$h" -ge 0145 ] && [ "$h" -lt 0300 ] || ! curl -s -m 15 -o /dev/null https://github.com; do sleep 300; h=$(date +%H%M); done
  echo "== gdw-$g $(date '+%F %T')" >> $LOG
  .venv/Scripts/python -u scripts/run_reservoir.py --gdw-id $g --steps levels storage >> $LOG 2>&1
  .venv/Scripts/python -u scripts/finish_all.py --ids $g --force --no-wait >> $LOG 2>&1
  t=$(.venv/Scripts/python -c "import sys,json; print(json.load(open('data/results/gdw-$g/levels_info.json')).get('terrain_only'))")
  echo "CWC-WEEKLY gdw-$g terrain_only=$t" >> $LOG
done
echo "CWC-WEEKLY RERUN DONE $(date '+%F %T')" >> $LOG
