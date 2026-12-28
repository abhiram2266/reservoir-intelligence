# Estimating Sediment Accumulation and Storage Loss in Indian Reservoirs Without Hydrographic Surveys

*Draft v1, 2026-12-19. Every number in this draft comes from a script in `scripts/gap1/`; the source is given in
brackets. Text marked TODO still needs work.*

## Abstract
Sonar (hydrographic) surveys are the standard way to measure how much storage an Indian reservoir has lost to silt.
They are expensive and slow, and most dams have never had one. We build a survey-free method from free data:
- global dam and lake databases;
- India's national dam register;
- satellite water maps;
- ICESat-2 laser heights.

The method gives the storage left at full level and at the lowest usable level (MDDL), the silt split above and
below MDDL, and a survey-style bed and silt map for any dam. We test it against CWC sonar surveys that the model
never saw. The test lakes were locked before any choice was made.

Capacity today at full level is within 5.6 % median error (43 locked lakes). Standard practice, a national
sediment yield with the USBR area-reduction split, is within 12.5 % (p = 0.0002). The usable and bottom parts are
also better in median error (6.9 % vs 9.7 %; 31.4 % vs 34.3 %), but not significantly with 27 lakes. Silt below
MDDL has a self-identifying reliable tier with 12.4 % median error. TODO: final numbers after the write-up check.

## 1. Introduction
- **Why storage loss matters for India:** irrigation, hydropower, drinking water.
  - CWC Compendium on Silting of Reservoirs (2024).
  - Global estimates: about 7 % of storage lost per decade (Nature Sustainability 2026).
- **Why surveys are not enough:** cost, time, and coverage. Most of the roughly 6,600 dams in the national register
  have never been surveyed. The Compendium lists only a few hundred.
- **What satellites can and cannot do:**
  - Water-spread (SRS) methods measure only the band that is sometimes exposed (the live zone). They need gauge
    levels. CWC SRS studies, Dholbaha, Damsal and Patratu are examples.
  - Nothing sees below MDDL, because the dead zone is always under water.
- **Research gaps** (see `novelty_check.md`):
  1. No data-driven estimate of silt in the dead zone for unsurveyed dams.
  2. No survey-free full capacity table tested on many surveyed dams.
  3. Placement maps rely on 1960s USBR curves.
- **Contributions:**
  1. A dead-zone silt model with a reliable tier.
  2. A survey-free capacity table (full level, usable part, bottom part).
  3. A survey-style map for every dam.
  4. A strict test design: each dam's own survey is never an input, and locked lakes are tested once.

## 2. Data
| Data | Use | Source |
|---|---|---|
| CWC Compendium on Silting of Reservoirs 2024, Appendix II/IV (sonar only; SRS rows excluded) | Truth: 438 surveys of total loss, 296 of the dead/live split | CWC 2024 |
| Global Dam Watch (GDW) v1.0 | Capacity, year, catchment, lake outline | GDW |
| National Register of Large Dams (NRLD / NRSD-2025) | Live and gross storage (live share) | CWC / NDSA |
| JRC Global Surface Water occurrence 1984–2021 | Water frequency for placement | Pekel et al. 2016, via Microsoft Planetary Computer |
| Landsat 8/9, Sentinel-2 | Water outlines, area–level curves | USGS / ESA, via Planetary Computer |
| ICESat-2 ATL08 | Dry-bed heights (placement truth, depth check) | NASA NSIDC |
| SRTM / NASADEM | Bed shape above the 2000 water level | NASA |
| CWC weekly bulletins, CEA daily reports | FRL, MDDL and gauge levels | CWC, CEA |

Tools: Python, scikit-learn (HistGradientBoosting), rasterio, geopandas, contourpy. TODO: versions and citations.

## 3. Method
### 3.1 Total silt
Gradient-boosted trees (absolute loss on the log of the loss fraction) on:
- age, original capacity, catchment;
- capacity/catchment;
- year built.

Five held-out fold models are grouped by lake. A surveyed dam always gets the fold that never saw it. A running
maximum over age keeps silt from ever decreasing.

### 3.2 Silt below MDDL (dead zone)
The same model family predicts the dead-zone fill fraction. It is monotone in age. Inputs add the dead-zone size
and its share of the lake.

The dead-zone size comes from the register's own live/gross share times the GDW capacity. Subtracting register
live from GDW gross mixes two sources; see 5.3.

