# Night log, 15-16 Dec 2026

## Morning summary (read this first)

**Silt (survey-free):** not working yet, but the reasons are now known and being fixed.
- The night's photos were mostly lost to the Wi-Fi cut plus a missing retry. Fixed: retries, outage pause, saving after every photo, 4x faster.
- Choosing the shoreline reading **without any gauge** (the one that rises most steadily with lake area) works: about 0.6-1.1 m from the gauge at Koyna and Bhakra.
- The satellite only sees the top part of the lake. The standard area-reduction method (Borland & Miller 1958), run in reverse, now turns that into a whole-lake number.
- **Main problem found:** shoreline points lying on SRTM's flat Feb-2000 water surface make the lake look like it *gains* space. Fix built (per-dam 2000 lake height, drop days with >5% of shoreline on it). Koyna and Bhakra are being re-measured with it now (~3 h more).
- **Hard limit:** the method needs the lake to rise well above where it stood in Feb 2000. Nizam Sagar rarely does, so it can't be measured this way. The Copernicus map doesn't help (same flat surfaces). Next idea: ICESat-2 laser points on dry lake bed.

**Leak:** no early warning from space so far.
- Radar, heat and greenness over the whole strip below the dam: no build-up before failure at any of the 4 failed dams.
- Cutting the strip into 150 m pieces: Mid Manair has one piece that got much wetter before its 2019 seepage (16x normal); Tiware and Mahim-Kelwa show nothing. The 7 healthy dams (still running) will show whether 16x is real or a fluke.

**Also done overnight:** paper first draft, India's dam register (6,628 dams), dam heights for 30 reservoirs, many bug fixes. Everything pushed (main + leak-detection).

## Timeline

Plain notes on what ran overnight and what came out. Newest at the bottom.

## Before midnight
- Paper first draft written (docs/paper/draft.md). Deep-part accuracy rerun: 5.4% typical error vs 19 CWC surveys (worst 29%).
- India's dam register (NRSD-2025, 6,628 dams) read and checked; dam heights filled for 30 analysed reservoirs. Rengali improved (-3.3% -> +0.4% vs survey); Idamalayar got worse (-2.7% -> +10.4%): register heights are from the deepest foundation, which can dig the modelled lake too deep.
- Leak test, radar + heat, on dams that failed: Tiware, Mahim-Kelwa, Gorakallu show **no change in the years before the failure**. The ground below the dam differs from the ground further away, but by the same amount every year.
- Fixes: leak scripts now find the lake side for any dam (map -> catalogue -> Sentinel-2 water) and survive a map-server outage; the silt test now saves photo by photo, pauses over the Wi-Fi cut and can retry failed photos.

