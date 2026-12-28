#!/usr/bin/env bash
# Start every RIS background job that is not already running. Safe to run any time: each job resumes
# where it stopped. Windows runs this at log-on (scheduled task "RIS resume") so a reboot loses nothing.
cd "$(dirname "$0")/.."
LOG=data/benchmark/resume.log
say() { echo "$(date '+%F %T') $*" >> "$LOG"; }
running() {   # is a process with this text in its command line alive? (Windows-wide, not just this shell)
  powershell -NoProfile -Command "if (Get-CimInstance Win32_Process | Where-Object { \$_.ProcessId -ne \$PID -and \$_.CommandLine -match '$1' }) { exit 0 } else { exit 1 }"
}
[ "$1" = "--now" ] || sleep 60                                   # let the network and disk settle after log-on
say "resume check"
if ! running 'icesat2_india.sh'; then
  grep -q "ICESAT2-INDIA DONE" data/benchmark/icesat2_india.log 2>/dev/null || { nohup bash scripts/icesat2_india.sh >> data/benchmark/icesat2_india_sh.out 2>&1 & say "started ICESat-2 download"; }
fi
for w in 0 1; do
  if ! running "run_india.py .*--worker $w"; then
    nohup .venv/Scripts/python -u scripts/run_india.py --min-km2 10 --worker $w --workers 2 >> data/benchmark/india_worker_$w.out 2>&1 &
    say "started India worker $w"
  fi
done
if ! running 'laser_levels_followup.sh'; then
  grep -q "LASER-LEVELS DONE" data/benchmark/laser_levels.log 2>/dev/null || { nohup bash scripts/laser_levels_followup.sh >> data/benchmark/laser_levels_sh.out 2>&1 & say "started laser levels"; }
fi
if ! running 'night_guard.sh'; then nohup bash scripts/night_guard.sh >> data/benchmark/night_guard_sh.out 2>&1 & say "armed night guard"; fi
if ! running '-m server 8600'; then
  powershell -NoProfile -Command "Start-Process -FilePath '$(cygpath -w "$PWD/.venv/Scripts/python.exe")' -ArgumentList '-m','server','8600' -WorkingDirectory '$(cygpath -w "$PWD")' -WindowStyle Hidden"
  say "started web server"
fi
say "resume check done"
