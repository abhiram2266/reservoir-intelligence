# Status (low-usage mode, 2026-12-09)

Running unattended (logs in data/benchmark/ and data/):
- Re-runs A/B/C (rerun_a/b/c.log): rebuild zones with adaptive reach and laser datum.
- rerun_failed.sh: after A/B/C, redoes Bhakra + Jalaput water and Hirakud history, finisher, table.
- rerun_cut.sh: after that, re-runs Almatti with the zone cut at Hippargi barrage.
- finish_all.py (finish.log): depth map, laser checks, sediment, trust per reservoir.
- ICESat-2 downloads (icesat2_resume_1/2/3.log), laser checks run after each reservoir.

Open items when usage allows:
- Rihand: -32% vs 2003 survey after datum re-run; check after finisher.
- Linganamakki, Periyar, Idukki, Srisailam: check after zone rebuild.
- Almatti: official table implies very small area at low levels (42 vs 131 km2 at 508 m).
- Commit result data and rebuilt benchmark table when queues finish.
