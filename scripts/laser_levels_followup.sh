#!/usr/bin/env bash
# Reservoirs with no gauge or altimeter get water levels from ICESat-2 laser heights x wet fraction
# (ris/laserlevels.py). Once the India ICESat-2 download and its laser steps are done (scripts/icesat2_india.sh
# ends with ICESAT2-INDIA DONE), re-run levels + storage for every reservoir that has laser data but still no
# storage curve, then the finishing steps, then commit and push. Pauses for the 2 AM Wi-Fi outage.
cd "$(dirname "$0")/.."
LOG=data/benchmark/laser_levels.log
say() { echo "$(date '+%F %T') $*" >> "$LOG"; }
quiet_hours() { h=$(date +%H%M); [ "$h" -ge 0145 ] && [ "$h" -lt 0300 ]; }
online() { curl -s -m 15 -o /dev/null https://github.com; }

one() {
  g=$1
  while quiet_hours || ! online; do sleep 300; done
  say "gdw-$g levels + storage"
  .venv/Scripts/python -u scripts/run_reservoir.py --gdw-id $g --steps levels storage >> "$LOG" 2>&1
  [ -f data/results/gdw-$g/curves.json ] || { say "LASER-LEVELS gdw-$g no curve"; return; }
  .venv/Scripts/python -u scripts/finish_all.py --ids $g --no-wait >> "$LOG" 2>&1
  [ -f data/results/gdw-$g/depth_info.json ] && say "LASER-LEVELS gdw-$g ok" || say "LASER-LEVELS gdw-$g curve but no depth map"
}

# Nizam Sagar was the test case: finish it now
one 343

until grep -q "ICESAT2-INDIA DONE" data/benchmark/icesat2_india.log 2>/dev/null; do sleep 600; done
ids=$(.venv/Scripts/python - <<'EOF'
import pathlib
for p in sorted(pathlib.Path("data/icesat2").glob("gdw-*.parquet")):
    if not (pathlib.Path("data/results") / p.stem / "curves.json").exists():
        print(p.stem.split("-")[1], end=" ")
EOF
)
say "reservoirs with laser data and no storage curve: $ids"
for g in $ids; do one $g; done
n=$(grep -c "LASER-LEVELS gdw-.* ok" "$LOG")
MSG="Laser water levels: $n reservoirs without a gauge now have storage curves"
for i in $(seq 1 72); do
  while quiet_hours || ! online; do sleep 300; done
  git add -A data/results data/benchmark >> "$LOG" 2>&1
  git commit -q -m "$MSG" >> "$LOG" 2>&1
  git push -q origin main >> "$LOG" 2>&1 && { say "pushed: $MSG"; break; }
  sleep 600
done
say "LASER-LEVELS DONE"
