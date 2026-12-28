#!/usr/bin/env bash
# Download HydroBASINS lev12 + HydroRIVERS (Asia) in 16 parallel byte ranges each (the server is slow per
# connection), resuming each piece; waits out the nightly Wi-Fi outage. Checks the final size.
cd "$(dirname "$0")/../.."
UA="reservoir-intelligence/0.1 (research tool)"
N=16
piece(){ # url part start end
  local want=$(( $4 - $3 + 1 ))
  while [ "$(stat -c %s "$2" 2>/dev/null || echo 0)" -lt "$want" ]; do
    h=$(date +%H%M); if [ "$h" -ge 0150 ] && [ "$h" -lt 0300 ]; then sleep 300; continue; fi
    have=$(stat -c %s "$2" 2>/dev/null || echo 0)
    curl -sL --retry 5 -m 1800 -A "$UA" -r $(( $3 + have ))-$4 "$1" >> "$2" || sleep 20
  done; }
get(){ # url out size
  [ "$(stat -c %s "$2" 2>/dev/null || echo 0)" -eq "$3" ] && { echo "HAVE $2"; return; }
  rm -f "$2"; local step=$(( ($3 + N - 1) / N ))
  for i in $(seq 0 $((N-1))); do s=$(( i * step )); e=$(( s + step - 1 )); [ $e -ge $3 ] && e=$(( $3 - 1 ))
    piece "$1" "$2.part$i" $s $e & done; wait
  cat $(for i in $(seq 0 $((N-1))); do echo "$2.part$i"; done) > "$2" && rm -f "$2".part*
  echo "GOT $2 $(stat -c %s "$2") of $3"; }
get https://data.hydrosheds.org/file/HydroBASINS/standard/hybas_as_lev12_v1c.zip data/raw/hydrobasins12/hybas_as_lev12_v1c.zip 80155135 &
get https://data.hydrosheds.org/file/HydroRIVERS/HydroRIVERS_v10_as_shp.zip data/raw/hydrorivers/HydroRIVERS_v10_as_shp.zip 90510995 &
wait; echo HYDROSHEDS DONE