## After midnight
- 00:45 **Found why greenness gave nothing:** 10 m and 20 m image pieces never lined up, so every dry-season photo was skipped (62 of 62 at Tiware). Fixed (all bands read onto one 20 m grid). Also: Tiware's lake drained after the 2019 breach, so the lake side now comes from photos *before* the event, plus a water index for small lakes.
- 00:55 **First real hint (Tiware, partial run):** toe vs control, dry season. Greenness -0.13 (2016) -> -0.04 (2017) -> -0.01 (2018); moisture -0.14 -> 0.00 -> 0.00. The ground below the dam gets greener and wetter each year towards the 2019 breach. Full run going.
- 01:04 **Mid Manair radar + heat (2019 seepage):** radar VH toe-minus-control -0.34 (2016) -> -0.56 -> -0.22 -> -0.03 (2019); heat coolest in 2019 (-0.5 K). Weak signs of a wetter toe before the event, unlike Tiware/Mahim-Kelwa/Gorakallu radar.
- 01:05 **Better method (learning from the flat results):** a leak is a local wet patch, and a median over the whole toe strip washes it out. The toe is now cut into ~150 m pieces along the dam, each tracked against its own past. In both scripts; runs after Wi-Fi returns.
- 01:10 **Healthy control dams** (needed for the false-alarm rate): 16 earthen dams, 15-45 m high, same 4 states, picked at random from the dam register. Finding their walls on the map.
- 04:35 **Wi-Fi back. The silt runs lost most of their photos.** They work newest to oldest. By 2 AM they had reached late 2020; every older photo (1988-2020), the part the decade comparison needs, failed in seconds during the outage (Bhakra: 385 failed, 99 measured). The key-fetching step also had no retry.
- 04:40 **Also found:** Landsat-7 photos after May 2003 have black stripes (a broken part on the satellite). They chop the lake into pieces; at Bhakra one photo read 7.9 km2 instead of ~90 km2 and a level 270 m off. These photos are now excluded.
- 04:45 **Fixes and restart:** key fetch retries, 4 photos at a time per dam (about 4x faster), 3 tries per photo, pause on outages. Retrying only the failed photos: Bhakra 219, Koyna 176. The other 3 dams get the same when their old runs end.
- 04:45 **Leak greenness, whole toe strip:** Tiware greener/wetter 2016-2018 but back down in the 2019 dry season before the July breach. Mid Manair moisture up slightly 2017->2019. Not convincing. Now running the 150 m piece version, and finding the 16 healthy control dams on the map again.
- 05:35 **Silt runs:** Bhakra 68 of 219 and Koyna 77 of 176 retried photos done, no errors. The other 3 dams (Gandhi Sagar, Nizam Sagar, Rengali) were still on the slow old code (one photo at a time, nothing saved until the end), so I restarted them on the fixed code. They do the oldest decade (1988-99) first, then the newest (2016-26), then the middle, so the decade comparison can run as early as possible.
- 05:35 **Leak, healthy dams:** 7 healthy earth dams from the register (wall on the map matches the register length within 2x), same test, 2016-2023. This gives the false-alarm rate. One failed when the map server didn't answer; dam walls are now fetched with retries and saved on disk.
- 06:00 **Leak, 150 m pieces:** Tiware (dam only 300 m, so 2 pieces) shows nothing. Mid Manair (22 km dam, 145 pieces) has one piece (no. 98) that became much wetter before the 2019 seepage: 16x its normal scene-to-scene spread. That could be a real leak, or one odd piece out of 145 (a canal, a new field). The healthy dams will tell which.
- 06:35 **Mahim-Kelwa whole strip:** flat, toe slightly wetter than control every year 2016-2021. Running the 150 m piece version now.
- 06:35 **Silt runs:** all 5 dams measuring with zero errors (Bhakra 123 of 219 retried, Koyna 142 of 176; the other 3 working through 1988-99 then 2016-26).
- 07:00 **Silt, first look (Bhakra and Koyna, photos so far):**
  - Picking the shoreline reading **without the gauge** (the one that rises most steadily with lake area) picks z_b20 at both dams, which is nearly the most accurate: about 1.1 m (Bhakra) and 0.6 m (Koyna) vs the gauge, on days above the Feb-2000 water line.
  - Below the Feb-2000 water line SRTM shows flat water, so levels stick there (expected; those days are dropped).
  - **Key lesson:** the satellite sees silt only in the band of levels seen in both decades, near the top of the lake. Only about 5% of all silt sits there, so the band loss (Bhakra ~0 +/- 50 MCM over 9 years) does not contradict the survey's 42.5 MCM a year.
  - **New idea, built:** invert the standard area-reduction method (Borland & Miller 1958): total silt = band loss / the band's expected share. The share comes from the lake's shape (satellite full area + dam height + design capacity from the register). No survey used.
  - **Result so far:** too noisy, because the 5% share multiplies errors by about 20. Bhakra -7 [-118, +128] MCM a year vs survey 42.5; Koyna -6 [-17, +6] vs survey 3.5.
  - **Next:** (1) use the project's careful water areas (water.csv) instead of the quick water test; (2) the 1988-99 photos (30-year gap = 3x bigger signal); (3) compare with the survey's *live* storage loss, the same part of the lake.
