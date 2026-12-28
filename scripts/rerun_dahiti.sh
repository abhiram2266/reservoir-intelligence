#!/usr/bin/env bash
# One-off: re-run reservoirs whose DAHITI water levels were missed by the 'date' -> 'datetime' change.
# For each: levels + storage, then the finishing steps (depth map, laser checks, sediment, trust), forced so
# the new levels flow through. Serial, to stay light next to the India workers.
cd "$(dirname "$0")/.."
LOG=data/benchmark/dahiti_fix.log
for g in 1666 1705 1753 1788 1798 1801 1804 1813 1822 1852 1866 1886 1895 1913 1928 1931 323 325 326 327 330 331 336 337 339 340 345 351 352 355 356 7434 7669 ; do
  h=$(date +%H%M); while [ "$h" -ge 0145 ] && [ "$h" -lt 0300 ] || ! curl -s -m 15 -o /dev/null https://github.com; do sleep 300; h=$(date +%H%M); done
  echo "== gdw-$g $(date '+%F %T')" >> $LOG
  .venv/Scripts/python -u scripts/run_reservoir.py --gdw-id $g --steps levels storage >> $LOG 2>&1
  .venv/Scripts/python -u scripts/finish_all.py --ids $g --force --no-wait >> $LOG 2>&1
  [ -f data/results/gdw-$g/depth_info.json ] && echo "DAHITI-FIX gdw-$g ok" >> $LOG || echo "DAHITI-FIX gdw-$g still incomplete" >> $LOG
done
echo "DAHITI-FIX DONE $(date '+%F %T')" >> $LOG
