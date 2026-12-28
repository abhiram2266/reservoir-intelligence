# Survey-free silt research scripts (working copies)

Experiments behind the paper (docs/paper/draft.md). The working copies run from the session scratchpad
(paths inside point there); these are the saved versions.

- waterline.py: water level from the shoreline (SRTM height of the first dry ring, steep banks), per Landsat scene, 1988-2026. Checkpoints per scene, pauses over the nightly Wi-Fi outage, `--retry-log` redoes failed scenes.
- era_silt.py: area-level curve per 10-year era; storage lost in the common level band, bootstrap range.
- silt_eval.py: gauge accuracy per level statistic + era silt per statistic + CWC survey rate beside it (validation only).
- ssc_sample.py / ssc_train.py: satellite mud-concentration test (negative result: under-reads monsoon loads).
- repeat_track.py: ICESat-2 repeat-track floor change (negative result).