- 07:30 **Silt, better method (all photos at once):** area = normal area for that level + steady change per year + a fixed offset per satellite. Far more precise than comparing two decades (Koyna: +/-0.15 instead of +/-12 MCM a year).
  - Using the project's careful water areas (water.csv) makes level and area agree much better (Bhakra 0.88 -> 0.96).
  - Landsat-5 sees Bhakra's lake about 1.5 km2 bigger than Landsat-8 at the same level: a sensor difference that the per-satellite offset now absorbs.
  - **Problem still open:** at Bhakra (2008-2026) the lake looks slightly *bigger* at the same level each year (band "loss" -3 MCM a year, range -5 to -1). Silt can only make it smaller, so something drifts. Within Landsat-8 alone it is still there (-4), so it is not the sensor change. Koyna shows about zero within Landsat-8.
  - The gauge diagnostic (area vs gauge level) covers only 2018/2021-2026: too short to tell.
  - Waiting for the 1988-99 photos, being measured now; they give a 30-year baseline. Honest status: the survey-free silt number is **not yet** reliable.
- 07:40 **Koyna full record (1989-2026), careful areas:** level picked without gauge = z_b20, 0.57 m vs gauge (above the Feb-2000 line). Band 646-650 m: the lake looks slightly *bigger* at the same level, -0.23 MCM a year [-0.38, -0.09]; the decade comparison agrees (-4.9 MCM over 30 years). Wrong sign vs the survey (+3.5 MCM/yr loss for the whole lake).
- 07:50 **Cause found (mostly):** the further the days are above SRTM's flat Feb-2000 water level, the smaller the false gain. Bhakra: -2.0 (days >1 m above) -> -1.6 (>3 m) -> -1.1 (>5 m) -> -0.5 [-1.2, +0.1] (>8 m). Shoreline pixels lying on SRTM's flat water surface read the 2000 water level, not ground.
- 07:55 **Fix built:** every shoreline pixel where SRTM is perfectly flat (5x5 patch all one height) is ignored, so no days are thrown away. New readings z_nf_*. Works for any dam with no tuning. Testing on Koyna, then re-measuring Koyna and Bhakra with it.
- 08:10 **Silt fix, second try:** an "exactly flat" check missed SRTM's old water (it has +/-1-2 m noise). Now each dam's Feb-2000 lake height is found (Koyna 642 m), and each photo records what share of its shoreline sits on it (Koyna winter 2024: 6-17%). Days above 5% are dropped. Full re-measure of Koyna and Bhakra started with it (~3-4 h).
- 08:15 **Leak, whole strip, all 4 failed dams done:** none shows a build-up before the event (Gorakallu: toe drier than control every year, bouncing -0.04 to -0.23, no rise before July 2023). Waiting on the 150 m piece runs (Mahim-Kelwa, Gorakallu) and the 7 healthy dams.
- 08:40 **A real limit found (Nizam Sagar):** the shoreline method needs real ground, and SRTM has real ground only *above* where the lake stood in Feb 2000. Nizam Sagar usually sits at or below that height (SRTM flat at ~425-429 m), so the usable band is only ~1 m tall. Too thin to measure silt (-12 [-27, -3] MCM a year: meaningless).
  - **What would get past it:** a second elevation map made in a year when the lake was low (Copernicus DEM, from radar flights in 2011-2015; or ICESat-2 laser points on exposed lake bed, already used elsewhere in the project). Where one map shows water, the other may show ground. To try next.
- 08:40 All jobs running, no errors. The server is shared by ~12 jobs, so the Koyna/Bhakra re-measure needs ~4 more hours.
- 08:50 **Tried: Copernicus elevation map as a second map.** No help. Its flat lake surface sits at the same height as SRTM (Nizam Sagar 426, Koyna 641/642, Gandhi Sagar 386) or higher (Bhakra 504 vs 481). It likely reuses older water surfaces, so no extra ground. Remaining option below the 2000 waterline: ICESat-2 laser points on dry lake bed (2018 on).
- 09:00 **Leak, 150 m pieces:** Mahim-Kelwa (6 pieces) wettest piece 0.8x its normal spread = nothing. So far: Tiware 0.6x, Mahim-Kelwa 0.8x, Mid Manair 16x (piece 98 of 145). Only Mid Manair shows a wet spot, and it has by far the most pieces (more chances of a fluke). Healthy dams still running; they decide it.

