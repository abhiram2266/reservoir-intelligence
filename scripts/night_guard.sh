#!/usr/bin/env bash
# Wi-Fi goes off at 02:00. At 01:50: stop the analysis workers, commit everything locally and push.
# Then wait for the internet to return, push again and restart the India workers (they skip finished
# reservoirs and retry incomplete ones, so nothing is lost but the reservoir that was mid-run).
cd "$(dirname "$0")/.."
LOG=data/benchmark/night_guard.log
say() { echo "$(date '+%F %T') $*" >> "$LOG"; }

now=$(date +%s); target=$(date -d "01:50" +%s)
[ "$target" -le "$now" ] && target=$(date -d "tomorrow 01:50" +%s)
say "waiting until $(date -d @$target '+%F %T')"
sleep $((target - now))

say "stopping workers"
powershell -NoProfile -Command 'Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.Name -eq "python.exe" -and $_.CommandLine -match "run_india.py|benchmark.py|finish_all.py|icesat2_download.py" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }'
sleep 5
git add -A data/results data/benchmark data/icesat2 data/official >> "$LOG" 2>&1
git commit -q -m "Night save before Wi-Fi outage" >> "$LOG" 2>&1
git push -q origin main >> "$LOG" 2>&1 && say "pushed" || say "push failed (committed locally; will push when online)"

sleep 900
until curl -s -m 15 -o /dev/null https://github.com; do sleep 120; done
say "internet back"
git push -q origin main >> "$LOG" 2>&1 && say "pushed after outage"
for w in 0 1; do
  nohup .venv/Scripts/python -u scripts/run_india.py --min-km2 10 --worker $w --workers 2 >> data/benchmark/india_worker_$w.out 2>&1 &
done
say "workers restarted"
