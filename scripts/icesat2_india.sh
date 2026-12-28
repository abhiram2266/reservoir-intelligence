#!/usr/bin/env bash
# ICESat-2 laser heights for the other Indian reservoirs (>= 10 km2, not linked to official records), ~30 GB
# streamed, ~1% kept. Started with the user's OK on 2026-12-10.
# - WORKERS side-by-side downloads, each taking every n-th reservoir: the time goes to NASA Harmony's queue,
#   not the network, so parallel runs finish sooner without downloading anything extra
# - stops before the 2 AM Wi-Fi outage (01:45) and waits for the internet to come back (whenever that is);
#   the download script resumes per file from data/icesat2/<rid>.done.json
# - when every worker is done and the India run has finished, re-runs the laser steps (curve, datum,
#   deep-bed fix, bed check, sediment) for every reservoir that got laser data, then commits and pushes
cd "$(dirname "$0")/.."
LOG=data/benchmark/icesat2_india.log
WORKERS=3
say() { echo "$(date '+%F %T') $*" >> "$LOG"; }
online() { curl -s -m 15 -o /dev/null https://github.com; }
quiet_hours() { h=$(date +%H%M); [ "$h" -ge 0145 ] && [ "$h" -lt 0300 ]; }

worker() {
  k=$1; wlog=data/benchmark/icesat2_india_w$k.log
  while :; do
    while quiet_hours || ! online; do sleep 300; done
    say "worker $k: download pass"
    .venv/Scripts/python -u scripts/icesat2_download.py --india-min-km2 10 --worker $k --workers $WORKERS >> "$wlog" 2>&1 &
    pid=$!
    while kill -0 $pid 2>/dev/null; do
      if quiet_hours; then say "worker $k: stopping for the night"; taskkill //F //T //PID $(cat /proc/$pid/winpid 2>/dev/null) >/dev/null 2>&1; kill $pid 2>/dev/null; break; fi
      sleep 60
    done
    wait $pid; rc=$?
    quiet_hours && continue
    if [ $rc -eq 0 ] && online; then say "worker $k: complete"; return; fi
    say "worker $k: pass ended (rc=$rc); retrying in 10 min"; sleep 600
  done
}

say "ICESat-2 India download (re)starting with $WORKERS workers"
for k in $(seq 0 $((WORKERS - 1))); do worker $k & done
wait
cat data/benchmark/icesat2_india_w*.log | grep -E "^gdw-" >> "$LOG"
fails=$(cat data/benchmark/icesat2_india_w*.log | grep -c "FAILED"); say "ICESat-2 India download done ($fails failure lines in worker logs)"

# wait for the India run so the laser steps don't race the workers
done_both() { grep -q "INDIA WORKER DONE" data/benchmark/india_run_0.log && grep -q "INDIA WORKER DONE" data/benchmark/india_run_1.log; }
until done_both; do sleep 600; done
ids=$(.venv/Scripts/python - <<'EOF'
import pathlib
from ris import links
for p in sorted(pathlib.Path("data/icesat2").glob("gdw-*.parquet")):
    g = int(p.stem.split("-")[1])
    if g not in links.LINKS:
        print(g, end=" ")
EOF
)
say "laser steps for: $ids"
for g in $ids; do
  while quiet_hours || ! online; do sleep 300; done
  .venv/Scripts/python -u scripts/finish_all.py --ids $g --no-wait >> "$LOG" 2>&1
done
n=$(echo $ids | wc -w)
MSG="ICESat-2 laser checks for $n more Indian reservoirs"
for i in $(seq 1 72); do
  while quiet_hours || ! online; do sleep 300; done
  git add -A data/results data/benchmark data/icesat2 >> "$LOG" 2>&1
  git commit -q -m "$MSG" >> "$LOG" 2>&1
  git push -q origin main >> "$LOG" 2>&1 && { say "pushed: $MSG"; break; }
  sleep 600
done
say "ICESAT2-INDIA DONE"