## 2026-12-16 late morning: leak bug found and fixed
- Many dams are drawn on the map as a thin closed outline of the embankment (30-80 m wide), not as one line.
  The leak test then took the INSIDE of that outline as the "land below the dam", so it measured the dam top (or nothing).
- Affected: Mid Manair (the 16x wet piece is NOT real), Gorakallu, and healthy dams NTR, Tapaspally, Durgadhalla, Jambadahalla.
  Fine: Tiware, Mahim-Kelwa, Boggula, Bazarthathnur, Gandiramaram (drawn as lines).
- Fix: for an outline, split it at its two farthest corners and use the half facing away from the lake (downstream face);
  a ring that circles the lake keeps the whole outline. Old results moved to old_loop_bug/. All affected dams rerunning.
- Silt: the 1988-99 pass "crashes" were only the gauge printout (no gauge in those years); data was saved. Rengali's last
  pass crashed reading a mixed-width save file: fixed and restarted.

## 2026-12-16 afternoon: why the shoreline method fails, and a method that works
- **Shoreline method is blind to silt by design.** The level is read from SRTM (2000) heights along today's shoreline.
  Area inside a shoreline vs the SRTM height on it just reproduces SRTM's 2000 bed shape, whatever silt came later.
  So era/trend/EAR results only show drift (Koyna -3.9 MCM/yr vs survey +3.5 again, even with the flat-water fix).
- **Two-map test (Copernicus GLO-30 2011-15 minus SRTM 2000) failed:** water-flattening in GLO-30 and shore vegetation
  give metre-scale errors (Koyna -1.4 to -7.8 m, Bhakra almost no dry-in-both ground). Dropped (dem_diff.py kept).
- **NEW: ICESat-2 laser bed points minus SRTM (laser_silt.py).** Laser ground points on exposed bed, water points removed
  per pass, minus SRTM 2000, corrected by never-flooded land nearby. Bhakra: +1.7 m deposit [1.5, 4.5] over 24 yr on
  55 km2 of drawdown zone = 3.9 MCM/yr in the zone; whole lake ~22 MCM/yr [19, 56] (type I) or 48 (type II) vs CWC 42.5.
  Koyna: too few laser points on its narrow lake. Running on every lake with laser data + CWC survey (laser_batch.py).
- Leak: crop-safe scoring (month-matched, bare-field) + length-fair chance value. Mid Manair p=0.20, healthy
  Gandiramaram p=0.23: greenness cannot yet separate failed from healthy dams.
- Final shoreline-method numbers (all photos, flat-water filter): Bhakra -33.5 MCM/yr [-52, -11] vs survey +42.5;
  Koyna -3.9 [-6.5, -2.1] vs +3.5. Same size, opposite sign at both: a lead to test on Nizam Sagar, Gandhi Sagar,
  Rengali when their re-measures finish (not trusted from two lakes; a simple model says even silt should cancel).
- **Nizam Sagar shoreline result: -8.22 MCM/yr vs survey +8.20.** Three of three now same size, opposite sign
  (Bhakra -33.5/42.5, Koyna -3.9/3.5, Nizam -8.2/8.2). Checked: no survey data enters (areas = satellite water.csv,
  conversion uses design capacity + dam height); code sign is right (area at a fixed SRTM level truly grows).
  Working idea: the low-percentile shoreline level sits on the flats where silt piles fastest, so the read level
  sinks faster than the lake loses area -> silt shows up as an equal-size apparent gain. To prove: Gandhi Sagar and
  Rengali (held out), then more lakes. If the -1 factor only holds by fitting to surveys, say so.
- Laser method v2 (open-land correction) did not remove the small-lake +1-2 m bias; trying the lake's own top edge
  (flooded <=5 %) as the per-lake reference (laser_batch_rim.jsonl).
