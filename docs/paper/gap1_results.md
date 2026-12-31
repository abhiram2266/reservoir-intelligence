# Gap 1 — Silt below the lowest usable level (dead zone), and total silt, without a boat

Written 2026-12-19, end of the overnight Gap 1 session. Truth everywhere = CWC hydrographic (sonar/echo-sounder)
surveys from the CWC Compendium 2024 Vol I (Appendices I-IV). Satellite (SRS) surveys are never used as truth.
Every model was chosen on EXPLORE lakes only; locked CONFIRM lakes were opened once per pre-registered claim.

## 1. What we can deliver now (tested numbers)

| Output (no boat, free data) | Typical error | Within 25% | How it was tested |
|---|---|---|---|
| Silt in the dead zone (below MDDL) | **29.7%** (baseline 41.4%) | 42.5% | locked, 87 lakes, Wilcoxon p = 0.0012 |
| … when the model says the dead zone is ≥ 70% full | **12.4%** | 71% | pre-registered rule, locked, 17 lakes, p = 0.0023 |
| … when it says < 70% full | 34.2% | — | same run, 70 lakes |
| Total silt (whole lake) | about **45-48%** (national average 82%) | ~28% | earlier locked test (M4, 120 lakes, p = 4.8e-7); tonight's tree model 48% by cross-validation |
| Remaining dead-zone capacity (locked, 87 lakes) | **15.1 points** of original dead capacity (baseline 27.4) | within 10 pts: 33% (baseline 18%); within 20 pts: 66% (38%) | same locked run |
| Total silt as share of capacity | about **7-8 percentage points** of capacity | — | cross-validation, 321 lakes |

The app now uses these models for every unsurveyed reservoir (93 refreshed), with a 90% range taken from the
models' tested errors, and shows the dead-zone part with its reliability level.


## 1b. Against standard engineering practice (scripts/gap1/ear_baseline.py; nothing tuned on CONFIRM)
Standard practice for dead-zone silt = national median yield x catchment x age, spread by depth with the
Empirical Area-Reduction curves (type chosen on EXPLORE). Locked CONFIRM, 87 lakes:

| Method | Median error | Within 25% | Within 50% | 90th pct error |
|---|---|---|---|---|
| Ours (no survey) | **29.7%** | 42.5% | **71.3%** | 341% |
| Standard practice (no survey) | 56.7% | 40.2% | 48.3% | 165% |
| Area-reduction given the sonar survey's own total (not possible without a boat) | 27.5% | — | — | — |

Ours is better on 51/87 lakes, but the paired Wilcoxon test is NOT significant (p = 0.35): ours over-predicts a few
lakes whose dead zone holds almost no silt. Honest claim: without any survey our model is about as good as the
classic method that is handed the sonar total, and better than standard practice in typical cases; not proven
better overall. Weak spot to fix next: dead zones that stay nearly empty (likely flushing/sluicing or outlet
position).

Close prior work (must cite): Chaudhuri (2006, empirical sediment distribution, 57 USA/India reservoirs);
ANN storage-loss model on 220 Indian reservoirs (Water 2022, 14:3098); Indian data-driven rate models
(Natl Acad Sci Lett 2026); Vegad et al. 2026 WRR (live storage reconstruction, India).

## 2. What was tried tonight and did NOT help (all on EXPLORE lakes)

| Idea | Result | Why it failed |
|---|---|---|
| Catchment physics: HydroATLAS soil erosion, slope, rain, forest, cropland, runoff (Linke et al. 2019) | 48% → 48% | Global erosion maps show no link to Indian silting speed (Spearman 0.03) |
| Brune trap share (capacity / yearly inflow), upstream dams that catch mud first (GDW v1.0, by build year) | no gain for total; dead 27 → 26% (inside noise) | already implied by capacity / catchment |
| Neighbour correction (errors of nearby surveyed dams) | 49 → 51% (worse) | silting speed is not shared between neighbours |
| State / river basin as regional factors, extra training rows, physics constraints, ridge blends | 48-54% | plateau |
| Satellite live-zone measurement vs gauge table (seen band only) | ~2 pp of capacity where ≥ 90% of the zone is seen (8 dams); 5-8 pp elsewhere | operators' level-storage tables are internally inconsistent; silt sits low where the satellite cannot see |
| Extending the seen band with the area-reduction curves (Borland & Miller 1958) | worse | dividing a noisy band by a small share magnifies noise |
| Satellite vs itself over time (2002-11 altimetry levels vs 2016-26 gauges) | NO-GO | 0.2 m datum offsets between altimetry missions = more than the silt on big lakes |
| Hybrid: satellite live + model dead, vs model alone | 43% vs 54% on 25 clean dams, better on 15/25, p = 0.21 | not proven |
| Learned combiner of model + satellite | 61% vs model 57% | satellite reading adds no information yet |
| Lake muddiness (NDTI), full-lake area shrinking since the 1990s | no link (rho 0.04) | — |
| Measured river sediment loads | not available | CWC site refuses automated access (not bypassed); global station set has only grab samples for India |
| Measuring the dead zone from drought photos | 1 of 26 dams ever seen below MDDL since 2015 | dams are run to stay above MDDL; Indian water is too muddy to see the bed |

## 3. Why total silt cannot get much better with free data (the error budget)

Silt = original capacity − today's capacity: a small difference of two large numbers. A lake that has lost 8%
with a 3% error in either capacity already carries ~35% error in its silt. Three findings support this:
1. The model's error in capacity terms is only 7-8 points, but most lakes have lost only 8-15%.
2. The satellite's capacity error (~5 points) is similar, and the gauge tables it is compared with are themselves
   inconsistent.
3. The dead zone is easier (30%, and 12% in the reliable tier) because it fills up and stops: old, nearly full
   dead zones leave little to guess.

## 4. Honest claims for the paper

- Claim: a survey-free model of dead-zone silt for Indian reservoirs, tested on locked sonar surveys (29.7% vs 41.4%),
  with a self-identifying reliable tier (12.4%, p = 0.002). No paper found that estimates the dead-zone part
  separately against sonar surveys (searched; still to be re-checked in Scopus before claiming "first").
- Claim: total silt model beats the national-average method used in practice (45% vs 82%, p = 4.8e-7).
- Not claimed: replacing the boat for total silt at high accuracy. The error budget above explains why.
- Useful practical framing: the model tells which reservoirs are likely silting fastest and which dead zones are
  nearly full, so boat surveys can be sent where they matter.

## 5. Tools and data cited (not ours)
HydroBASINS / HydroRIVERS / HydroATLAS (Lehner & Grill 2013; Linke et al. 2019), Global Dam Watch v1.0,
NRSD-2025 (CWC/NDSA), CWC Compendium 2024, Planetary Computer Sentinel-2 / Landsat, DAHITI, Brune (1953) trap
efficiency, Borland & Miller (1958) / Strand & Pemberton (1982) area-reduction curves, scikit-learn.