A reliable tier is defined by a predicted fill ≥ 0.7. It was confirmed on locked lakes.

### 3.3 Capacity table
- Full level = original − total silt.
- Bottom part = original dead − dead silt.
- Usable part = full level − bottom part.

### 3.4 Survey-style map
The silt is placed across the lake with a model learned from ICESat-2 bed rise (bed height today minus the
SRTM-2000 bed) on 71 lakes. Inputs are:
- water frequency;
- depth;
- distance along the lake;
- distance to the inlet and to the dam.

The output is a map with today's bed, a silt-thickness map, contours, spot depths and an MDDL line.

## 4. Test design
- Lakes were split once (seed 2026): 70 % EXPLORE (all choices made here), 30 % CONFIRM (locked, tested once).
- A dam's own survey is never an input. Surveyed dams use held-out fold models.
- The success rule was written before running (`gap1c_capacity_table_plan.md`): ours beats standard practice in
  median error AND on more than half of the dams.
- **Baselines:**
  - design capacity (no silt);
  - standard practice: national median yield × catchment × age, split by USBR area-reduction type I. Type I was
    the best of types I–IV on EXPLORE.

## 5. Results
### 5.1 Capacity table (locked lakes) [`capacity_table_locked_wide.py`]
| Row | n | Design | Standard | Ours | Ours better | p |
|---|---|---|---|---|---|---|
| Full level | 43 | 15.9 % | 12.5 % | **5.6 %** | 30/43 | 0.0002 |
| Usable part | 27 | 11.2 % | 9.7 % | **6.9 %** | 16/27 | 0.53 |
| Bottom part | 27 | 47.4 % | 34.3 % | **31.4 %** | 16/27 | 0.19 |

![Fig. 1](figures/fig1_capacity_table_locked.png)
*Fig. 1. Median error of capacity today on locked lakes, for each row of the capacity table.*

![Fig. 2](figures/fig2_predicted_vs_survey.png)
*Fig. 2. Capacity today at full level: estimate vs sonar survey on 43 locked lakes (log axes; grey band ±10 %).*

![Fig. 3](figures/fig3_share_within_error.png)
*Fig. 3. Share of locked lakes within a given error at full level.*

### 5.2 Silt amounts (locked lakes)
- **Total silt:** 45 % median error vs 82 % for the national average. Better on 83/120 lakes, p = 4.8e-7.
- **Dead-zone silt:** 29.7 % vs 56.7 % for standard practice (87 lakes).
  - Reliable tier: 12.4 % (n = 17) vs 34.2 %, p = 0.002.

### 5.3 What did not help (honest negatives)
| Tried | Result |
|---|---|
| Neural networks | 54 % / 37 % vs trees 50 % / 32 % (`nn_vs_trees.py`) |
| Extra clues: lake shape, dam height, hydropower use, rainfall, location, neighbours, satellite fullness (JRC, 242 lakes), whole-lake silt | No gain |
| Satellite-measured usable part, fused with the model | No gain on locked lakes |
| Learned silt placement | Equal to USBR, not better (locked rank correlation +0.151 vs +0.159) |

**Input mismatch:** GDW gross minus register live gave 45 % dead-zone error. The register share gave 38 %.

### 5.4 Error budget
Silt is the small difference of two large capacities. The model stops at about 30 % (dead zone) and 45 % (total)
with free data, but capacity today is within about 6 %.

![Fig. 4](figures/fig4_survey_style_map_bhakra.png)
*Fig. 4. Survey-style map for Bhakra, produced without a boat survey: today's bed depth and modelled silt thickness.
The dashed line is the lowest usable level. All figures: `scripts/paper/figures.py`.*

## 6. Discussion
- What the method can replace, and what it cannot:
  - It can replace routine capacity checks.
  - It cannot replace a survey for one critical dam, such as a dam-safety decision.
- **Limits:**
  - Only 27 locked lakes have the dead/live split.
  - Deep hydropower dams are over-predicted, because their dead zone stays clean.
  - The register can contain errors.
- **Future work:**
  - More surveys with the dead/live split.
  - Repeat ICESat-2 passes.
  - SWOT levels.

## 7. Conclusion
TODO.

## Novelty statement
"To our knowledge, based on searches of OpenAlex and the publisher literature" (`novelty_check.md`). A Scopus or
Web of Science check by someone with access is still pending.
