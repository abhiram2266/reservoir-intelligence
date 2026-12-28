# Facts used in the faculty deck (each with its source)

Every number on a slide must appear here first, with where it came from. Checked 2026-12-16.

## Context
| Claim | Value | Source |
|---|---|---|
| Specified dams in India | 6,628 (6,545 completed, 83 under construction) | NRSD-2025 (CWC/NDSA), parsed in data/official/nrld.parquet |
| Earthen dams | 5,663 of 6,628 (85 %) | same |
| Reservoirs in CWC sedimentation compendium | 548 (466 hydrographic survey) | CWC Compendium 2024 Vol I, PDF p.10, p.32 |
| Mean live-storage loss, hydrographic | 14.78 %, about 0.49 %/yr, 330 reservoirs | CWC Compendium 2024, PDF p.37 (Table 7) |
| Mean live-storage loss, satellite (SRS) | 11.35 %, about 0.75 %/yr | CWC Compendium 2024, PDF p.37 |

## What the system already does (RIS)
| Claim | Value | Source |
|---|---|---|
| Reservoir folders built | 776 | data/results (count) |
| Fully analysed reservoirs | 221 | data/results/*/summary.json (count) |
| Deep-part storage model vs survey | median abs error 5.4 %, bias -1.2 %, n=19 | scripts/deep_model_check.py rerun (docs/paper/draft.md) |
| Water level from shoreline vs gauge | RECHECK on final data before use | silt_eval gauge check |

## Silt from laser (ICESat-2 bed points minus SRTM 2000)
Only lakes with a REAL CWC survey (sediment.json kind == "observed"); fixed 2026-12-16 18:10 after a filter bug
(the national-yield model's text also contains "CWC surveys").
| Claim | Value | Source |
|---|---|---|
| Lakes with a real CWC survey in RIS | 81 | data/results/*/sediment.json kind=observed |
| Of those, with laser points | 77 | docs/paper/results/laser_silt_v2.jsonl |
| Measurable (enough bed + land points) | 48 | same |
| Laser silt vs survey rate | Spearman 0.54, p = 0.0001, n = 48 | same |
| Whole-lake, laser | 13 of 34 within 2x of survey; median ratio 0.99 | same |
| Laser where informative vs national-yield model | 44.4 % vs 50.0 % within 2x (n=18); overall model 45.5 % (n=77, 2.31x typical) | blend_eval.py (own survey left out) |
| Blend of the two | no gain (42.9 %) - not claimed | blend_eval.py |
| Rule (set before looking): lakes built after 1999 left out, the Feb-2000 map shows them before filling (Almatti, built 2001, read -51.7) | 5 lakes dropped: gdw-1687, 1753, 1870, 352, 6955 | scripts/silt_research/silt_chart_data.py MAX_BUILT=1999 |
| Laser silt vs survey rate, lakes built by 1999 | Spearman 0.63, p = 3.5e-6, n = 45 | same |
| Whole-lake, lakes built by 1999 | 13 of 31 within 2x; median ratio 1.30; Spearman 0.52 (p = 0.003) | same |
| Laser bed-rise vs how far a lake is above/below the national average | Spearman 0.37, p = 0.013, n = 45 | scripts/silt_research/laser_adjust.py |
| Laser shrunk toward national average (weight k learned leave-one-out, k = 0.26-0.35) | 28 lakes with positive laser: 64.3 % within 2x, typical 1.54x vs baseline 50.0 %, 2.12x; better on 20 of 28, Wilcoxon p = 0.024 (3rd variant tried) | same |
| Same, all 45 lakes (baseline where laser <= 0) | 62.2 % within 2x, typical 1.70x vs baseline 53.3 %, 1.94x; bootstrap gain +9 pts [0, 20] | same |
| PRE-REGISTERED CHECK, NASADEM map, same 45 lakes, method unchanged | rank vs survey 0.50 (p = 0.0005, n = 44); laser+national: better on 18 of 29, Wilcoxon p = 0.081 (bar was p < 0.05: NOT MET); all lakes 59.1 % vs 54.5 % within 2x, typical 1.76x vs 1.89x; k = 0.27-0.36 | docs/paper/results/laser_silt_nasadem45.jsonl, laser_adjust.py |
| Honest summary | Laser ranking of silting speed: confirmed on both maps (0.63 / 0.50, both p < 0.001). Laser correction of whole-lake volume: same direction on both maps, gain small (+5 to +9 pts) and not proven | |
| PRE-REGISTERED learned model (42/41 laser lakes, LOO) | LASER+shape beats baseline on both maps (p = 0.005 SRTM, 0.008 NASADEM): 66.7 % / 65.9 % vs 50.0 % / 51.2 % within 2x. BUT shape alone does as well (69.0 % / 61.0 %): the gain is from lake shape, not the laser | scripts/silt_research/silt_learn.py |
| Shape-only model, ALL surveyed lakes with register values (73), LOO, own survey never used | 65.8 % within 2x, typical 1.66x vs national baseline 42.5 %, 2.44x; better on 53/73, Wilcoxon p < 0.0001; small half 65 % vs 27 %, big half 67 % vs 58 % | scripts/silt_research/silt_shape81.py, docs/paper/results/silt_shape81.csv |
| Silt amount model M4 (log capacity, catchment, age, year built, capacity/catchment, state; ridge), chosen on 279 EXPLORE lakes, scored ONCE on 120 locked CONFIRM lakes | 63.3 % within 2x (78.3 % within 3x), typical 1.63x vs national average 36.7 % (55.0 %), 2.58x; better on 83/120, Wilcoxon p = 4.8e-7. Uses the dam register, not the satellite | scripts/silt_research/silt_confirm.py, docs/paper/results/silt_confirm.csv |
| Tried to lower the silt error further (EXPLORE only): location, dam height/type, WorldClim rainfall, trees | none helped: median % error 47-50 % vs 49 % for M4. M4 kept | scripts/silt_research/silt_explore2.py |
| M4 plain % error on 120 locked lakes | median 45 % (national average 82 %); 54 % of lakes within 50 %; total over 120 lakes +25 % (national -13 %) | docs/paper/results/silt_confirm.csv |
| Bhakra whole-lake | 39.8 MCM/yr (90 % range 20-70) vs CWC 42.5 (2022 survey); bed raised 2.3 m (1.2-4.0) since 2000 | laser_silt v2, data/results/gdw-1666/sediment.json |

## Pending (fill only when runs finish)
- Shoreline-trend silt on held-out lakes (Hirakud gdw-336, Pong gdw-315, Gandhi Sagar gdw-325, Rengali gdw-7434).
- Leak test with lake-fullness correction (4 failed, 7 healthy dams).
