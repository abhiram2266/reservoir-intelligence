#!/usr/bin/env bash
# Runs unattended after the current downloads and does the follow-up work itself:
#  A. OSM water bodies: wait for the download to end, re-fetch any tile that failed, build the dam labels,
#     restart the server (the catalogue caches names), commit and push web/geo/dam_labels.json.
#  B. India run: keep it going until both workers report done - each night at 01:50 stop, commit, push,
#     and after the Wi-Fi is back restart the workers if nothing else has; then a final pass for anything
#     incomplete, commit and push all results, and write a summary.
# Never starts the ~30 GB ICESat-2 download (the user wants to decide that later).
# Log: data/benchmark/after_downloads.log
cd "$(dirname "$0")/.."
LOG=data/benchmark/after_downloads.log
PY=.venv/Scripts/python
say() { echo "$(date '+%F %T') $*" >> "$LOG"; }
running() { powershell -NoProfile -Command "@(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -match '$1' }).Count" | tr -d '\r'; }
online() { curl -s -m 15 -o /dev/null https://github.com; }
push() {   # commit what is given, then push; retry until online
  git add -A "$@" >> "$LOG" 2>&1
  git commit -q -m "$MSG" >> "$LOG" 2>&1 || say "nothing new to commit"
  for i in $(seq 1 72); do git push -q origin main >> "$LOG" 2>&1 && { say "pushed: $MSG"; return; }; sleep 600; done
  say "push still failing after 12 h (committed locally)"
}
restart_server() {
  powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -match '-m server 8600' } | ForEach-Object { Stop-Process -Id \$_.ProcessId -Force -ErrorAction SilentlyContinue }; Start-Sleep 2; Start-Process -WindowStyle Hidden -FilePath .venv\\Scripts\\python.exe -ArgumentList '-m','server','8600' -WorkingDirectory (Get-Location) -RedirectStandardOutput data\\benchmark\\server.log -RedirectStandardError data\\benchmark\\server.err.log"
  sleep 8
  curl -s -m 20 -o /dev/null http://127.0.0.1:8600/api/benchmark && say "server restarted" || say "server did not answer after restart"
}
missing_tiles() {
  (cd scripts && ../$PY -c "
import numpy as np; from pathlib import Path
from fetch_osm_villages import B0,B1,L0,L1,STEP,touches_india
out=Path('../data/raw/osm/waters'); m=0
for s in np.arange(B0,B1,STEP):
  for w in np.arange(L0,L1,STEP):
    s_,w_=round(float(s),1),round(float(w),1)
    if touches_india(s_,w_,s_+STEP,w_+STEP) and not (out/f'{s_}_{w_}.json').exists(): m+=1
print(m)" | tr -d '\r')
}
in_night() { h=$(date +%H%M); [ "$h" -ge 0150 ] && [ "$h" -lt 0300 ]; }

say "started"

# ---------------------------------------------------------------- A. water bodies -> dam labels
while [ "$(running "fetch_osm_waters|build_dam_labels")" != "0" ]; do sleep 60; done
sleep 45; while [ "$(running "fetch_osm_waters|build_dam_labels")" != "0" ]; do sleep 60; done
for round in 1 2 3 4 5 6; do
  m=$(missing_tiles); say "water tiles missing: $m"
  [ "$m" = "0" ] && break
  until online && ! in_night; do sleep 300; done
  (cd scripts && ../$PY fetch_osm_waters.py >> ../data/benchmark/waters.log 2>&1)
done
say "building dam labels"
$PY scripts/build_dam_labels.py >> "$LOG" 2>&1 && {
  restart_server
  MSG="Map: names for unnamed dams from the OSM reservoir they sit on, or the nearest village"; push web/geo/dam_labels.json data/benchmark/after_downloads.log
} || say "build_dam_labels failed - see above"

# ---------------------------------------------------------------- B. India run until both workers are done
done_both() { grep -q "INDIA WORKER DONE" data/benchmark/india_run_0.log && grep -q "INDIA WORKER DONE" data/benchmark/india_run_1.log; }
start_workers() {
  for w in 0 1; do nohup $PY -u scripts/run_india.py --min-km2 10 --worker $w --workers 2 >> data/benchmark/india_worker_$w.out 2>&1 & done
  say "workers started"
}
saved_tonight=""
until done_both; do
  today=$(date +%F)
  if in_night && [ "$saved_tonight" != "$today" ]; then
    say "night: stopping workers and saving"
    powershell -NoProfile -Command 'Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "python.exe" -and $_.CommandLine -match "run_india.py|benchmark.py|finish_all.py" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }'
    MSG="Night save before Wi-Fi outage"; git add -A data/results data/benchmark data/icesat2 data/official >> "$LOG" 2>&1
    git commit -q -m "$MSG" >> "$LOG" 2>&1
    git push -q origin main >> "$LOG" 2>&1 && say "pushed before outage" || say "push failed (will retry)"
    saved_tonight=$today
  fi
  # outside the night window: if no worker is running (killed by a guard, a crash or a reboot), start them -
  # but only 20 minutes after the internet is back, so the night guard's own restart goes first
  if ! in_night && [ "$(running 'run_india.py')" = "0" ] && ! done_both; then
    if online; then sleep 1200; [ "$(running 'run_india.py')" = "0" ] && start_workers; fi
  fi
  sleep 600
done

say "India run: both workers done"
ok=$(cat data/benchmark/india_run_*.log | grep -c "^INDIA \[.*\] gdw-[0-9]* ok")
bad=$(cat data/benchmark/india_run_*.log | grep "^INDIA \[" | grep INCOMPLETE | grep -o "gdw-[0-9]*" | sort -u | tr '\n' ' ')
an=$(curl -s -m 20 http://127.0.0.1:8600/api/india/dams | $PY -c "import json,sys; print(json.load(sys.stdin)['summary']['analysed'])" 2>/dev/null)
say "summary: $ok reservoirs finished ok in this run; analysed in total: ${an:-?}; still incomplete: ${bad:-none}"
restart_server
MSG="India run complete: ${an:-?} reservoirs analysed"; push data/results data/benchmark data/icesat2 data/official
say "all done"