- **Laser method, full batch (165 lakes with laser data + CWC survey):** 87 measurable, 49 with silt clearly above noise.
  Zone silt rises with survey rates (Spearman 0.34, p=0.0015, n=87), whole-lake median ratio 0.99 (no overall bias),
  but only 17/64 (27 %) within 2x of the survey: worse than the plain yield baseline (39-44 %). Good on some big lakes
  (Bhakra 0.94, Hirakud 0.97, Ukai 1.42), wrong sign on others (gdw-6951, Almatti). Top-edge self-correction made it
  worse (14 negative). Per-lake SRTM error ~1 m limits it. Results in docs/paper/results/laser_silt_*.jsonl.
- Leak: healthy Tapaspally false alarm (p=0.02): its lake was filled by Kaleshwaram from ~2021. Added lake fullness per
  photo + fullness-adjusted score; all 12 cases rerunning.
- Held-out sign-flip test started: Hirakud (gdw-336), Pong (gdw-315); Gandhi Sagar, Rengali finishing.
- **Correction (17:55): the "opposite sign at 3 lakes" lead does NOT hold.** Loader bug: flat-water filtering ran before
  de-duplication, so the unchecked copy of a rejected day came back in. Fixed (one row per day, checked version first,
  then filter; strict = checked rows only). Clean data: Bhakra -50 [-80, -15] vs +42.5 (145 days); Koyna 80 days, no
  trend; Nizam Sagar 29 of 336 days (its shoreline mostly sits on SRTM's 2000 water). The Nizam -8.2 vs +8.2 match came
  from contaminated days. Not used in the deck.
- **Correction (18:10): survey filter bug.** "CWC survey" also matched the model text "median of 399 CWC surveys",
  so ~half the "surveyed" lakes were really the national-yield model. Fixed (kind == "observed"). Laser on REAL surveys:
  Spearman 0.54, p = 0.0001, n = 48; whole-lake 13/34 within 2x, median ratio 0.99. Laser (informative, n=18) 44 %
  within 2x vs national-yield model 50 % on the same lakes (45.5 %, 2.31x over 77). Blend gives no gain.
- 18:05 Laser: added rule 'built by 1999' (Almatti 2001 read -51.7 because SRTM 2000 predates filling). rho 0.54->0.63 (n=45), whole-lake 13/31 within 2x. Deck slides 6-7 published; user asked to leave deck to the end.
- 18:07 Laser + national yield, shrinkage weight learned LOO (laser_adjust.py variant B): all 45 lakes 62.2% within 2x vs 53.3% baseline; typical 1.70x vs 1.94x; Wilcoxon p=0.024 on 28 lakes. This is the 3rd combination tried (inverse-variance blend failed; bed-rise regression A gave 51.1%).
  PRE-REGISTERED CONFIRMATION: run laser_adjust.py UNCHANGED on laser_batch_nasadem.jsonl when it finishes. Success = B beats baseline in typical factor on the same lakes and Wilcoxon p < 0.05. Report whatever it shows.
- 18:09 Leak: added head-response score (toe moisture vs lake fullness; synthetic test: planted t=9.96, clean p=0.42). Reason: 'last year vs first two' cannot see first-filling leaks (Gorakallu 2016). Will score on v3 reruns.
- 18:30 Wi-Fi saturated (11.7 Mbit/s); PAUSED (resumable) redo_all_water + shoreline runs (Hirakud nf, Pong nf, Gandhi Sagar p3/bf, Rengali bf, Koyna p-runs) so the 12 leak reruns get bandwidth. RESTART them after the leak reruns finish.
- 18:41 NASADEM confirmation (pre-registered): rank 0.50 p=0.0005 n=44 (ranking CONFIRMED). Laser+national correction: Wilcoxon p=0.081 -> bar NOT met; same direction (18/29 better, 59.1% vs 54.5%), k stable 0.27-0.36. Claim only: laser ranks silting speed; volume correction is promising, unproven.
- 21:16 PRE-REGISTERED (before running): "learned deep-part" model, scripts/silt_research/silt_learn.py.
  Target log(CWC survey rate). Ridge regression, alpha picked inside each fold; leave-one-lake-out (own survey never used).
  Feature sets fixed now: SHAPE = log national-yield estimate, log capacity, log full area, dam height, log EAR shape M.
  LASER = SHAPE + bed rise (m/yr), log(laser whole-lake / national estimate) clipped, detected flag.
  Compared with national-yield baseline on the same lakes. Success = LASER beats baseline (typical factor) with
  paired Wilcoxon p < 0.05 on BOTH maps (SRTM v2 and NASADEM). Also report SHAPE alone (does the laser matter?).
- 21:17 Learned model: pre-registered bar MET on both maps, but SHAPE alone matches it -> laser adds nothing to volume. Shape-only on all 73 surveyed lakes: 65.8% vs 42.5% within 2x (p<0.0001). Candidate to replace the national-yield fallback in the product for ALL reservoirs.
- 21:21 Fixed EXPLORE/CONFIRM split by lake (seed 2026, 30% confirm): docs/paper/results/silt_split.csv. CONFIRM untouched until one model is chosen.
- 21:23 Explore (279 lakes, 5x10 CV), 7 variants tried: national 38.4%/2.68x; capacity 53.8%; +catchment 53.4%; +age,year,C/I 55.2%; +state 59.9%/1.75x; boosted trees 54.8%; avg 60.2%. CHOSEN before opening CONFIRM: M4 ridge (log capacity, log catchment, log age, year built, capacity/catchment, state). Success bar on CONFIRM: beats national average in typical factor, paired Wilcoxon p<0.05.
- 21:23 CONFIRM (one run): M4 63.3% vs national 36.7% within 2x; 1.63x vs 2.58x; 83/120 better; p=4.8e-7. CONFIRMED.
- 21:31 Round 2 (EXPLORE only; CONFIRM already used once for M4): matched 226/399 lakes to NRSD register (name+state+year+-3+storage x3). Plain median % error: M4 49%; +lat/lon 49%; +height/type 48%; trees on location residual 47% -> no real gain. Trying WorldClim 2.1 annual rainfall (7.3 MB, data/raw/worldclim_10m_prec).
- 21:37 WorldClim 2.1 annual rainfall at dam (226 lakes, 305-5124 mm): M4+rain 49%, +lat/lon+rain 49% -> NO gain. Conclusion: M4 (size, catchment, age, state) stays; ~45-49% median error is the limit with free register/climate data. Remaining error: upstream trapping, soil/land use, survey error (cannot measure: 1 gross survey per lake in compendium). CONFIRM not reused.

## 2026-12-17 00:00-01:10 - map errors on every dam (user report: Mettur outline, Idukki catchment, dark photo box)
- Audit script scripts/audit/map_audit.py over 221 dams: only 3 clean. Lake outside its catchment 8 (Idukki 46% inside,
  Tandula, Srisailam, North Koel...), river line missing 145, inlet dots ~6 km off the lake (median), catchment vs
  catalogue off >2x on 7, outline area mismatch 6, nothing drawn on 3.
- Causes: catchment from one outlet basin (lakes held by several dams / two valleys cut in two); inlets searched
  outside the lake's bounding box, not its edge; rivers needed GloFAS cells; photos were live Earth Engine tiles
  (some fail -> dark squares); change patches lost the thin shoreline strip (1.6 of 6 km2 shown at Idukki).
- Earth Engine not answering at all (even login). Moved to: HydroSHEDS files (local), Planetary Computer.
- Fixes coded (ris/hydro_local.py, ris/pc.py, scene/monitor/api/web). Overnight chain scripts/audit/night_chain.sh.
- Leak v3 interim (9 of 12): failed flagged 1/3 (mid_manair head_p 0.046); healthy false alarms 2/6
  (boggula head_p 0.009; tapaspally bare_p 0.000, month_p 0.034). Not separating yet. 3 still running.

## 2026-12-18 - GAP 1 (dead-storage silt) feasibility test: live-zone silt from satellites - NOT YET GOOD ENOUGH
- Faculty decision: topic = sediment only (leak dropped). Rules saved in memory (one gap at a time, plan first,
  cite tools, no copying, locked tests, sonar truth only).
- 266 CWC surveys give gross+live -> dead-zone silt: median 34% of silt sits below MDDL; dead zone 48% lost.
- Laser dry-bed points below MDDL: 2,108 on only 20 dams. Old (1988-99) levels: only 6 dams.
- Test: live silt = original live (survey table) - today's live (satellite curve 2017-26, MDDL->FRL).
  MDDL from CEA, else level where CWC weekly live storage reaches zero (checked on 24 CEA dams: median |err| 0.6 m;
  some 4-9 m, Srisailam 22 m; two CEA MDDL values are impossible typos). scripts/gap1/live_test.py
- Result, 55 dams: no bias (satellite 0.21 vs survey 0.25 %/yr) but typical error 0.11 pp/yr; a leave-one-out
  "national average" guess does as well (0.091); ranks only rho 0.24 (p 0.07); our 5-95% range holds the
  survey value for only 22% of dams. GO/NO-GO: NO-GO as is. Signal (~10% of live over decades) ~ noise (~5%).

## 2026-12-18 GAP 1 PRE-REGISTRATION (written before the CONFIRM run)
- Truth: CWC compendium 2024, hydrographic only (App. II/IV), dead silt = gross loss - live loss; 296 surveys,
  split by lake: CONFIRM 87 (lakes locked for the earlier gross model stay locked) / EXPLORE 209.
- Satellite live-zone silt does NOT help dead-zone prediction even if perfect (value_of_live.py) -> dropped.
- Model chosen on EXPLORE (dead_select.py): HistGradientBoosting, absolute loss on log(fraction of dead zone
  filled), monotone in age; features: age, dead0, dead0/gross0, catchment, gross0, gross0/catchment, year built
  (all from the dam register; no survey of the dam itself). EXPLORE CV median error 27.3%.
- Error range: 5-95% quantiles of EXPLORE out-of-fold log(pred/true) applied to each CONFIRM prediction.
- CONFIRM run once (dead_confirm.py). Pass bar: beats "same fraction for every dam" (baseline A) with Wilcoxon
  p < 0.05, and the 90% range holds the truth for 80-95% of CONFIRM lakes.
- CONFIRM RESULT (run once, 87 locked lakes): ours median error 29.7% (within 25%: 42.5%, within 50%: 71.3%) vs
  same-fraction baseline 41.4%; better on 59/87, Wilcoxon p = 0.0012. 90% range holds truth for 87% (bar 80-95%:
  MET) but is wide (x0.20 to x1.84). Total over 87 lakes +22%. PRE-REGISTERED BAR: MET.

## 2026-12-18 night — Gap 1b (user: "a model that gives the sediment"), all on EXPLORE unless stated
- Total-silt model with catchment physics (HydroATLAS lev-12 upstream attributes, GDW/NRSD matching 318/445 lakes,
  Brune trap share, upstream-dam shield by year): no gain (48% vs 48%). HydroATLAS soil erosion has no link to Indian
  silting speed (Spearman 0.03); capacity/inflow does (-0.32) but is already implied by capacity/catchment.
- Neighbour residual correction (k nearest surveyed dams): worse (49 -> 51%). Extra rows, monotone constraints,
  ridge blends: 48-51%. Conclusion: ~45-50% is the limit for total silt from free data (earlier M4 locked: 45%).
- Dead + live parts summed: 43% vs direct 43%; the LIVE part is the hard one (55%), dead 26%.
- Satellite live-zone measurement vs the dam's gauge table in the seen band (band_test.py): rank rho 0.66 where the
  table is the original design (n=24); |error| ~2 pp of capacity where the band covers >=90% of the live zone (n=8),
  5-8 pp elsewhere. Root cause found: the operators' level-storage tables are internally inconsistent (implied area
  non-monotone in level), and silt sits low in the zone the satellite does not see. EAR extension amplified noise
  (worse). Era differencing (2002-11 DAHITI vs 2016-26 gauge): altimetry datum offsets dominate (Hirakud negative): NO-GO.