## 6. Files
scripts/gap1/*.py (each experiment), data/benchmark/gap1_*.csv (results), data/models/silt_models.joblib (product
models), ris/siltmodel.py (used by the app), docs/paper/night_log.md (time-stamped log with pre-registrations).

## Where the silt sits on the map (2026-12-19)

**Goal:** draw the silt on the lake map with our own method instead of the USBR area-reduction curves (Borland & Miller 1958), and check it against measurements.

**Truth:** ICESat-2 laser ground heights (2018-26) on exposed lake bed minus SRTM (Feb 2000) = bed rise at each spot. 71 lakes built before 2000, 3,782 cells of 1 km (SRTM errors are correlated over about that distance). Lakes split once: 50 EXPLORE, 21 CONFIRM. Score = per-lake Spearman rank correlation between the predicted and measured silt pattern.

| Placement | EXPLORE median rho | CONFIRM median rho | Better than USBR on CONFIRM |
|---|---|---|---|
| USBR area-reduction curves + inlet weight (the old map) | +0.12 | +0.16 | – |
| Learned, with USBR as a clue (pre-registered) | +0.24 | +0.20 | 11/21, p = 0.95: NOT MET |
| Learned, no USBR, any-dam clues (product) | +0.19 | +0.15 | 9/21, p = 0.25 |

- **Placement across the lake can only be weakly measured with free data:** per-lake rho is about 0.15 for any method, because the laser minus SRTM bed rise is noisy (about ±4 m per spot against 1-2 m of silt).
- **Two circular clues were caught and removed:** the laser height (bed rise = laser − SRTM) and the depth map after the laser fix.
- **Product:** the learned placement is used, as the user asked for our own method. It is claimed only as "as good as the standard curves". The across-lake contrast (top 30 % of cells hold 0.81 × the lake mean more than the bottom 30 %) is measured from the laser data. Weights are smoothed to the 1 km training scale.
- **Up and down:** the share of silt below the lowest usable level comes from the survey (gross minus live loss) or the locked-tested dead-zone model (29.7 % median error; 12.4 % in the reliable tier). This replaces the USBR curves completely.
- **Survey-style sheet** (`/view/<dam>/sheet`, `ris/survey_sheet.py`) has:
  - today's bed: depth tints, contours, spot depths and the lowest usable level line;
  - silt thickness: tints, equal-thickness lines and spot values;
  - a level-capacity table, original vs today;
  - a title block with the stated errors and a "model estimate, no boat survey" stamp.
- **Related work, cited and not copied:** a TU Delft MSc thesis on Lake Alajuela (machine learning on repeated bathymetric surveys of one lake) and Ragettli et al. 2022 (shoreline elevation anomalies at one lake). We found no study that learns placement across many lakes from satellite laser bed rise.
- **Scripts:** scripts/silt_map/ (pattern_check, place_model, train_place, refresh_all). Logged in night_log.md.

## Correction (2026-12-19): no dam's own survey is used anywhere
The user pointed out that the app was showing surveyed dams' CWC totals (and survey dead/live splits) as the answer.
**Fixed:** every dam now gets the survey-free model's answer. For dams whose survey was in the training data, the
answer comes from a model trained without that lake (5 held-out folds by lake, scripts/gap1/train_final.py). The
survey is shown only as a check ("survey_check"). The total-silt model is also made non-decreasing with age.

**App-level check** (all surveyed dams in the app, own survey never used; inputs from the dam register / GDW, not from
the survey compendium):

| | n | median error | within 25 % | survey inside our 90 % range |
|---|---|---|---|---|
| Whole-dam silt | 68 | 44.7 % | 34 % | 90 % |
| Bottom-part silt | 33 | 45.2 % | 30 % | – |

- **Whole dam:** matches the locked test (45 %).
- **Bottom part:** worse than the locked test (29.7 %). The app feeds it register capacities (GDW, NRSD-2025) instead
  of the survey compendium's own original capacities, so input mismatch costs accuracy.
- **Reliable tier:** has only 1 dam here, and it is badly over-predicted (+983 %). That is the known weak spot: the
  dead zone stays nearly empty.

## Error diagnosis (2026-12-19, surveys used only as truth)
Swapping the app's inputs for the survey book's own dam facts, one at a time:
- **Whole dam:** same error with either set of inputs (44.7 % vs 45.3 %). The limit is the model, not the inputs.
  Error is concentrated in dams whose survey found little silt (truth ≤ 3 % of capacity: median error over 1,000 %).
- **Bottom part:** book inputs 26 % vs app inputs 45 %. Almost all of the gap comes from the register's live capacity
  (book live alone: 31 %). The median register/book ratio is 1.00; a few dams are far off (Tungabhadra: dead storage
  34× the book's; Vaigai 15×), and 11 of the 44 have no register live figure.
- **Tried, no gain:**
  - gross and live both from NRSD (46.1 %);
  - wider match confidence (45.2 %);
  - a plausibility rule on the dead share (training range 0.8-54 % is too wide to catch the bad dams; 44.8 % on the
    same dams).

## The quantity a boat survey delivers: capacity today (2026-12-19)
A sonar survey's main output is the reservoir's present capacity. Scored on the 68 surveyed dams in the app (own
survey never used; held-out models; the survey's original capacity used for every method, so only the silt estimate
differs):

| Method (no boat) | Median error in today's capacity | Within 5 % | Within 10 % |
|---|---|---|---|
| Assume no silt | 15.3 % | 12 % | 29 % |
| National average yield (standard practice) | 11.9 % | 25 % | 40 % |
| **Our survey-free model** | **6.5 %** | **37 %** | **62 %** |

- **Ours vs the national average:** better on 50 of 68 dams, Wilcoxon p < 0.0001.
- **Tail:** the 90th-percentile error is 26 %.
- **Silt alone:** the error stays at about 45 %, because silt is a small difference between two large numbers.

Also tried and NOT confirmed: model + laser fusion. It gained with SRTM (38.9 %) but not with NASADEM (45.6 %).

## More dam parameters (2026-12-19, EXPLORE only, grouped CV by lake)
- **New clues tested:**
  - lake shape from the GDW reservoir polygons: length, elongation, shoreline development, mean depth;
  - Churchill (1948) sedimentation index and capacity/inflow;
  - register facts: dam height, crest length, spillway capacity per km² of catchment, dam type, main uses.
- **Results:**

| Set | Silt median error | Capacity-today median error |
|---|---|---|
| Base | 48.5 % | 8.5 % |
| + shape | 50.1 % | 8.3 % |
| + trap | 48.0 % | 8.2 % |
| + dam | 52.5 % | 8.5 % |
| + all | 49.1 % | 8.5 % |

- **Reading:** a gain appears only on the 152 lakes with a polygon (41.3 % vs 47.4 %), not overall. It is within CV
  noise, so it was not taken to the locked test.
- **Capacity input choices (GDW vs register vs depth-map arbiter):** 7.3-7.6 %, no real gain
  (scripts/gap1/cap_input_test.py).

## Dead-zone weak spot: lake-shape clues (2026-12-19, EXPLORE only, grouped CV 5x5)
`scripts/gap1/dead_weakspot.py`. 17 of 209 surveys are over-predicted 3x or more. These are lakes where the dead
zone stayed nearly empty (true fill 8 % vs 55 %). They are deeper (33 m vs 16 m mean depth) and more elongated
(9.2 vs 5.8).

Adding the shape clues did not help:

| Clues added | Median error (base 26.1 %) | Over-predicted 3x or more |
|---|---|---|
| Length | 27.9 % | 8 % |
| Elongation | 27.2 % | 8 % |
| Length + elongation + shoreline + depth | 27.9 % | 8 % |
| Churchill index | 27.7 % | 8 % |

Only the 108 lakes that have shape data, base 28.5 %:

| Clues added | Median error |
|---|---|
| Depth | 27.7 % |
| Elongation + depth | 28.0 % |
| All four | 29.6 % |

Not adopted. The bigger app-side cause is still the register live capacity (book inputs 26 % vs app inputs 45 %).
The next fix is to take the dead capacity from our own depth map instead.

## Deep learning vs our tree model (2026-12-19, EXPLORE lakes, lake-grouped CV 5x5)
`scripts/gap1/nn_vs_trees.py`. Same inputs for every model.

| Model | Whole lake | Bottom part |
|---|---|---|
| Our tree model | **50.4 %** | **31.6 %** |
| Small network | 54.9 % | 36.9 % |
| Deep network (64-32-16) | 53.6 % | 37.1 % |
| 5 networks averaged | 53.5 % | 35.8 % |
| Tree + network average | 53.5 % | 35.0 % |

Networks lose. With about 350 surveys and 5–7 numbers per dam, trees fit better. Not adopted.

## Bottom-part weak spot: the cause and the fix (2026-12-19)
- `dead_input_swap.py` (diagnosis only): swapping in the book gross and live drops the bottom-part silt error from
  45 % to 26 %. The cause is gross (GDW) minus live (register). These come from two different sources, so small
  mismatches become large errors in the small bottom part.
- `live_source_test.py`: CWC weekly and CEA live figures are no better.
- `dead_guard_test.py`: capping the bottom part's share of all silt only trims the tail. Not adopted.
- `dead_share_source.py`: ADOPTED the register's own live share × our gross (`scene._design_live`).

  | Dams | Old | New | More than 3x off |
  |---|---|---|---|
  | EXPLORE | 41 % | **29 %** | 14 % → 5 % |
  | CONFIRM | 146 % | **98 %** | 30 % → 20 % |
  | All 32 | 45 % | **38 %** | 19 % → 9 % |

- Capacity at the lowest usable level, same 31 dams:

  | Rule | Design | Standard | Ours | Ours better |
  |---|---|---|---|---|
  | Old | 60.6 % | 52.2 % | 25.7 % | 22/31 |
  | New | 33.9 % | 30.8 % | 27.7 % | 16/31 |

  The old "ours" result partly came from two errors cancelling: a bottom part that was too big, and too much silt
  in it. The new numbers are the honest ones. The remaining error is mostly the bottom-part size itself (design
  alone is 34 % off). Next step: measure that size directly.

## Bottom part: further clues tested (2026-12-19, EXPLORE, lake-grouped CV 5x3)
| Test | Script | Result |
|---|---|---|
| Dam height, hydropower flag, rainfall | `dead_full_fix.py` | no gain (clean 29–30 % vs 30.0 %) |
| Predict the bottom part's share of all silt, or blend | `dead_full_fix.py` | worse (33–35 %) |
| Train on noisy inputs | `dead_noise_train.py` | small gain under noise (57 % → 50 %), no gain on clean inputs |
| Bottom size from depth map + bulletin levels | `dead_size_depthmap.py` | worse than register share (size error 55 % vs 11 %) |
| Our whole-lake silt estimate as a clue | `dead_stack_test.py` | no gain (clean 31.7 % vs 30.8 %) |
| Location, neighbouring dams | `dead_stack_test.py` | no gain (31.0 % and 31.1 %) |

Conclusion: with clean inputs the bottom-part model sits at about 30 % whatever free clue is added. This is the
information limit of the available data. The app-side input fix (register share) is kept.
- How the dam is run (`dead_operation_test.py`, CWC weekly levels): dams kept fuller tend to be over-predicted.
  - Median level position: Spearman +0.26 (p = 0.19).
  - Dry-year low (10th percentile): +0.31 (p = 0.11).
  - Only 27 EXPLORE dams have a weekly record, so the direction is right but not proven. It can't train a model
    yet. It needs longer level records for more training dams.
- Satellite "how full is the lake kept" (JRC GSW occurrence 1984–2021, Pekel et al. 2016, via Planetary Computer).
  - Built for 242 of 296 training lakes:
    - GDW outline (`fullness_clue.py`);
    - register-placed outline (`lake_gdw_extra.py`);
    - water patch at the register dam point (`fullness_patch.py`).
  - No link to the bottom-part misses: Spearman −0.06 (p = 0.47).
  - Adding it to the model is slightly worse (27–30 % vs 26.1 %, p > 0.2). Not adopted.
  - Closed: neither satellite fullness nor gauge fullness (n = 27, p = 0.11) gives a usable signal.

## Starting capacity: global database vs Indian register (2026-12-19)
Diagnosis on EXPLORE lakes (`scripts/gap1/start_capacity_test.py`): the largest error in today's capacity is the
starting (design) capacity, not the silt estimate. GDW's figure is more than 10 % off the survey's original capacity
for 36 % of lakes. Causes: flood storage counted, or a later dam raise (Almatti 6,430 vs 3,486 MCM; Panchet 1,500 vs 488).
The register (NRLD) has some entries in BCM instead of MCM (Barna 0.539, Chaskaman 0.242); these are fixed when
×1000 lands within ×3 of GDW.

| Starting capacity (EXPLORE, 103 lakes) | Median error, today's capacity | Within 10 % | 90th percentile |
|---|---|---|---|
| GDW (current app) | 11.9 % | 41 % | 101 % |
| Register when matched (units fixed) | 11.6 % | 39 % | 47 % |

**Pre-registered locked check (written before running CONFIRM):**
- **Rule:** register gross storage when the dam is matched (units fixed), else GDW. Same held-out silt model.
- **Pass:** on CONFIRM lakes the 90th-percentile error is lower than with GDW, and the median is not worse by more
  than 0.5 points.
- **Run:** once.
- **Locked result: NOT MET.** CONFIRM (43 lakes): 90th percentile 31.8 → 27.0 % (better), but median 5.6 → 8.2 %
  (worse by 2.6 points). Neither source is reliably better; the app keeps GDW. Not retried on CONFIRM.

## Whole-lake silt model: training target (2026-12-19, EXPLORE, lake-grouped CV 5x5, `total_target_test.py`)
Error in today's capacity, latest survey per lake (n = 321), book inputs:

| Trained to fit | Median | Within 10 % | 90th percentile |
|---|---|---|---|
| Log silt share, absolute loss (current) | 8.6 % | 55 % | 41.1 % |
| Silt share, absolute loss | 8.8 % | 54 % | 38.3 % |
| Log capacity left, absolute loss | 9.4 % | 52 % | 36.6 % |
| Silt share, squared loss | 11.3 % | 46 % | 38.8 % |
| Square root of silt share | 8.9 % | 54 % | 39.7 % |
| Blend of current and silt share | 8.7 % | 55 % | 39.8 % |

No gain; the current model stays. EXPLORE has one survey per lake, so the model is limited by the number of Indian
surveys (SRS rows give live loss only and cannot train the whole-lake model).

## US surveys as extra training rows (2026-12-19, `ressed_parse.py`, `ressed_transfer_test.py`)
USGS RESSED JSON export (2013-04-04, public domain): 2,590 resurveys from 1,549 US reservoirs with original capacity,
year storage began and drainage area (1,096 surveys on lakes >= 1 MCM). Added to the TRAINING side only; Indian
EXPLORE lakes tested by lake-grouped CV 5x5 (latest survey per lake, n = 321).

| Training rows | Today's capacity median | 90th percentile | Silt median |
|---|---|---|---|
| India only (current) | 8.4 % | 41.3 % | 49.9 % |
| + all US | 8.7 % | 53.3 % | 54.5 % |
| + US >= 1 MCM | 8.7 % | 51.9 % | 53.2 % |
| + US >= 1 MCM, weight 0.3 | 8.9 % | 49.0 % | 53.9 % |
| + US >= 1 MCM, with a US flag | 8.6 % | 50.7 % | 54.4 % |
| + US India-like (>= 1 MCM, >= 10 yr, >= 20 km²) | 8.9 % | 48.7 % | 54.7 % |
| + US India-like, weight 0.3 | 8.2 % | 47.6 % | 54.4 % |

**Result: no gain.** Every mix makes the silt estimate and the worst cases worse. US lakes are younger and much
smaller, and silt up at different rates, so they teach the model the wrong pattern for India. Not taken further.

## Dam facts corrected with real records (2026-12-29)
**Problem.** 46 of 222 analysed dams showed no silt at all, mostly because the world database (GDW) has no build year for them.
Its capacity is then often only an estimate (Kandaleru 455 vs 1,926 MCM; Karanja 7.7 vs 218; Veeranam 180 vs 41).

**Fix** (`scripts/build_dam_facts.py`, `apply_dam_facts.py`). Build year from India's dam register (NRSD-2025) where GDW has
none. Capacity from the register when GDW is impossible (below 0.9 x the space satellites measure, or the CWC bulletin's live
capacity), has no build year, or is 1.5 x or more above a register figure that fits the measurements. 21 links were checked by
hand. No survey is an input.

**Check against sonar surveys** (`dam_facts_test.py`, 81 dams, held-out silt model, truth only; before the satellite bound):

| Error | Before | After |
|---|---|---|
| Capacity today, median | 9.2 % | 8.2 % |
| Capacity today, mean | 34.9 % | 21.4 % |
| Capacity today, 90th percentile | 93.1 % | 32.4 % |
| Capacity today, only the 19 dams changed, median | 51.4 % | 12.7 % |
| Silt itself, median | 46.7 % | 45.6 % |

Capacity today: 16 dams better, 3 worse, p = 0.001. Silt itself: 9 better, 10 worse, so no proven gain.
The 1.5 x rule was set after seeing surveyed dams, so this is a check and not a locked test.

**Rule 9 breach found and fixed.** 13 dams still displayed their own survey as our answer (old saved files). All now show the
held-out model. On the 68 dams that had a real model answer before, the displayed values (`displayed_check.py`) went from 8.6 to
7.9 % median and 31.3 to 24.2 % mean for capacity today (5 better, 1 worse); silt 44.3 to 44.6 % (1 better, 5 worse).

**Satellite bound.** Not applied where the capacity comes from the register: some register figures are already revised for silt.

**Coverage.** 215 of 222 dams now have a silt answer (176 before); 172 have a bottom part (118 before). The other 7 have no
build year on record or no depth map, and the page says so.

## Other model types (2026-12-29, EXPLORE, `model_zoo.py`)
Bagged and shallow trees, random forest, extra trees, two Gaussian processes, support vectors (with and without state), median
regression, and a four-model mean: silt median 50.8-56.3 % against 50.4 % for the current model. No gain. Not adopted.

## What would really lower the silt error: the dam's own earlier survey (2026-12-29, `earlier_survey_test.py`)
US repeat surveys (RESSED), latest survey predicted from the one before it (median gap 8-10 years):
silt median error 20.8 % (266 lakes), 17.8 % for lakes of 10 MCM or more (95). Not tested on Indian dams, and not used in the
app: rule 9 forbids a dam's own survey as an input. Older CWC compendia (2015, 2020) could give the Indian test; the public
copies were not reachable on 2026-12-29.

## Satellite-corrected silt (2026-12-29)
**Idea.** The silt model gives a first estimate with a wide range. Satellites separately measure today's usable capacity (lake area
at each gauge level, last 10 years). Starting usable capacity minus measured, plus the bottom-part model, is a second, measured
silt figure. Bayes' rule combines the two. A Student t error lets a reading that clashes badly be mostly ignored. No survey is an input.
Scripts: `sat_bayes_test.py` (data), `sat_bayes_tune.py` (EXPLORE), `sat_bayes_confirm.py` (locked).

**EXPLORE (29 dams, register-revised capacities left out):** silt median 44.7 -> 31-37 % over 16 settings; mean log error 0.540 -> 0.44-0.48.
Better on only 13-16 of 29 dams (p about 0.5-0.8), so not proven dam by dam.

**TabPFN v2** (Hollmann et al. 2025, `tabpfn_test.py`): 50.2-52.2 % vs trees 48.8 %. No gain, not adopted.

**PRE-REGISTRATION, written before the locked run.** Student t with 2 degrees of freedom, sigma 0.07 of capacity, prior width 0.95 (log),
dams whose capacity was replaced as "too large" excluded. One run on CONFIRM dams. PASS = lower median silt error AND lower mean log
error than the model alone. p is reported. (An earlier plain-mean fusion was scored on 9 of these dams for capacity on 2026-12-19.)

**LOCKED RESULT (run once, 15 CONFIRM dams): NOT MET.** Silt median 49.1 -> 72.1 % (worse); mean log error 0.747 -> 0.719; better on 8/15, p = 0.64.
Capacity today on the same dams: median 9.0 -> 6.2 %, mean 10.8 -> 8.6 % (not the pre-set criterion, so not a claim).
Largest misses: Rihand (measured loss 4,027 vs survey 1,588 MCM) and Jai Samand (307 vs 49). Not added to the app.

**Follow-up: a filter that needs no survey (`sat_quality.py`, `sat_filter_test.py`).** Designed AFTER the locked run failed, by looking at
its misses, so none of what follows is a locked result. The worst misses were physically impossible readings (the starting usable
capacity implies a mean lake area larger than the lake area seen near full level) or lakes not seen over most of their usable range.
A reading is now used only if the lake was seen near full, that ratio is at most 1, at least 80 % of the usable volume was seen, and
the capacity is not a "too large" register replacement. The posterior mode replaces the median, which could fall below both sources
even when they agreed. Sigma 0.07 is kept from the pre-registration; sigma 0.05 and 0.10 were also looked at.

**Result through the app's own code (`satsilt_product_test.py`), surveyed dams.**
| | dams | silt median | silt mean | capacity today median | mean |
|---|---|---|---|---|---|
| dams that pass the filter | 33 | 45.8 -> 35.3 % | 92 -> 74 % | 8.1 -> 6.0 % | 9.5 -> 6.9 % |
| all surveyed dams | 81 | 45.6 -> 39.8 % | 124 -> 117 % | 8.2 -> 6.5 % | 21.4 -> 20.3 % |

Better on 18 of the 33 dams, worse on 15; paired Wilcoxon on log error p = 0.20. **Not statistically proven.** The survey lies inside
the stated 90 % range on 88 % of the 33. Largest remaining misses: Tehri, Bisalpur, Sathanur, Krisharaja Sagar.
Dams rejected by the filter get worse if corrected (48.6 -> 84.9 %, n = 11), which is why they keep the model alone.

**In the app.** `ris/satsilt.py`, 62 dams corrected (33 surveyed), the others unchanged. Pages show the model-only and satellite-only
figures and call this an early result. A clean claim needs surveyed dams that this method has never touched.

## Big technique comparison (2026-12-29, EXPLORE only, 321 lakes, lake CV 5x5; `big_trees.py`, `big_deep.py`, `big_limit.py`)
Seventeen models and five blends against the current model (silt median 50.4 %, mean log error 0.705). CONFIRM was not opened.

| Technique | Silt median | Mean log error | p vs current |
|---|---|---|---|
| LightGBM / XGBoost / XGBoost DART / CatBoost | 49.7 / 49.1 / 50.3 / 52.2 % | 0.705-0.728 | 0.10-0.89 |
| CatBoost / LightGBM / ExtraTrees + state, location, soil, rain, slope | 50.0 / 50.7 / 49.9 % | 0.707-0.716 | 0.32-0.64 |
| Bayesian Gaussian process + state, + map | 50.4 / 51.0 % | 0.723 / 0.715 | 0.27 / 0.34 |
| Support vectors | 51.3 % | 0.730 | 0.25 |
| Average of 6 / stacking (nested) | 49.0 / 48.8 % | 0.700 / 0.707 | 0.62 / 0.75 |
| Deep network / multi-task / multi-task + states | 52.2 / 53.7 / 52.2 % | 0.744 / 0.746 / 0.724 | 0.05 / 0.04 / 0.31 (worse) |
| Deep network pretrained on 971 US lakes, fine-tuned on India | 51.2 % | 0.729 | 0.25 |
| Physics-shaped network / + US | 51.9 / 51.6 % | 0.747 / 0.728 | 0.02 / 0.16 (worse) |
| Physics + US + multi-task + states | 49.6 % | 0.718 | 0.38 |
| Trees + that network, averaged | 47.8 % | 0.694 | 0.23 |
| 4 model kinds + 2 deep, averaged | 47.0 % | 0.697 | 0.72 |

**No proven gain; nothing adopted.** The blends at the bottom were put together after seeing the scores above them, and the best of
over 20 tries looks better by luck alone.

**Why everything stops near 50 %.** (1) Twin dams (age within 35 %, capacity and catchment within 60 %, built within 15 years; 291 pairs)
differ in silt share by a median 95 %: mean log difference 0.88, about 0.62 per dam if shared equally, against our 0.705. The facts we
feed in do not separate such dams, whatever the algorithm. (2) Learning curve: silt median 55.6 % with 60 training dams, 51.5 % with
200, 50.2 % with 256, so more surveyed dams help slowly. (3) Dams that lost 3 % or less have a median error near 1,000 %; 8-15 % loss: 24 %.
The way forward is a measurement at each dam (satellite usable capacity), not another algorithm.

## Better use of the images (2026-12-29, EXPLORE dams that pass the satellite checks)
**Which input matters (`sat_image_variants.py`, 18 dams, oracle swaps, diagnosis only).** Silt median 26.4 % as in the app; with the sonar's own
starting usable capacity 28.9 %, bottom-part silt 32.7 %, usable capacity today **15.0 %**. The satellite figure is the one to improve.

**Did not help:** Sentinel-2 only, clearest images only, same-day gauge, last 5 years, dry season, two other curve shapes (27-39 % vs 29.1 %);
10 m pixels, part-water edge pixels, NDWI, plant-covered water (`sharp_area.py`: 46 of 168 images done, then stopped; area changes by about 1-2 %,
the misses are up to 20 %); SWOT area (often sees part of the lake); new lowest-level estimates (`mddl_better.py`, `mddl_blend.py`: no better than now
against 28 CEA-published levels). Sonar surveys older than 2015 were compared with a 2017-2026 lake: on surveys from 2018 on, usable space
is within 3.3 % (median, 17 dams).

**River water (`river_water.py`).** When a lake is drawn down, the river entering it is still water inside the zone but stands above the lake: it is not
storage. Rule set before any score: JRC occurrence >= 75 %, height > lake level + 3 m in both GLO-30 and NASADEM. The first run counted the lake's own
flat surface in the height maps as river, so only water above that plate is counted (changed before scoring; a lower bound).
EXPLORE, 24 dams (`river_score.py`): silt median 29.1 -> 25.7 %, mean 48.1 -> 46.4 %, mean log error 0.397 -> 0.366; usable space miss 5.05 -> 4.35 %.
River share is above 1 % at 4 dams, all four better; Sardar Sarovar 7.3 % (error 44 -> 18 %).

**PASS RULE, written before the CONFIRM run.** Same rule, no changes, CONFIRM dams that pass the checks: mean log silt error not higher than without the
river step. These lakes were opened earlier for the satellite correction, so this tests the river step only. If fewer than 3 have a river share
above 1 %, the result is reported as "too few to tell", whatever the numbers.

**LOCKED RESULT (run once, 9 CONFIRM dams, 3 with a river share above 1 %): NOT MET.** Mean log silt error 0.559 -> 0.563 (slightly worse), silt median
37.9 -> 37.9 %, usable space miss 2.10 -> 1.74 %. Bhakra better (35 -> 31 %), Bhadar worse (70 -> 78 %), Srisailam 0.4 -> 1.2 %.
Both groups together (33 dams): silt median 35.3 -> 29.7 %, mean log 0.441 -> 0.420; most of the gain is one dam (Sardar Sarovar).
**Not added to the app.** 14 of the 62 corrected dams have a river share above 1 % (Kadana 19.5 %, Linganamakki 7.6 %, Mahi Bajaj Sagar 4.7 %).
A fair retest needs surveyed dams on large rivers that this work has not used.

## Usable capacity without official levels, and a fresh test (2026-12-29)
**Method (`range_from_space.py`).** Most lakes have images and space-measured levels (SWOT, altimetry) but no official full / lowest level. Highest and
lowest level seen (1st and 99th percentile, last 10 years of pairs) replace them; the unseen bottom slice is added as 0.24 x seen level range x lowest area
x 0.7. Used only when the lowest area seen is below 45 % of the highest. **Proof without surveys:** levels hidden on 80 dams that have them, images
from 2023-07 on only: 45 dams qualify, usable capacity within 4.3 % (median; 90th percentile 16.8 %) of the full method, leave-one-dam-out.

**PRE-REGISTRATION of the fresh test, written before any of these dams was scored.** Dams: every surveyed app dam that has never had a satellite
silt figure (34). Eligible, with no use of the survey: usable-capacity record present, capacity not "too large", at least 20 pairs, rank link of level
and area at least 0.8, lowest area < 45 % of highest, starting usable capacity / level range (seen range x 1.24) <= highest area. Settings as in the app:
sigma 0.07, nu 2, tau 0.95. Both EXPLORE and CONFIRM lakes count, since none was used for this method. One run.
PASS = lower mean log silt error AND lower median silt error than the held-out model alone. p is reported; under 8 dams = "too few to tell".

**The first list gave only 7 eligible dams, so it was not scored. The test was widened, before any scoring:** surveyed lakes that are not in the app and
were never used for satellite silt work (`fresh_candidates_raw.csv`: linked to a GDW dam, register usable share >= 0.4, capacity >= 10 MCM and not
"too large"; 86). SWOT levels and up to 30 clear Sentinel-2 images each (`fresh_levels.py`, `fresh_areas.py`). They are pooled with the 7.
Changes to the rule, also made before scoring: images must show >= 90 % of the zone; at least 15 pairs instead of 20 (fewer images are read);
and usable capacity measured today may not exceed the starting one by more than 15 % (impossible; seen in the 7 without looking at surveys).
Everything else, including the PASS rule, stays as written above. The silt model used for each lake is the fold that never saw it.

**FRESH TEST RESULT (run once, 33 dams: 28 new lakes, 5 app lakes): NOT MET, clearly worse.** Silt median 36.7 -> 61.4 %, mean 162 -> 205 %, mean log error
0.622 -> 0.774, better on 11/33, p = 0.13; capacity today 6.4 -> 11.7 %. New lakes only: 34.5 -> 60.4 %. Not added to the app (34 more dams would have
been corrected). It tests levels taken from space on mostly small dams (median about 55 MCM), not the official-level version in the app, but it
is a warning for that one too, whose own evidence is weak (18/33, p = 0.20).
Useful by-product: the silt model alone, on 28 lakes outside the app, held out: silt median 34.5 %.

**Why the fresh test failed (`fresh_diagnose*.py`, survey used for diagnosis).** Register capacities match the survey's starting figures (median miss 0.0 %). Usable
space from space-only levels misses by 13.4 % (bias -9.8 %), against about 3 % where the dam's own level records exist. With the sonar's usable space
instead, silt error on these new dams is **14.7 %**: an independent repeat of the 15.0 % found on EXPLORE dams. Stretching the range with the 1984-2021
water-frequency map helps little (`long_range.py`: 7.6 -> 6.9 % on dams with official levels). With trust learned leave-one-out (`trust_test.py`)
space-only readings add nothing proven (36.7 -> 32.3 %, p = 0.26); readings with dam records keep their gain (45.8 -> 35.3 %, p = 0.40).

## Official lowest usable levels (2026-12-29)
CWC's RSMS list (via the open, MIT-licensed `wrislib` registry, copy in `data/official/cwc_rsms_registry.json`) gives the dead storage level of 102 dams;
66 match app dams (`dsl_check.py`: within 40 km and same full level within 0.6 m), 61 of them had only our estimate. Capacities in the list are NOT
used: several (Srisailam, Pong, Maithon) are already lowered by sonar surveys.
**RULE, written before scoring:** lowest level = CEA-published, else RSMS dead storage level (if 0-150 m below full), else our estimate. Full level = CEA, else
weekly bulletin, else RSMS. All checks and settings of the app stay the same. Adopt if, over all surveyed dams the new rule corrects, mean log silt error is
not higher than with the old levels (old answer = what the app shows now). The lakes have been opened before, so this is a data correction with a
check, not a locked test.

**RESULT, official lowest levels: NOT ADOPTED by the rule.** 34 surveyed dams corrected under either set of levels: silt median 36.6 -> 36.6 %, mean log error
0.439 -> 0.456, 4 better, 4 worse. Our estimates were already close on most dams; the loss is mainly Jai Samand (45 -> 213 %).

**Wrong starting capacities found with the same list (`cap_referee.py`, `confirm_with_cwc` in `scripts/build_dam_facts.py`).** GDW gives the usable part, or an
impossible figure, as the total. Raised only with two proofs, no survey: Indirasagar 9,750 -> 12,220 MCM (register and CWC agree), Mulshi 522.8 -> 752.8
(register within 7 % of CWC), Kalamwadi 71 -> 664 (satellite already sees 537). Left alone, one source only: Panam, Doyang, Upper Wainganga; Kabini shows
why (CWC list 722, sonar survey's starting figure 552.6). None of the three has a survey, so the accuracy table does not change.

## Filling missing full / lowest levels, and new gauge readings (2026-12-29, night)
Source found: India's National Water Data Portal (open licence, no login). It gives real daily gauge levels for two surveyed app dams that had none, Kadra
(2023-2026) and Maithon (2011-2023); it has no dam levels for Gujarat, Maharashtra, Chhattisgarh, Telangana or Kerala. Loaded by `scripts/gauge_levels.py`.
**RULE, written before scoring:** where the app has NO full level or NO lowest level, take the missing one from CWC's RSMS list (full level, dead storage level;
same match as `dsl_check.py`; lowest level 0-150 m below full). Dams that already have both do not change. All checks and settings stay as they are.
Adopt if, over the surveyed dams this newly corrects, mean log silt error is not higher than with the model alone. Few dams, so whatever comes
out is a data completion with a check, not proof of a gain.

**RESULT, filling missing levels: NOT ADOPTED.** 24 dams get a missing level, but no surveyed dam becomes newly corrected, so there is nothing to test it on.

## Stale satellite-lake links (2026-12-29, night)
43 app dams (21 surveyed) have a SWOT lake identified on 2026-12-15, but their levels were built earlier and never refreshed: 42 have no SWOT
levels in the calculation, and Sriram Sagar uses a neighbouring lake that stands 3 m above its own full level.
**RULE, written before scoring:** rebuild levels, image/level pairs and curves with the app's normal code. Leave SWOT out for a dam when it is not the
same lake: against the dam's other level source it shares 5+ days and the agreement is worse than 1 m, or (no shared days) its median lies outside
the lowest-to-full range by more than 5 m. Mylavaram is left out (its SWOT lake is Gandikota). This is a data repair. Keep it if mean log silt error over all
surveyed dams the satellites correct (before or after) is not higher than now; otherwise report and look for the reason before keeping it.

**RESULT, stale links (`scripts/refresh_stale_levels.py`, `scripts/gap1/score_snapshot.py`).** 41 dams rebuilt, no failures, none rejected as another lake.
SWOT agrees with the dams' own gauges to 0.03-0.45 m. Dams corrected in the app 62 -> 63 (Sirsi added, no survey). Accuracy does NOT improve: on the 33 corrected
surveyed dams median silt error 35.3 -> 35.3 %, mean log 0.441 -> 0.443, 0 better, 4 worse, each by at most about 2 points; all 81: 39.8 % both. By the rule the reason was
looked for: these four already had full gauge records, SWOT adds 2023-26 points and shifts the area curve very slightly. Kept as a data repair,
not as an accuracy gain: Sriram Sagar was on a neighbouring lake, and 12 dams ran on terrain or laser ground levels in place of measured water levels.

## Chhattisgarh gauge levels (2026-12-29, night)
Source: daily tank gauge reports of the state Water Resources Department (cgwrd.in, public; 1,792 reports listed, 2013-2025): full level, water level and usable
storage from the department's level table, for about 40 dams. Kharung ("Kharang"), Maniyari, Kodar and Kharkhara are surveyed app dams (2021) that had no gauge levels.
**RULES, written before any scoring:**
1. Levels and full level come from the reports. Lowest usable level = the level where the department's own table reaches zero usable storage (from its
   level / storage pairs). That table is only accepted if its usable storage at full level equals the starting (design) figure within 5 %, so no
   survey result can enter through it.
2. The gauge must agree with SWOT where they share days (spread after removing a constant shift < 0.5 m).
3. App dams use their existing lake areas and all the app's existing checks and settings, unchanged.
4. Primary score: surveyed dams that are corrected this way. Adopt if their mean log silt error is lower than the model alone. Every dam is reported, also those
   the checks reject. The surveys of these dams were already opened in earlier tests and the group is small: this is supporting evidence, not proof.

**First run.** Gauges agree with SWOT to 0.04-0.42 m on all 11 app dams. A formula fault gave impossible lowest levels; replaced by reading the table near zero storage.
Then 5 of 11 dams never ran low enough to read it. Extending the table by its shape was tested WITHOUT surveys on 7 dams that did run dry
(`cg_low_check.py`): 23-30 % of the depth too low. REJECTED. With the levels that can be read only Kodar is newly corrected (37 -> 32 %).

**Same-slice method, RULE written before scoring:** no lowest level is needed. For the levels h1 (lowest level with a lake area, last 10 years) to full level:
original storage = department's table (full minus h1), storage today = satellite areas integrated over the same slice (the app's `storage.live_capacity`).
Loss in the slice = the difference; the part below h1 is given the same percentage loss. Then the app's own steps: add the model's bottom part,
Bayes with the same sigma / nu / tau. Checks: slice holds >= 80 % of the original usable storage; table within 5 % of the starting usable storage; gauge vs
SWOT spread < 0.5 m; 3+ areas in the top tenth. Score all surveyed app dams of the state (11, year 2021, own lake held out of the model). Adopt for dams with a department table if
mean log silt error of the corrected ones is lower than both the model alone and the app now. Seen surveys, small group: supporting evidence only.

**RESULT, same-slice method, Chhattisgarh.** 6 of 11 surveyed app dams pass the checks. Median silt error: model 107 %, app 66 %, same-slice 39 %; mean log
0.799 / 0.763 / 0.370; 5 better, 1 worse than the model (sign pattern of 6 dams: not significant). All 11: 0.777 -> 0.563. Passes the rule.

**Same slice across India, RULE written before scoring.** The CWC weekly bulletins give level and usable storage together, i.e. each dam's level table. Same code,
same checks, same settings, nothing tuned: table = isotonic level -> storage from the bulletin; accepted only if its storage at full level is within 5 % of the
starting usable storage (a table already updated by a survey is lower and is refused). Score every surveyed app dam outside Chhattisgarh. Adopt nationally if, on the
dams it corrects, mean log silt error is lower than the app now (which already corrects many with the lowest-level method); else keep the app's
method where it exists, and use same-slice only for dams the app does not correct, if it beats the model there.

**RESULT, same slice across India (`slice_india.py`).** 18 surveyed dams pass the checks: median 39 % (app) vs 41 % (same slice), mean log 0.527 -> 0.514, 8 better, 10 worse,
p = 0.93; surveys since 2015: 0.375 -> 0.421. The mean is lower by the letter of the rule, but this is no difference, and it is worse on recent surveys:
NOT used in place of the app's method.

**Independent test on new Chhattisgarh dams, RULE written before measuring anything:** the surveyed dams of the state that are not in the app (Baherakhar, Balar, Banki, Chhirpani,
Dudhawa, Gej, Ghongha, Ghunghutta/Shyam, Jhumka, Khamhar Pakut, Kinkari, Matiyamoti, Saroda). Same-slice code frozen as in `cg_slice.py` (same checks, sigma, nu, tau).
Areas: up to 40 clear Sentinel-2 images per dam, 2016-2025, within 2 days of a gauge reading, spread over the levels. PASS if mean log silt error of the dams that pass the
checks is lower than the model alone AND more of them get better than worse. Run once; the result stands whatever it is.
Before any area or score was seen: Kinkari's link corrected from GDW 5038 (Kumhari, 11.6 MCM) to 9858 (16.79 MCM, Kinkari's own capacity).

**RESULT, independent test (run once, `cg_new_score.py score`): PASS.** 5 of 13 dams pass the checks. Silt error model -> same slice: Dudhawa +16 -> -11 %, Kinkari
+15 -> +7 %, Matiyamoti -25 -> +6 %, Saroda +55 -> +5 %, Gej +529 -> +536 % (0.46 MCM of silt, 2 % of the lake). Median 25 -> 7 %, mean log 0.572 -> 0.428,
4 better, 1 worse, p = 0.125: supports the method, too few dams to prove it. Adopted in the app for dams with a department level table (`satsilt.sliced`).

**In the app (2026-12-29).** 67 dams corrected (was 63). Corrected surveyed dams (35): silt median 45.8 % model -> 31.3 %; all 81 surveyed: 45.6 % model -> 38.6 %
(was 39.8 %); capacity today 8.2 -> 6.3 % (was 6.5 %); survey inside the 90 % range 88 %. Four of the state's surveys (Ravishankar Sagar, Murumsilli, Sikasar, Gondli)
are in the register but not linked in the app, so they are not in these numbers.

## Same-slice method with Tamil Nadu's daily reports: rule (2026-12-30, written before any score)
Source: tnagriculture.in/ARS/home/reservoir/<date>, level (feet above the dam's own zero) and storage per dam (`scripts/tn_levels.py`; dates the site does not hold are dropped).
- Dams: every surveyed app dam on the page whose listed full capacity is within 5 % of its ORIGINAL gross or usable capacity: Krishnaraja Sagar, Kabini, Hemavathy, Sathanur, Mettur, Parambikulam. Vaigai is out (172.5 against 194.8 MCM: probably lowered by a survey).
- Level in metres = full level in metres - (full feet - level feet) x 0.3048, with the full level the app already uses. Checked against the app's own levels on the same days: median gap over 0.5 m = dam left out.
- Table: monotone fit of storage on level, readings more than 3 % of capacity off the fit removed. Gross tables are shifted to usable storage by the original dead storage. Only dates whose listed capacity is the original one are used.
- Method, checks and constants exactly as `satsilt.sliced` (cover 80 %, 3 images near full, table against start capacity 5 %). Nothing tuned.
- Adopt for these dams only if, over the dams that pass the checks, the mean log error is lower than the app's now AND more dams get better than worse. At most six dams: weak evidence either way, to be reported as such. These dams have been scored before by other methods, so this is not an independent test.

## Second independent test of the same-slice method, Andhra Pradesh: RULE (2026-12-30, written before any lake area or score was seen)
Source: the state's public dashboard apwrims.ap.gov.in (no login): level -> storage table and daily level since about 2016 for some 120 reservoirs (`scripts/ap_tables.py`, `ap_levels.py`).
- Dams: every surveyed Andhra dam outside the app whose listed design capacity is within 1 % of its original gross capacity: Raiwada, Thandava, Yeleru. Left out because the listed capacity is well below the
  original (their table was lowered after a survey, so it would bring a survey in): Srisailam, Nagarjuna Sagar, Tungabhadra, Cumbum, Mylavaram.
- The top of the table itself must also be within 5 % of the original gross capacity, otherwise the dam is left out.
- Everything else frozen as in the Chhattisgarh test: `fresh_areas.dam`, up to 40 clear Sentinel-2 images 2016-2025 near a gauge reading; cover 80 %, 3 images near full; same sigma, nu, tau. Gross table shifted to usable by the original dead storage.
- With only three dams this cannot pass or fail alone. It is POOLED with the 5 Chhattisgarh dams that passed the checks: the method stays in the app only if, over all of them, the mean log error is still lower
  than the model alone and more dams get better than worse. Run once; the result stands whatever it is.
- Correction before any area or score was seen (2026-12-30): Yeleru IS in the app (gdw-21959) but its survey was never linked there, so it was never in the app's score. Its link here is by name, year and capacity (1991, 682.72 MCM).
  Any earlier appearance of these three dams in this file's experiments is listed with the result.
- Also fixed before any area was seen: gauge readings go through `ap_gauges.clean` (single typing slips, and figures repeated for 45+ days, removed).

**RESULT, second independent test (run once, `ap_new.py score`): PASS by the rule, weak evidence.** Model -> same slice: Raiwada 0 -> -29 %, Thandava +5 -> -14 %, Yeleru +123 -> +70 %.
Pooled with Chhattisgarh, 8 dams: median 20 -> 12 %, mean log 0.465 -> 0.395, 5 better, 3 worse, p = 0.46. On the three Andhra dams alone the median got worse (5 -> 29 %). Raiwada's areas are bad (outline
66.7 km2 for a 6 km2 lake, level/area rank match 0.32, "measured" loss -73 %, which is impossible): the frozen checks let it through and it is counted. The 25 -> 7 % of the first test should not be quoted alone.

**RESULT, Tamil Nadu tables (scored once, `tn_slice.py score`): NOT adopted.** Two of six dams pass the checks: Krishnaraja Sagar +101 -> +61 %, Mettur +4 -> -20 %. Mean log 0.371 -> 0.348 but 1 better, 1 worse, and the
rule asked for more better than worse. Two script slips were fixed before scoring ("krishna" also matched Krishnagiri; Mettur's listed capacity is its usable one, not gross). Kabini (0.53 m) and Sathanur (2.61 m) left out: levels disagree.

## Official gauge is always the zero point: RULE (2026-12-30, written before scoring)
`levels.align_sources` put every source on the datum of the LONGEST record. In 8 dams that is a satellite, so official gauge readings were shifted (Sathanur +2.61 m, Panchet +1.60, Bennithora +1.27, Majalgaon +0.64, Karanja -0.59,
Vaigai -2.59 m) and then compared with the official full and lowest levels. Now, when an official source (CWC, CEA, state or government gauge) shares 5+ days with the reference, the whole merged record is shifted back to the official
datum. Alwandi and Manjara share too few days (0 and 4): unchanged. This is a correctness repair, survey-free, applied to all dams and kept unless something breaks; the score before and after is reported whatever it is.

**RESULT, official gauge as zero point: KEPT.** Highest levels now meet the official full level (Sathanur 222.27 against 222.20 m, Majalgaon 431.80 against 431.80). Silt error Sathanur +173 -> +11 %, Majalgaon +51 -> +11 %, no surveyed
dam worse; Bennithora 8.1 -> 8.3 MCM (no survey). All 81: median 38.6 -> 38.1 %, mean 115 -> 113 %, mean log 0.578 -> 0.563; within 25 %: 27 -> 29 dams. Small in the overall median because only two surveyed dams change.

## Register capacities confirmed by satellites: EXPLORATORY rule (2026-12-30; Almatti's error was already known, so this proves nothing by itself)
Ten app dams have a register capacity in place of a much larger GDW one ("too large") and were kept out of the satellite correction because the figure was in doubt. Survey-free check: silt only takes space away, so usable space measured
today cannot exceed the original. Allow the correction when measured usable space is at most 1.05 x the listed original (5 % = curve error), otherwise the listed original is itself wrong and the dam stays out. Adopt only if no surveyed dam
among the ten gets worse by more than 1 point.

**RESULT: NOT adopted.** Two of ten qualify: Almatti +199 -> +56 %, Konar -59 -> -76 %. Konar gets worse by more than 1 point, so the exclusion stays.

## Weekly bulletin dams that were never linked: RULE (2026-12-30, written before any silt score was computed)
75 of the 182 dam names in the CWC weekly bulletins were not linked to an app dam. Most are dams the app does not hold, but 14 are app dams the name match missed: joined words (SRIRAMSAGAR), dams on a state border
(Maithon, Parambikulam), another name (Ujani = BHIMA, Totladoh = PENCH, Hatnur = UPPER TAPI, Ravishankar Sagar = MAHANADI, Bhimgarh = SANJAY SAROVAR, Bhakra = GOBIND SAGAR), or a wrong hand link (Salaulim). Found by name, full level and
capacity, then checked without surveys (`scripts/cwc_links_check.py`): bulletin gauge against the satellite or gauge levels already held on common days (rank match 0.89-1.00 on 13; Manar only 6 common days near full), and against measured lake area.
- All 14 are linked by hand in `ris/links.py`. This is a data repair: gauge readings and the official full level. Bulletin capacities are NOT used as the original capacity.
- Lowest usable level for the newly linked dams: the method that made `gap1_mddl_est.csv`, unchanged (lowest fifth of the readings, at least 8, level fitted on usable storage, value at zero). Rows of other dams are not touched.
- All checks and constants of `ris/satsilt.py` stay as they are.
- Surveyed dams affected: Sriram Sagar, Parambikulam, Manar, Salaulim, Maithon, Bhakra. Reported whatever comes out. The links stay because they are right; the satellite CORRECTION of newly corrected dams stays only if their mean log silt error is
  not higher than before. At most six dams: weak evidence either way.

**RESULT, 14 linked dams (scored once): links KEPT, silt correction from them NOT adopted.** Level/area pairs: Sriram Sagar 9 -> 324, Parambikulam 21 -> 271, Salaulim 10 -> 85, Totladoh 58 -> 421, Hatnur 60 -> 406, Kangsabati 133 -> 584. With the lowest levels
seven dams would be newly corrected, two of them surveyed: Parambikulam -7.4 -> -7.1 %, Sriram Sagar -39.8 -> -54.6 %; mean log of the two 0.292 -> 0.431, higher, so by the rule the lowest levels were not added and all seven keep the
model figure. Manar, Salaulim and Maithon still fail the checks, Bhakra does not change. All 81 surveyed dams: median 38.1 %, unchanged.

## Where the remaining error sits (2026-12-30, diagnosis only, `error_split.py`)
50 surveyed dams have a gross and a live loss for the same survey year. Median miss of total silt 36 %; the usable part contributes 33 points and the bottom part 21 (they partly cancel). With a perfect bottom part the median would be 33 %, with a
perfect usable part 21 %. In 31 of 50 dams the usable part is the larger miss, also among corrected dams (18 of 27). So the usable-part measurement is the better place to work, not the bottom part. Sriram Sagar (no separate live survey) looks like a
bottom-part case: its satellite storage above 320 m is 2,394 MCM against 2,125 in the bulletin's own table, but that does not generalise.

## Lake water outside the saved boundary: RULE (2026-12-30, written before any silt score)
Survey-free finding: against the slope of the bulletins' level/storage tables the satellite area is right on the whole (115 dams, median ratio 0.99) but clearly low on some. Cause seen in Sentinel-2 images (`zone_check.py`): the boundary (zone) is the JRC
maximum water of 1984-2021 below the top level, and that top level is the highest OBSERVED level even where an official full level exists. Vani Vilasa Sagar, 653 m in 2025: 23-26 km2 of joined water outside a 57 km2 zone; Hatnur 2-3.5, Sondur 0.5-1.1,
Kallada 1.1 km2. Nanak Sagar and Sarda Sagar have almost none outside (at most 0.8 km2), so their low area has another cause.
- Every app dam is checked the same way: water joined to the lake in the three clear image sets on its highest-level days since 2017, on ground no more than 3 m above the full level.
- Repair for every dam where the median of the three is at least 3 % of the water inside: the zone is extended by water seen outside in at least two of the three, cut at other dams as before, and the areas are measured again. No dam is picked or
  skipped because of its survey.
- For all dams: the zone's top level is the official full level (CEA, else weekly bulletin) or the highest observed level, whichever is higher.
- This repairs a measurement fault. It stays if the area ratio against the official tables moves nearer to 1 over the repaired dams (survey-free test). The silt score before and after is reported whatever it is.
- Changed after looking at pictures, before any re-measurement or silt score: (1) the check now has the app's own guards (ground no lower than the lowest level - 10 m, nothing past another dam), so the river below a dam and neighbour lakes cannot enter;
  (2) the three image sets are at least 9 days apart; (3) only patches at least 3 pixels (about 90 m) wide count. Reason: Bhakra showed 7.5 % "outside" that was only a thin rim of edge pixels along its long shore, while Vani Vilasa Sagar's 40 % is
  plainly lake (`zone_picture.py`). The 3 % limit is unchanged.
- Also changed before any re-measurement or silt score: an image set must show at least 97 % of the zone. Hatnur's 3.3 % was wrong: its images did not cover the lake at the dam, and the "outside" water was a little more river upstream. Every dam where an
  image showed less than 85 % of the zone as water, or with fewer than three sets, is checked again with this guard. Sirsi and Rajsamand were confirmed on photos.

## Satellite area set on the official table at the top of the lake: RULE (2026-12-30, written before any score)
Idea: silt hardly changes the lake's area near full level, so in the top quarter of the usable range the satellite area should equal the area implied by the dam's ORIGINAL level/storage table (weekly bulletin). A gap there is a measuring
bias (edges, plants) and is assumed to hold lower down too.
- Only dams the app corrects with `satsilt.measured` and whose bulletin capacity is within 5 % of the starting usable capacity (a table lowered after a survey is refused, as before).
- Table storage by level = median of the bulletin readings per 0.1 m, made monotone. k = table storage in the top quarter / satellite storage in the same quarter (`storage.live_capacity`, last 10 years). Needs 8+ bulletin levels and 4+ satellite areas there;
  k outside 0.8-1.25 means something else is wrong: no change.
- Today's usable capacity x k; everything after that as in the app (same sigma, nu, tau). Nothing tuned.
- Known weakness, stated beforehand: silt that did settle in the top quarter is hidden by this step, so losses could come out too low.
- Adopt only if, over the surveyed dams it changes, mean log silt error is lower AND more dams get better than worse. These lakes were opened before: supporting evidence only.

**RESULT, area set on the table at the top (scored once): NOT adopted.** 20 surveyed dams change: 4 better, 16 worse, mean log 0.481 -> 0.653, median 29.4 -> 44.8 % (all 81: 38.1 -> 42.1 %). The weakness stated beforehand is the likely reason: the factor is above 1 in most
dams, so it removes silt that really lies in the upper part. The unscaled satellite area stays.
- **Outcome of the scan (218 dams, 2026-12-30).** Repaired: Vani Vilasa Sagar, Urmil, Rajsamand, Sirsi. Against the bulletin table near full level (not used in the repair): Vani Vilasa Sagar 57.0 -> 70.8 km2 (table 70.9), Sirsi 27.6 -> 28.8 (31.1). Confirmed on
  photos and queued: gdw-27062 (Bheempura), gdw-27068 (Purani Arwar). Not repaired: Mylavaram (the water is Gandikota, another lake), Panchet (hazy image, almost nothing outside), Hatnur (river). Sathanur and Srisailam fell to 0.6 % and 0.1 % when only
  whole-lake images were used. Still to look at: Sardar Sarovar, Hipparagi, Velugodu, Bhairavanitippa, Sarvepalli. Judging by eye was not in the first rule; it can only take a dam out, and every such case is listed here.
- **Last five candidates (written before they were re-measured).** Repair: Sardar Sarovar (side arms and shore plainly outside; bulletin table 309 km2 near full against 275 measured), Velugodu, Bhairavanitippa. Not repaired: Sarvepalli (flooded fields outside
  the bund, 123 % "outside"), Hipparagi (river). Expected beforehand: Sardar Sarovar's silt error, now -44 %, will probably get worse, because a larger measured lake means less silt. It is repaired all the same.

## Trust each satellite reading by how well it meets the official table: RULE (2026-12-30, written before any score)
`satsilt.fuse` gives every reading the same error (sigma 0.07 of capacity). The mismatch near full level is a survey-free sign of how good a dam's reading is: k = table storage / satellite storage in the top quarter of the usable range, as in
`top_scale_test.py`, same conditions but without the 0.8-1.25 limit (a very bad k should count, not be dropped). New error for that dam = sqrt(0.07^2 + ((k - 1) x usable / total capacity)^2). The reading itself is NOT changed. Dams without a usable
table keep 0.07. Nothing is tuned.
- k was seen for 20 dams in the previous test, together with their errors, so this is not blind. Many ideas have now been tried on these dams; one may win by luck. Pass mark therefore stricter than before.
- Adopt only if, over the surveyed dams it changes, mean log silt error is lower, more dams get better than worse, AND a two-sided Wilcoxon test on the log errors gives p < 0.10. Run once.

**RESULT, trust by table match (scored once): NOT adopted.** 18 surveyed dams change: 7 better, 11 worse, mean log 0.494 -> 0.592, all 81: median 38.1 -> 38.6 %. The match near full level does not tell how good a dam's silt reading is.
Three formula ideas failed on 2026-12-30 (lowest levels of newly linked dams, area set on the table, trust by table match). No more formula variants on these dams; new work goes into official design figures and measurements.

## Usable capacity from the weekly bulletin: looked at, not used (2026-12-30)
- 20 linked dams have no usable capacity in our file, or one smaller than the water the bulletin says was stored (Tenughat: 26 MCM in the register, 460-563 MCM stored).
- The bulletin prints a usable capacity for all 20, but it is not always the original: Hemavathy's 927 MCM is near the surveyed 921, not the original 1,013; Vaigai's and Darna's are lowered too. Filling from it could leak survey results into our answer, so nothing was filled. The survey book was used here only to check for that leak.
- No confirmed original split was found by search for Mula, Hemavathy, Kaddam, Tenughat or Vaigai. Kaddam's 4.82 TMC is reported both as the design usable part and as what silt has left. Tenughat's published 224 MCM does not agree with the register or the bulletin.
- No score was run; the silt error is unchanged.

## Very large lakes could not be re-measured (2026-12-30)
- Sardar Sarovar takes about 20 s per image and Earth Engine stops a request after about 5 minutes, so one-year requests could not finish and were repeated. `water.split_fetch` halves a period that times out and keeps finished pieces on disk. Check on gdw-27068, January-June 2023: 67 of 67 images identical whole and split.

## Near-empty dates with wet ground read as water (2026-12-30)
- `low_water_check.py`: 58 dates at 21 dams; usable capacity changes by 0.13 % (median of 14 measurable), 0.5 % at most. Nothing changed.

## Can we say which dams do not need a boat? Rule written before the test (2026-12-30)
- Quantity: capacity today at full level, in % of the original capacity. Miss = |our silt - surveyed silt| / capacity.
- Two groups, known without a survey: silt corrected by satellite, and model only.
- Expected worst miss for a dam = Q(group) x our silt / capacity. Q = 90th percentile of |ours - survey| / ours over the OTHER surveyed dams in its group (leave one out).
- Mark: "no boat needed for total capacity" if the expected worst miss is <= 10 %; otherwise "needs a boat".
- Pass: at least 90 % of marked surveyed dams really miss by <= 10 %, at least 20 dams marked, and a higher share within 10 % than among unmarked dams. One run, no tuning. A fail is reported and nothing goes into the app.
- Limits: these 81 dams were already used to develop the method, so this is not an independent test; the mark says nothing about silt volume error or where the silt lies.
- Snapshot: `now.csv`, made before the nine boundary repairs.

**Result: FAIL (run once, 2026-12-30).** 19 dams marked (needed 20); 17 of 19 = 89.5 % within 10 % (needed 90 %). Unmarked: 47 of 62 = 75.8 %. All 81: 79.0 %; median miss 3.7 % marked, 4.6 % unmarked. Wrongly marked: Sarda Sagar (miss 23.1 %) and Kallada (25.9 %), both model only, both with far more silt than the model gives. The rule was not adjusted and nothing goes into the app. A new try needs new information about model-only dams, not another threshold on these 81.

## Estimated lowest levels that the official readings contradict: RULE (2026-12-30, written before any score)
Survey-free finding (`low_level_fix.py`): for 10 dams without a CEA level, the weekly bulletin reports usable water well below our estimated "lowest usable level" (Jai Samand 112 of 205 readings; Tenughat's estimate lies above its full level). Cause: a free parabola through the lowest readings.
- Contradicted = at least 5 readings and 2 % of all readings more than 0.3 m below the estimate, with median usable water above 2 % of the largest reported; or the estimate is not below full level.
- Replacement: CWC's official dead storage level (RSMS list, `rsms_match.csv`) when the readings do not contradict it: Sarda Sagar 183.70, Sirsi 207.26, Jai Samand 287.16, Mandira 193.55, Manikdoh 681.99, Tuirial 68.00. Otherwise no lowest level, so no satellite correction: Jirgo, Tenughat, Narayanapura, Somasila. A re-fitted level was looked at and is not used (2-5 m too low on four of six dams).
- All other dams, checks and settings unchanged. The input is proven wrong, so the repair is kept whatever the score says; the score is reported.
- Known beforehand: the 29 December test of official levels made Jai Samand worse (45 -> 213 %). It will probably get worse again. Its register usable capacity (404 MCM) also disagrees with the bulletin (296), which this rule does not touch.
- Score: snapshot with old and with new levels on the same data, today, with 8 of the 9 boundary repairs in place (Sardar Sarovar still being measured).

**RESULT (run once, 2026-12-30): no gain.** Same data, old -> new levels, 81 surveyed dams: silt median 38.1 -> 38.1 %, mean 112.9 -> 115.1 %, mean log 0.563 -> 0.574; within 10 % of capacity 64 -> 63 dams. Two surveyed dams change: Jai Samand 45 -> 213 % (newly corrected), Manikdoh -12 -> -21 %. Somasila loses its satellite correction. Kept, as the rule says, because the old levels were wrong. The 8 boundary repairs before it moved no surveyed dam at all (38.1 % before and after).

## Starting capacity conflicts: looked at, not changed (2026-12-30)
- Jai Samand: GDW 566 MCM, India's register 415.25, CWC list 414.6. The app uses 566, and takes usable = register share x 566 = 404 against the bulletin's 296. This is the likely reason its satellite silt is far too high once the correct lowest level is used.
- 32 matched dams have a register capacity more than 10 % off ours. Register and CWC agreeing does not show that a figure is the original: they also agree on Srisailam, Nagarjuna Sagar and Vaigai, whose figures were lowered for silt. The general swap already failed a locked test on 19 December. Nothing changed.
- Needed: a dated design document per dam (project report, or a capacity printed before any survey).

## Original design storage of the four Damodar dams: RULE (2026-12-31, written before any score)
Source: Sinha & Rao, "A study for optimum utilization of the Damodar water resources", Sadhana 8(3), 1985, pp. 273-290, Table 1 (text read through a search tool; the site refuses direct download, so the page itself was not seen). Acre-feet, dead / conservation: Tilaiya 60,680 / 114,800; Konar 49,530 / 178,770; Maithon 168,090 / 495,540; Panchet 148,060 / 184,930. The rows add up to the table's own totals (426,400 and 974,000). Lowest levels: the owner's page (dvc.gov.in, reservoir overview): 363.32, 410.57, 132.59, 119.48 m.
- Starting capacity to full (conservation) level = dead + conservation: Tilaiya 216.5, Konar 281.6, Maithon 818.6, Panchet 410.7 MCM (now 556.3, 221.5, 845, 870). Starting usable capacity = conservation. Full level stays the bulletin's.
- Model, satellite checks (80 % seen, seen near full, mean area) and constants unchanged. The "too large" block is lifted for these four because the figure is no longer a register replacement.
- Adopt if the mean log silt error over the four is not higher than now. All four are reported.
- Known beforehand: today's errors (-67, -59, -49, -8 %), and, from checking that the table is the original, that the survey book's starting capacities are close to it for Konar (281) and Maithon (813) but not for Tilaiya (335) and Panchet (489), whose surveys seem to reach a higher level. So this is a data correction with a check, not an independent test.

**RESULT (run once, 2026-12-31): NOT ADOPTED.** Mean log silt error over the four 0.690 -> 0.891. Tilaiya -67 -> -85 %, Konar -59 -> -43 %, Maithon -49 -> -50 %, Panchet -8 -> -32 %. The app is unchanged.
- All four hold more silt than our model gives (model alone, new inputs: 0.973).
- Tilaiya and Panchet: the surveys start from a larger capacity (335, 489) than dead + conservation (217, 411), so they probably also count silt above the full level, which neither the table nor the gauge-based measurement covers. Not confirmed.
- Maithon has too little of its usable range measured to be corrected.

## Boundary repairs: final score (2026-12-31)
Sardar Sarovar re-measured: median area near full (136 m and above) 277.6 -> 303.4 km2 (bulletin table 309); level/area match 0.970 -> 0.971. Silt error -43.8 -> -49.1 %, as predicted before the repair; kept, because the lake is now measured whole.
All 9 repairs: Sardar Sarovar is the only surveyed dam whose answer moves. 81 surveyed dams: silt median 38.1 % before and after, mean log 0.574 -> 0.575, capacity within 10 % at 63 dams before and after. The repairs correct the lakes; they do not lower the silt error.

## Do the surveys start from the same capacity as we do? (2026-12-31, diagnosis only)
- 54 of 81 surveyed dams: the survey's starting capacity is within 5 % of ours; silt median miss 33.3 %. The other 27: 42.1 %. The two groups may differ in other ways too, so this is not proof of cause.
- The difference can come from a wrong starting capacity on our side or from a survey that covers another part of the lake (other top level). Which one applies was not established per dam. The survey figures are used here only as a check and must not become inputs.
- A fix needs the original design capacity from a source that is not a survey.

## Release records, and the gap between satellite heights and dam gauges (2026-12-31, no survey, no silt score)
- Water-release records: the Andhra download has level and storage only, no daily flows. Dropped.
- `zero_gap.py`: SWOT minus the dam's own gauge, 5+ shared readings, 116 dams within 6 m (4 left out as another lake or another zero). Median gap +0.47 m. Typical mismatch 0.54 m uncorrected, 0.27 m after taking off the national median of the other dams; nearest neighbours are no better (0.28-0.41). The 90th percentile hardly moves (1.91 -> 1.88 m): some gauges have their own zero, and that cannot be seen at a dam without a gauge.
- Use: official full / lowest levels could be read on the satellite scale at dams with satellite levels only. Not in the app; needs a rule and a test with gauges hidden first.

## Satellite heights in place of a gauge: HIDDEN-GAUGE RULE (2026-12-31, written before the run; no survey used)
- Dams: official full and lowest level, own gauge record, SWOT record with a zero gap within 6 m (`zero_gap.csv`), and usable capacity measurable with the app's normal pairs ("truth" here). 
- Hidden run: only SWOT heights, lowered by the median gap of the OTHER dams; paired with the lake areas by the app's `pair_with_areas`; usable capacity between the official levels with `storage.live_capacity`, same settings; last 10 years.
- Safety check that needs no gauge: the 99th percentile of the corrected heights must lie within -3 m and +0.7 m of the official full level. Results are reported with and without it.
- Pass: with the check, median miss <= 5 % and 90th percentile <= 15 % on at least 25 dams. Run once. A pass allows a silt test on dams with satellite levels only; it is not a silt result.

**RESULT (run once, 2026-12-31): PASS.** With the safety check 49 dams: usable capacity within 3.6 % (median), 11.8 % (90th), bias -0.6 %. Without it 68 dams: 3.7 / 13.6 %. Left out: 24 where SWOT has not yet covered enough of the range, 17 without official levels, 7 not measurable with the gauge either. "Truth" here is the app's own gauge-based measurement, so this shows that satellite heights can stand in for a gauge; it says nothing yet about silt.

## Impossible starting capacities, refereed by lake area x depth (2026-12-31, no survey)
- `official_levels.py` found official full and lowest levels for 21 dams that had none (CWC list, Andhra's reservoir list). `new_levels_measure.py`: lake area near full x (full - lowest) is the most that can lie between those levels.
- Kanigiri 484.9 MCM in GDW, at most 190 possible above the lowest level, Andhra's design capacity 97.69 (dead 0.28). Madduvalasa 394.5, at most 145, design 95.51 (dead 1.98). Sarvepalli 187.2, at most 61, design 49.27 (dead about 0). The small official dead storage cannot hold the difference. Two proofs each: the design figure is taken. Limit: the state could have revised its "design capacity"; no sign of it was found or excluded.
- Mylavaram (283, at most 187; official 184) is NOT changed: its state table was lowered after a survey.
- Same test on every dam with official levels: 8 starting usable capacities do not fit (Panchet 1.92 x, Tilaiya 1.52, Rihand 1.52, Periyar 1.31, Nagarjuna Sagar 1.19, Nanak Sagar 1.15, Tuirial 1.08, Sondur 1.07). Left alone until an original figure from another source is found.

## Silt with the gauge hidden: RULE (2026-12-31, written before the run)
- Dams: surveyed dams in `hidden_gauge.csv` that pass its safety check. Heights: SWOT minus the national gap (leave one out), official full and lowest levels, `satsilt.measured` with all its checks, then the app's own `correct`. Department tables are switched off so that every dam uses the same method.
- Compared on the dams the hidden run corrects: (a) model alone, (b) hidden gauge, (c) with the gauge.
- Pass: mean log silt error of (b) lower than (a), and median silt error of (b) not higher than (a). A pass puts the method in the app for dams with satellite heights only that have official levels and pass every check. Under 8 dams = too few to tell.
- Limit: these surveys were opened before, so this checks the change of height source, not the method as a whole.

**RESULT (run once, 2026-12-31): PASS.** 29 surveyed dams, 13 corrected with the gauge hidden (20 with it). Silt median: model 54.6 %, hidden gauge 25.2 %, gauge 25.2 %; mean 72.7 / 32.3 / 35.3 %; mean log 0.623 / 0.339 / 0.315. Better than the model at 8 of 13: a small group of dams opened before, supporting evidence, not proof.
In the app (`satsilt.levels`, `satsilt.pairs`): dams whose heights come from SWOT only, with official full and lowest levels in `data/official/found_levels.csv`; heights lowered by 0.47 m; safety check on the highest heights; all other checks as before.
72 dams corrected (was 67): Jurala, Madduvalasa, Meja, Tandula (gdw-7636), Velugodu; none has a scored survey, so the 81-dam score is unchanged (median 38.1 %).
- 103 dams still lack an official full or lowest level (31 in Maharashtra). India's dam register has no levels. Four searches for Maharashtra (2026-12-31) gave no official table; single figures from tertiary pages were not used.

## Full and lowest level from space: PLAN (2026-12-31, written before any run; no survey used)
103 dams have no official levels. Can satellite heights, lake areas and the dam's registered height replace them?
- Dams: the ones in `zero_gap.csv` with official levels and measurable usable capacity (truth = the app's usable capacity between the official levels with its normal pairs). Split by GDW number: even = design, odd = locked.
- Input: SWOT heights minus the national gap, lake areas of the last 10 years, dam height from the register / GDW. Nothing official.
- On the design half any rule may be tried; all tries are reported. One rule is then frozen, written here and run once on the locked half.
- Pass (locked): usable capacity miss median <= 7 % and 90th percentile <= 20 %. Reason for 7 %: the old space-only range missed by 13.4 %, and the hidden-gauge run with official levels by 3.6 %.

**Design half (43 dams, all tries).** Usable capacity miss, median / 90th percentile: official levels 4.6 / 19.0 %; seen range only 15.8 / 39.4; depth from dam height 11.9 / 38.8; lower of height and seen 8.8 / 27.4; seen range stretched 8.0 / 33.4; 10-year area extremes 17.3 / 37.3; regressions on height, range, low area, lake size 7.2-9.3 / 32-35; geometric mean of the two depths 7.5 / 30.0. Trust gates tried: 17 combinations (`space_levels_design3.py`).
**FROZEN RULE for the locked half (`space_levels_locked.py`, written before it was run):** full level = highest seen (99th percentile of SWOT minus the gap). Usable depth = geometric mean of (median depth / dam height) x height and (median depth / seen range) x seen range, both medians from the design half; lowest level never above the lowest seen. Trusted only if the two depths alone give volumes within 0.15 (log), less than 30 % of the volume lies below the lowest seen, and the pairs reach 95 % of the 10-year largest area. Design half: 32 of 43 trusted, 6.0 / 16.2 %. Pass on the trusted locked dams: median <= 7 %, 90th <= 20 %. The register's usable capacity is not used: it would feed the starting figure back into the measurement.

**LOCKED RESULT (run once, 2026-12-31): PASS, narrowly.** 49 locked dams, 29 trusted: usable capacity miss median 6.2 %, 90th percentile 19.1 %, bias -3.4 % (all 49: 8.6 / 35.6 %). Worst trusted dam: Panchet +143 %.

## Silt with levels from space: RULE (2026-12-31, written before the run)
- Usable capacity from the frozen rule above, only where trusted; then the app's own checks (80 % of the space seen, 3+ areas in the top tenth, mean area not above the area near full, capacity not "too large") and its own `correct`, constants unchanged. Department tables off.
- Group A: surveyed dams that have official levels, those hidden. Group B: surveyed dams without official levels and with SWOT heights only, the real target.
- Compared with the model alone on the dams that get corrected. Pass: over A and B together mean log silt error lower and median not higher than the model, AND group B alone not worse in mean log. A pass puts it in the app. Fewer than 5 dams in B = too few to tell, not adopted.
- The surveys were opened in earlier work, so this supports, it does not prove.

**RESULT (run once, 2026-12-31): FAIL, not adopted.** 26 dams: silt median 56.8 -> 43.1 %, mean log 0.638 -> 0.498, better at 16. Group A (official levels hidden, 20): 59.4 -> 43.1 %, 0.677 -> 0.491, 14 better. Group B (no official levels, 6): 26.6 -> 39.1 %, 0.510 -> 0.521, 2 better: the rule asked for B not to get worse. A is flattering: 13 of its dams were chosen by the same checks in earlier work.

## Levels from space on lakes outside the app, with trust set by the measured miss: RULE (2026-12-31, written before the run)
- Why: `correct` treats a space-only reading as exactly as good as a gauge reading (sigma 0.07). The locked half shows an extra miss of 6.2 % (median). As the scale of a Student-t with nu = 2 that is 0.062 / 0.816 = 0.076; added in squares: sigma 0.103. No survey enters this number. NU and TAU unchanged.
- Dams: surveyed lakes outside the app with SWOT heights and images (`data/benchmark/fresh`, capacity >= 10 MCM, not "too large"). Their surveys were opened on 29 December for another method (range seen only); this method and this sigma have never been run on them.
- Method: frozen rule for the two levels (SWOT minus 0.47 m), its trust checks, images showing >= 90 % of the zone, 12+ pairs; the check against the 10-year largest area cannot be made (up to 40 images each) and is dropped. App checks as in `satsilt.measured`: 80 % of the space seen, 3+ areas in the top tenth, mean area not above the area near full. Silt model = the fold that never saw the lake.
- Pass: mean log silt error lower AND median not higher than the model alone, on at least 8 lakes, more lakes better than worse. Sigma 0.07 is reported for information only. Run once. Pass = into the app for dams with satellite heights only; fail = closed.

**RESULT (run once, 2026-12-31): FAIL, route closed.** 34 lakes outside the app: silt median 36.9 -> 49.1 %, mean log 0.607 -> 0.636, better at 14; capacity miss 4.7 -> 6.7 %. With sigma 0.07: 51.5 %, 0.640. Usable capacity to about 6 % is not enough when silt is about 10 % of the lake; official levels (3.6 %) are. The model alone keeps its accuracy on lakes outside the app (36.9 %).
So: satellite heights WITH official levels stay in the app; levels estimated from space do not go in.
- Wyra and Palair: official levels (KRMB, read through a search tool: 95.885 / 90.900 m and 439.31 / 422.31 ft) added to `found_levels.csv` under the adopted rule. Neither is corrected today: Wyra has 54 % of its space seen (80 % needed), Palair's highest heights stand 1.3 m above its full level. They are checked again whenever new data arrive.
- Searches for official level tables of Madhya Pradesh, Telangana and Maharashtra (three, 2026-12-31) found none.

## Then against now: PLAN (2026-12-31, written before any old/new comparison was run; no survey used at this stage)
- Data: GROWL v1.0 (CC-BY 4.0, doi 10.6084/m9.figshare.31225405), CWC gauge levels from 1991-2002 on, mostly monthly means. Levels only; its storage column is not used. Day levels from monthly means miss our own daily gauges by 0.09 m (median, October-May, 47 gauges), 0.37 m in the monsoon, so only October-May days are used with monthly records.
- 47 dams have 12+ usable lake areas up to 2007 with such a level (`growl_feasible.py`). Stations are accepted only when they agree with our own gauge on common days (median gap under 0.3 m); others are dropped (wrong dam or other zero point).
- Quantity: usable volume between two levels seen in both periods = integral of area over level, 2000-2007 against 2017-2026, same lake boundary, same water method. The loss is silt measured at the same dam, with no starting capacity, no department table and no survey.
- Checks that need no survey, before any score: (1) noise, from random halves of the same period; (2) sensor effect, Landsat 5/7 against Landsat 8/9 and Sentinel-2 at the same level in years when both flew. If the sensor effect or the noise is as large as the loss, the method stops here.
- Only after that is the scoring rule written, once, and then the survey comparison is run once.

**First run (`then_now.py`, 41 dams, no survey read):** noise 0.9 % of the volume (median), but newer cameras (Landsat 8/9, Sentinel-2) read 4.0 % more volume than Landsat 7 at the same levels in the same years (30 dams). That is larger than the change itself (+0.6 %), so the mixed-camera comparison is not usable.
**Change, written before running it:** the same camera on both sides, Landsat 7 with its scan-line gaps in both periods (June 2003-2010 against 2013 on), so camera and gap filling are equal. Second reading as a check: all old cameras against all new ones, corrected by each dam's own camera effect. Both are looked at without surveys first; the method goes on only if the two agree and the loss stands out from the noise.

**RESULT (`then_now_l7.py`, 31 dams, 22 surveyed, no survey read): STOPPED before scoring, as the plan says.** Same camera, about 10 years apart: median change -0.18 % of the volume, noise 0.8 %, two halves of the old period (about 3 years apart) already differ by 1.3 %. Loss beyond twice the noise at 6 dams, gain at 2. The second reading gives -0.59 %, rank correlation with the first 0.54. The change does not stand out, so it is not used to correct silt and no survey was compared. What it does show: cameras must never be mixed in such a comparison (4 % false gain). Limits: silt below the lowest level seen cannot appear here, and ten years is short.

## Missing levels from GROWL's CWC records: looked at (2026-12-31, no survey)
- Lowest level read as the level where CWC's usable storage reaches zero (`growl_low.py`): against CEA's official lowest levels at 11 dams the median miss is 4.5 m (14 % of the usable depth), only 4 within 1 m. NOT used. (One CEA figure, Jalaput 513.59 m, looks wrong itself.)
- Official full levels gained, matching the highest heights we see: Madhuban/Damanganga 79.86 m (seen 79.74), Kalammawadi/Dudhganga 646.00 (646.01), Panam (gdw-7628, "Unnamed dam") 127.41 (127.84). They still need a published lowest level before any correction. Several other entries carry feet or another dam's figures and were left out.
- Published lowest levels met tonight in single sources: Totladoh 464.0 and Hatnur 207.7 (India Water Week paper, which misprints Jayakwadi's full level), Ravishankar Sagar 336.21 (CIFRI bulletin 126). Not added: one source each, and these dams fall under the earlier rule that kept the model figure.
- Gujarat's daily dam report (wrd.guj.nic.in/dam/pdf.php) lists levels and design storage for its dams, but the host does not resolve from here. A search excerpt shows Panam 106.68 / 127.41 m, 578.19 / 552.97 MCM; the meaning of the first level could not be confirmed (the same column could not be checked on Ukai), so it is NOT used. Needs a copy of one report from an India connection.
- gdw-7628 ("Unnamed dam") is Panam: station 0.3 km away, full level 127.41 against 127.84 seen, capacity 578.19 against 578.185. Name to be corrected once the data pull has finished.

## Newest data for all dams, then the check (2026-12-31)
- `check_latest.py`: 221 dams pulled, one passing level error (gdw-27092, ran clean on repeat). New readings at 57 dams, 21 of them satellite-corrected. 81 surveyed dams: silt median 38.1 %, mean log 0.575, 13 within 10 %, 29 within 25 %, capacity within 10 % at 63 dams: unchanged. Checked that this is not a stale answer: the measured usable volumes do move (Bhadar 196.4 -> 196.2 MCM), by too little to reach the final figure.
- Fourth impossible starting capacity: gdw-10346 is Nellore Tank. GDW gives 245.6 MCM; 13.5 km2 x (20.79 - 15.81 m) is 67 MCM at most, Andhra's design figure is 0.837 TMC = 23.7 MCM. Corrected, same two-proof rule; no survey, no recorded build year, so still no silt answer.
- Names proved by official stations (`data/official/dam_names.csv`): Panam, Meja, Nellore Tank.
- With its real name, Panam was linked to its CWC survey (1977-2021, 735.8 MCM at the start, 75.0 MCM lost): an 82nd check dam, never compared before. Survey-free model, held-out fold: 55.4 MCM, -26 %. The other 81 dams are unchanged at 38.1 %; with Panam the median is 38.0 %. That is one more dam in the check, NOT an improvement of the method.

## Volume of the depth maps: RULE (2026-12-31, written before the test)
- Fault: the always-wet part of a map is a power-law shape whose exponent comes from the slope of the area curve at its lowest end. That slope is unstable: after Sardar Sarovar's boundary repair the exponent went 4.4 -> 2.0 and the map 8,742 -> 12,627 MCM (design 9,500). 33 of 217 maps hold over 15 % more than the dam was built for.
- Rule: everything above the lowest seen level stays as measured. Below it the exponent is set so that the whole map holds our own survey-free capacity today (starting capacity minus our silt answer), limited to 1-8. No starting capacity, one marked too large, or no silt answer: the old way stays.
- Test, once: map volume against the survey's capacity, dams with both, held-out silt answer for the survey year. Adopted only if the median and the mean log miss both fall and no more dams than before are over 25 % off.
- The map's volume is then no longer an independent measurement and must be labelled so. `_deep_profile`, used for the independent satellite check, is not changed.

**RESULT (`map_volume_test.py`, run once): ADOPTED, all three conditions met.** 50 surveyed dams with a modelled deep part: median volume miss 12.2 -> 6.1 %, mean log 0.190 -> 0.133, over 25 % off 11 -> 7 dams, within 10 % 21 -> 34. Maps over 1.15 x the design: 23 -> 4 of 117. Sardar Sarovar 12,627 -> 8,884 MCM (survey 8,249).
- Applied to 117 saved maps (`scripts/map_volume_apply.py`, no download); 100 maps keep the old way (no capacity answer or no power-law part). The silt answers do not change.
- What it is not: the map's total is now our capacity answer, not a second measurement, and the trust table says so. Where that answer is wrong the map is wrong too (Tilaiya, Nizam Sagar got worse). The hidden bed is still modelled, and the deepest point still comes from the dam height above its foundation, so it is too deep where foundations go far below the river (Sardar Sarovar: 160 m, 21 m below sea level).
- **CORRECTION, same day: the figure to quote is 7.3 %, not 6.1 %.** Measured on the maps as saved: median volume miss 12.2 -> 7.3 %, mean log 0.190 -> 0.145, over 25 % off 11 -> 8, within 10 % 21 -> 31, over 1.15 x design 23 -> 8 of 117. The test above bent maps that already carried the laser reshaping; the app bends the map before it. All three conditions still hold, so the rule stays. 51 of 117 maps cannot reach the capacity answer within 5 %, mostly because the part above the lowest seen level alone is already too large (exponent at its limit): the next fault to look at.

## Upper part of the depth maps follows the measured areas: RULE (2026-12-31, written before the test)
Why 51 of 117 maps could not reach the capacity answer: two faults, found without surveys by comparing the map's water above the lowest seen level with the measured area-level curve over the same levels.
- (1) Bug: ground inside the outline that is wet in under 3 % of images was set to the LOWEST seen level (`bed[zone & isnan(bed)] = z_low`), so dry land became deep water. More than 2 % false volume in 155 of 217 maps, more than 10 % in 52.
- (2) The "always wet" part (wet in over 97 % of images) is 2 to 3.5 times the measured area at the lowest level at Halali, Thanwar, Isapur, Bhatghar, Bhadra and Bhavanisagar.
- **Rule B:** all cells are ranked from wettest to driest (always-wet cells by distance from shore, as now) and each gets the level at which the measured curve reaches that much area. Below the lowest seen level: the power-law part as now, over the curve's own area. Between the curve's top and full level: straight line to the outline's area. Curve larger than the outline: scaled to the outline. Then the capacity rule as now. Cells are "measured" only if they are above the lowest seen level AND sometimes wet, sometimes dry. **Rule A (fallback):** only the bug is fixed; almost-never-wet cells get depth 0.
- **Judge 1, no survey:** ICESat-2 heights on dry ground inside the outline (dry that day by the level record; dams whose levels came from the laser left out; at least 30 points), against each map before any laser reshaping. The median over dams of the median height miss must fall, and more dams must get better than worse.
- **Judge 2, surveys only as a check:** the surveyed dams with a capacity answer. Median and mean log volume miss may not rise, and no more dams may be over 25 % off.
- Adopt B if it meets both; else A if it meets both; else nothing changes. Run once. This changes the maps, not the silt answers.

**RESULT (`map_upper_test.py`, run once): B FAILS judge 1, A ADOPTED.** 136 dams with laser points, 73 surveyed dams with a capacity answer.
| | median laser miss | better / worse dams | survey: median miss | mean log | over 25 % off | within 10 % |
|---|---|---|---|---|---|---|
| before | 2.30 m | | 7.7 % | 0.171 | 12 | 42 |
| A | 2.29 m | 31 / 17 | 6.9 % | 0.168 | 12 | 46 |
| B | 1.96 m | 55 / 71 | 6.9 % | 0.135 | 8 | 46 |
- B looks better on the surveys but makes the laser heights worse at more dams than it helps, so by the rule it is not used. A's gain is small: it repairs a plain bug.
- Found on the way: 51 saved maps are OUT OF DATE, drawn when only terrain levels existed or before the levels changed by over 1 m (Pavana held 4 MCM). Checked afterwards: without them the verdict is the same (A 25 / 12, B 45 / 58). They need new satellite grids.

## Impossible water levels: DATA REPAIR (2026-12-31, written before any score)
- The weekly bulletins turned levels already in metres "from feet into metres" once more: Jirgo 26, Meja 30, Omkareshwar 5, Chandan 1, Tuirial 1 readings, most from May 2026 on (59.494 printed for 195.19 m). Undone where the printed level is over 5 m below all others of the dam and dividing by 0.3048 puts it back in range (`cwcweekly.undo_feet`).
- Single readings over 6 m from the middle of the three before and of the three after, while those two agree within 3 m, are dropped whatever the source (`levels.drop_jumps`): about 60 dams, mostly one to six readings each.
- These are errors in the data, not a choice of method, so they stay in whatever the score does; the score after it is reported either way.

## A lake cannot hold less than was seen in it: RULE (2026-12-31, written before any score)
- Idea: the water between the lowest and the highest level satellites saw (areas x heights, last 10 years) is a floor under the lake's capacity today, and starting capacity minus that floor is a ceiling on the silt. It needs no official full or lowest level, so it can reach dams the present correction cannot.
- Where: dams NOT already corrected (`sliced` / `measured`), starting capacity not "too large", at least 20 level/area pairs in the last 10 years, rank link of level and area at least 0.8, level range at least 2 m. Levels from 2nd to 98th percentile. If the floor is above 1.05 x the starting capacity, that capacity (or the levels) is wrong: flagged, not corrected.
- How: the model's prior as in `fuse` (tau), times the chance that the true space is at least the floor given the same reading error (normal, sigma 0.07 of capacity). One-sided: a floor far below our answer changes nothing, and silt can only go down. Nothing is tuned.
- For a survey older than the images the floor still holds, because silt only takes space away.
- Test once on every surveyed, uncorrected dam it touches (silt answer moves by over 1 %), held-out model. Adopt only if more dams get better than worse AND the mean log miss over them falls AND the median over all surveyed dams does not rise. With under 5 such dams it is reported as "not enough dams to tell" and not adopted.

## Maharashtra's official design storage: RULE (2026-12-31, written before any score)
- Source: the state's daily storage report (designed dead / live / gross storage of 138 major dams; PDFs collected by github.com/devdattaT/Maharashtra_Dam_status, MIT). `scripts/mh_design.py` links 44 app dams by place and name. The report's "storage today" is NOT read. 33 of 44 have our starting capacity within 1.5 %.
- Trap: some of its "design" figures were lowered after sonar surveys (Gangapur 160 against 216, Manjara 224 against 252, Upper Wardha 678 against 790: the register carries the same lowered figures). Silt only takes space away, so a LARGER official figure cannot be a lowered one, a smaller one can.
- (1) Usable share: where the state's gross equals our starting capacity within 1.5 % (after step 2), its live / gross replaces the register's share. The register's is impossible in places (Lower Manar 0.017 against 0.941, Kamthi Khairy 0.027 against 0.785).
- (2) Total: raised to the state's figure only where a second official source agrees: Koyna 2,980.7, Ujani 3,320.0, Urmodi 282.1 (register within 1 %), Kalamwadi 719.1 (CWC's usable 664 within 3 % of the state's 679). Lowered for one dam only, Waghur 622.6 -> 325.0: built 2007, so silt cannot explain the gap, and 622.6 would need a mean depth of 20 m over the 32 km2 seen from space.
- No surveyed dam decides this. Check on the surveyed dams whose answer moves: adopted if the mean log silt miss over them does not rise and no fewer get better than worse; reported either way.

**RESULT, Maharashtra design storage: NOT ADOPTED.** 3 surveyed dams move: Mula better (85 -> 74 against 42 MCM), Yeldari (145 -> 120 against 134) and Koyna (153 -> 247 against 174) worse; mean log over them 0.306 -> 0.344; all 82 dams: median 38.0 -> 38.3 %. A first look had passed (1 better, 1 worse) only because six dams still carried the old size in their saved files; completed, the check fails, so the step is taken out again. The figures stay in `data/official/mh_design.csv`, including plain register errors (Lower Manar's and Kamthi Khairy's usable share, Waghur's total) that a surveyed-dam check cannot settle.

**RESULT, impossible water levels (data repair, 82 surveyed dams):** silt median 38.0 -> 38.0 %, mean log 0.572 -> 0.572, no surveyed dam moved by over 1 %. All 221 dams refreshed without a problem. Meja's usable image/level pairs 204 -> 453. Meja and Bennithora lose the satellite correction, Halali gains it.

**RESULT, seen-water floor (`floor_test.py`, run once): NOT ADOPTED.** 35 dams touched, 8 surveyed: 3 better, 5 worse, mean log 0.571 -> 0.649 (Mhaswad 13.9 -> 3.0 against 45 MCM). The median over the 8 falls (49.5 -> 26.7 %), but the rule asked for more better than worse and a lower mean log.
- It flags 4 dams that seem to hold more than they were built for: Kanheinalla 6.5 x, Hipparagi 1.6 x, Thadoli 1.25 x, Bheempura 1.06 x. Their starting sizes are wrong or are the usable part only.

**Halali (gdw-1804):** the state's daily report of 29/09/2018 gives lowest 448.95 m, full 459.61 m, usable 252.13 MCM. Its same-day levels are 0.75-0.8 m under our satellite level in both 2017 and 2018, so that dam's own gap (0.78 m) is used. The register's total 278.03 x its usable share is the same 252.1, so our starting 252.8 was the usable part: 278.03 now. No survey exists there.

**Depth maps as saved, after A:** 50 surveyed dams with a capacity-matched map: median volume miss 7.3 -> 6.6 %, mean log 0.145 -> 0.148, within 10 % 31 -> 33, over 25 % off 8 -> 8. 76 of 117 maps now meet the capacity answer within 5 % (66 before).

## Stored-water records taken out of the app (2026-12-31, user's rule, not a test)
- Rule: no boat-survey record and no stored-water figure or table may be an input. This was applied without looking at any survey score.
- Found in the app: (1) the same-slice method read Chhattisgarh's level / stored-water tables; (2) lowest usable levels not published by CEA were worked out from the stored-water figures in the CWC weekly bulletins (`gap1_mddl_est.csv`). Both switched off in `ris/satsilt.py`; officially published levels stay.
- Effect: dams with the satellite correction 71 -> 26 (of 770 with a silt answer). Scores printed above this section include those records and no longer describe the app.
- STILL THERE: the base silt model is trained on CWC survey records of other dams (438 surveys; a dam's own is held out). All 770 answers rest on it, 26 of them corrected by satellites. The national-yield fallback in `ris/scene.py` also comes from those surveys, and sigma / nu / tau were set after surveys had been opened.
- User's ruling the same day: surveys may train the model (and check it), but no survey may be an input once the model is built. The silt model stays; stored-water records stay out.

## Published lowest levels in place of the ones worked out from stored water: RULE (2026-12-31, written before scoring)
- Lowest level = CEA-published, else CWC's published dead storage level (RSMS list), else none. Match: within 5 km, full level within 0.6 m, lowest level 0-150 m below full. `low_level_fix.csv` (also CWC levels) goes first.
- Check without surveys: 13 app dams have both published levels; 12 agree within 10 % of the depth, median difference 0. The odd one, Srisailam, keeps CEA's.
- Applied because it is the only official source for these dams, not because of a score. Everything else is unchanged. Scored once on all surveyed dams and reported whatever it shows.

**RESULT (run once).** 62 app dams have a CWC level. Satellite correction: 26 -> 51 dams (71 with stored-water records). 82 surveyed dams, silt median: 38.0 % with stored-water records, 43.5 % without, **40.0 %** with published levels
(mean log .572 / .640 / .612; within 10 %: 13 / 14 / 15; within 25 %: 29 / 26 / 29). Capacity median error 5.4 / 6.4 / 6.0 %, within 10 %: 60 / 53 / 56. The 23 surveyed dams corrected: 30.8 %, model alone 44.9 %.
Seven surveyed dams change against the clean version: Barna, Tandula, Bhatghar, Mani, Sathanur better; Majalgaon (4 -> 7 %) and Sriram Sagar (-40 -> -55 %) worse. These surveys had been opened before, so this is a check, not a locked test.

## Maps that hold more than the dam was built for: RULE (2026-12-31, written before any score)
- Case: our capacity answer is missing or doubtful, so nothing limits the unseen deep part, and the map holds more than the starting (design) capacity (Veeranam 188 MCM against 41).
- Rule: only the part below the lowest seen level is made shallower, in proportion, until the map holds the design capacity; it keeps at least a tenth of its depth. Nothing measured moves. Starting sizes marked "impossible" are not used as a limit.
- Physical limit, no survey needed. Checked once afterwards against the surveyed dams it touches; withdrawn if their mean log volume miss gets worse.

**RESULT (run once): KEPT.** Five surveyed dams touched: Matatila +17 -> -5 %, Konar +73 -> +18 %, Almatti +8 -> +4 %, Cumbhum +87 -> +81 %, Maithon +63 -> +63 %; mean log miss .382 -> .268. Veeranam 188 -> 60 MCM (47 of it measured).
51 of the 53 out-of-date maps are redrawn; Singur and Bargi wait for the Earth Engine quota of 1 January 2027 (the job hung on Singur).