- Hybrid (satellite live on quality-passing dams + model dead) vs model alone, leave-one-lake-out: 43% vs 54% median
  on 25 clean dams, better on 15/25, Wilcoxon p=0.21: not proven.
- Dead model + capacity/inflow: 27.3 -> 25.6-27.2% depending on inflow source: within CV noise, not adopted.
- Lake muddiness / full-area shrink clues: no link (rho 0.04). CWC sediment year books: site refuses automated
  access (401) - not bypassed. Global sediment station set (Zenodo 21896563): Indian records are sparse grab samples.

### PRE-REGISTRATION (written before looking at CONFIRM by group), 2026-12-18 ~23:45
Claim: the dead-zone model's own predicted fill fraction tells when it is reliable (found on EXPLORE: pred >= 0.70:
median error ~20%; pred < 0.50: ~40%). Test on the already-made locked CONFIRM predictions (gap1_dead_confirm.csv,
no refit): success = median error for pred >= 0.70 is below 25% AND lower than for pred < 0.70 (Mann-Whitney p<0.05).
- RESULT (run once): CONFIRM pred >= 0.70: n=17, median error 12.4%, 71% within 25%; pred < 0.70: n=70, 34.2%.
  Mann-Whitney p=0.0023. Bar MET. (by tier: <0.5 33%, 0.5-0.7 35%, 0.7-0.85 10%, >=0.85 9%)
- Standard-practice baseline (national yield x EAR dead share, type picked on EXPLORE) on CONFIRM: 56.7% median vs
  ours 29.7%; within 50% 48% vs 71%; ours better 51/87 but Wilcoxon p=0.35 (our tail: over-prediction where dead
  silt ~0). EAR with the survey's own total: 27.5%. Conformal/quantile ranges: no narrower than tier ranges (x8).

## 2026-12-19 ~10:30 Silt PLACEMENT on the map (learned from laser bed rise) - PRE-REGISTRATION
Truth: ICESat-2 (2018-26) minus SRTM (2000) bed rise, 1 km cells, 71 lakes built before 2000 (scripts/silt_map/).
Split by lake, seed 2026: 50 EXPLORE / 21 CONFIRM (data/benchmark/silt_map/lake_split.csv).
Chosen on EXPLORE (leave-one-lake-out): HGB on within-lake ranks of occ, relh, depth0, d_inlet, d_dam, d_any_inlet,
USBR-EAR shape, along-lake position; NO slope (slope carries SRTM error). EXPLORE: median per-lake Spearman +0.243 vs
EAR +0.123; better in 35/50; Wilcoxon p = 0.002.
PASS RULE on CONFIRM (scored once, trained on EXPLORE only): median per-lake rho above EAR's AND better than EAR
in more than half the lakes AND Wilcoxon p < 0.05. Otherwise: keep EAR placement, report as NOT MET.
RESULT (CONFIRM, once): learned +0.200 vs EAR +0.159 median rho; better in 11/21; Wilcoxon p = 0.946 -> NOT MET.
The learned placement is not proven better than the USBR curves on locked lakes. Laser truth is noisy (per-lake rho
only ~0.1-0.2 for any method): the measurable placement signal in the exposed band is weak.
SECOND LOOK (post-hoc, labelled as such): curve-free learned placement (no EAR clue, no slope): EXPLORE +0.213 vs EAR
+0.123 (31/50 better, p = 0.007); CONFIRM +0.206 vs +0.159, better 10/21, p = 0.71, median paired diff -0.005
(90 % CI -0.10..+0.14). Conclusion: as good as the USBR curves, not better. Used in the app because the user asked
for our own method; claimed only as "no worse than the standard curves, learned from measured bed rise".
THIRD LOOK (post-hoc): found relh (laser height) is circular with the target (deposit = laser - SRTM) and depth0 used
the laser-fixed depth map; both removed / switched to depth_base. Any-dam clues only (occ, depth0, along, d_inlet,
d_dam, d_any_inlet): EXPLORE +0.188 vs EAR +0.123 (31/50, p = 0.043); CONFIRM +0.151 vs +0.159, better 9/21, p = 0.25,
median diff -0.03 (90 % CI -0.31..+0.10). FINAL: learned placement = as good as USBR curves, NOT better; placement of
silt ACROSS the lake is weakly measurable with free data (per-lake rho ~0.15 for any method). Vertical split (dead vs
live) comes from the locked-tested dead model instead (29.7 % / 12.4 % tier).
