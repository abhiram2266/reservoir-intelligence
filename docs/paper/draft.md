# Dam health from space for every Indian reservoir: survey-free sedimentation and seepage monitoring from free satellite data

*First draft, 2026-12-15. All numbers are preliminary unless stated otherwise. Numbers in [square brackets] are placeholders still to be computed. Citations marked [verify] are known to us only from abstracts, snippets or reference lists and must be checked before submission.*

---

## Abstract

India has more than 5,000 large dams. Its reservoirs lose about 0.5-0.75% of their storage to sediment every year, yet most of them have been resurveyed once or never, because hydrographic surveys are slow and costly. Satellites already map reservoir water extent well, but existing satellite capacity surveys still need the dam's own gauge levels, and no satellite sees the part of the reservoir that is always under water. We present an open, fully free-data workflow that monitors two aspects of dam health for any Indian reservoir: (A) storage lost to sediment, and (B) signs of seepage below earthen dams.

For (A), water extent from Landsat (1988-2026) and Sentinel-1/2 is converted to water level without gauges, by reading the SRTM height of the first dry ring of pixels around the lake, restricted to steep banks where sediment does not settle. Area-level curves are built for each decade, and the volume difference between eras inside the common level band gives the storage lost there, with bootstrap intervals. The always-wet deep part is modelled as a power-law basin reaching the riverbed, set by dam height. SWOT lake levels (2023 onward) and new scenes update the curves monthly. Official gauges and CWC hydrographic surveys are used only for validation.

Preliminary results: the shoreline-DEM level agrees with the dam gauge to a median of [~0.2] m (r = [0.995], n = [12], one reservoir; national test running). SWOT levels for [714] reservoirs agree with CWC weekly gauges to a median scatter of [0.13] m (n = [93]). With the deep part added, total capacity agrees with 19 CWC resurveys to a median absolute error of 5.4% (worst case 29%; rerun 2026-12-15). Era-difference sediment volumes against [N] CWC resurveys: [median error X%, Y% within a factor of 2], compared with a factor of 2.3-2.6 for a national sediment-yield baseline.

For (B), we compare dry-season greenness and moisture (Sentinel-2 NDVI, NDMI) in a 30-250 m strip below the dam toe with a 400-1,500 m downstream control ring, and test this on [28] documented Indian seepage and failure cases from 2016-2026. [Seepage result: detection rate, false alarms, lead time.]

We also report the alternatives that did not work: ICESat-2 repeat-track floor change, satellite suspended-sediment models at monsoon concentrations, and removing catchment behind upstream dams. All code and per-reservoir results are released.

**Keywords:** reservoir sedimentation; capacity loss; Landsat; SRTM; waterline; SWOT; ICESat-2; dam safety; seepage; India

---

## 1 Introduction

Reservoirs store water for irrigation, drinking, hydropower and flood control. Every reservoir also traps sediment, and each cubic metre of sediment is a cubic metre of storage lost. In India the Central Water Commission (CWC) compiles resurvey results in its *Compendium on Sedimentation of Reservoirs in India* (CWC, 2024). It covers 548 reservoirs. In the 330 reservoirs resurveyed by hydrographic survey, the mean loss of live storage is 14.8%, or about 0.49% a year. In the 71 usable reservoirs surveyed by satellite remote sensing (SRS), the figures are 11.4% and 0.75% a year (CWC, 2024). Older summaries give a similar picture: 23 reservoirs studied by the National Institute of Hydrology lost between 0.03% and 0.95% a year, with a mean near 0.5% a year (Jain & Jain, 2011). At these rates a reservoir built in the 1970s has already lost a quarter of its storage.

The problem is measurement. Hydrographic surveys need boats, echo sounders and survey crews. They take months per reservoir, and most Indian reservoirs have been surveyed once or never. The Compendium covers 548 reservoirs, a small share of the more than 5,000 large dams in the National Register of Large Dams [verify count and cite NRLD]. Many surveys are decades old.

Satellite capacity surveys (the CWC "SRS" method) are cheaper. They map the water-spread area on many dates, take the water level on each date from the dam's gauge records, and integrate area over level to get the volume between the lowest and highest levels observed (CWC, 2024; Jain & Jain, 2011; Goel et al., 2002). This has two well-known limits:

1. **It needs gauge levels.** Gauge records exist for the large, centrally reported reservoirs, but often not for older years or for smaller dams. They are also not always easy to obtain.
2. **It is blind below the lowest observed water level.** Sediment in the always-wet deep part, which includes the dead storage, is not seen. CWC lists this limit, together with clouds and steep narrow valleys (CWC, 2024, Section 3.2.3).

Dam health also involves more than sediment. Seepage through or under earthen embankments is a common precursor of failure. Recent Indian examples include Tiware (Maharashtra, 2019), where villagers reported leaks before the breach, and Luti (Chhattisgarh, 2025), where seepage was reported for about two years before the breach (Section 4.6; case list in Supplement S2). Dam safety inspections under the Dam Safety Act 2021 should catch such signs, but inspection coverage of small and old earthen dams is uneven.

This paper asks a practical question: **using only free data, how much of a dam's health can be monitored from space for every reservoir in a country, and how accurate is it against independent ground truth?** We focus on two parts:

- **(A) Storage loss to sediment, without surveys or gauges.** We (i) read the water level from the shoreline on a free DEM, so that the full Landsat archive (1988-2026) can be used without gauges; (ii) build area-level curves for each era and difference them; (iii) model the unseen deep part; and (iv) update the result monthly with SWOT levels and new scenes.
- **(B) Seepage screening below earthen dams.** We look for unusually green or moist ground just below the dam toe in the dry season, compared with nearby ground further downstream.

Our contributions are:

1. A gauge-free, national-scale workflow combining shoreline-DEM levels, era hypsometry and a deep-part model. Each element exists in the literature (Section 2); the combination, the independence from gauges and the national validation are new.
2. A validation that uses CWC hydrographic resurveys and official gauge data only as independent truth, never as inputs, with null tests.
3. An explicit treatment of a bias that, as far as we know, has not been stated before: sediment deposited on the shoreline after the DEM was acquired can cancel the sediment signal. We address it by restricting level reading to steep banks.
4. A first test of satellite seepage screening against a compiled list of documented Indian seepage and failure cases.
5. An honest record of alternatives that did not work.

---

## 2 Related work and gap

### 2.1 Water level from the shoreline and a DEM

The idea that a shoreline is a contour line is well established. In coastal science it is used in reverse: Landsat waterlines with modelled tide heights build intertidal DEMs for all of Australia (Sagar et al., 2017 [verify]; Bishop-Taylor et al., 2019a). Sub-pixel waterline extraction improves accuracy over whole-pixel edges (Bishop-Taylor et al., 2019b).

For reservoirs, several studies read the level as the DEM height along the shoreline. Pipitone et al. (2018) did this for one Sicilian reservoir with Landsat, ASTER and SAR shorelines (r² = 0.95-0.97 against the gauge). Park et al. (2020) used the slope-corrected mean DEM height of Sentinel-1 shoreline points over six case studies (about 10% error). Duong-Nguyen et al. (2020, preprint) reported 0.93 m mean error at three reservoirs. Pan et al. (2013) [verify] built area-to-level rating curves from SRTM. A Kapchagay study (2020) [verify authors] used Landsat shorelines and SRTM to monitor filling. Ragettli et al. (2022) took the median height of a UAV DEM along Landsat and Sentinel-2 shorelines at one ungauged West African lake, reached about 25 mm internal consistency, and used "shoreline elevation anomalies" to map local deposition. Avisse et al. (2017) monitored storage at six ungauged Jordanian reservoirs from Landsat area and a corrected DEM (NRMSE 10-16%).

None of these studies uses shoreline levels to estimate sedimentation.

### 2.2 Sedimentation from multi-date area-level curves

The Indian SRS method (CWC, 2024; Jain & Jain, 2011; Goel et al., 2002; Jain et al., 2002 [verify]; Manavalan et al., 1993; Foteh et al., 2018) and recent Indian case studies (Dholbaha, Chohal, Upper Godavari, Kadana; authors to verify) all take water levels from dam records. In paired comparisons, SRS live capacity agrees with hydrographic surveys to within about ±4% when enough dates are available (Jain & Jain, 2011). Annual rates are less certain, and SRS rates tend to be higher than hydrographic ones (CWC, 2024). The Idukki SRS of 2003 even gave a capacity higher than the original, because cloud-free scenes covered only 61.5% of the live zone (CWC, 2020).

Outside India, Yao et al. (2023) combined Sentinel-2 water areas with daily gauge levels at eight US reservoirs and recovered sedimentation rates within 0.05% of capacity per year of USBR surveys. They tested simulated altimetry as a gauge-free option but did not apply it. A DEM-based study of the Aswan High Dam reservoir [verify authors] found about 12% storage loss over 1964-2013.

### 2.3 Global bathymetry and storage products

Global products such as GRSAD (Zhao & Gao, 2018), the Global Reservoir Bathymetry Dataset (Li et al., 2020), GRS (Li et al., 2023), ReGeom (Yigzaw et al., 2018), GLOBathy (Khazaei et al., 2022), 3D-LAKES (2025, [verify authors]), GloLakes (Hou et al., 2024) and a new global hypsometric dataset (Nguyen et al., 2026) give area, depth or storage curves. All of them treat the curve as **static**. Nguyen et al. (2026) list the missing sedimentation as a limitation. Global estimates of sedimentation come from surveys plus upscaling or machine learning (Yao et al., 2023 in *Science*; GRILSS, 2025; Liu et al., 2026 [verify, press summary only]), not from per-reservoir satellite measurement.

### 2.4 The gap

We found no published study that (i) reads gauge-free water levels from a static DEM along shorelines, (ii) applies this across a multi-decade Landsat archive, (iii) builds era-wise area-level curves from these levels to measure capacity loss, and (iv) validates the result against independent hydrographic surveys at national scale. The single elements exist; the combination does not. We also found no published statement of the DEM-epoch bias described in Section 5.3, which is specific to this combination.

For seepage, satellite and airborne thermal and moisture methods for embankment monitoring exist [literature review for Part B still to be done; see TODO]. We are not aware of a test against a national list of documented cases using free optical data.

---

## 3 Data

All inputs are free. Table 1 lists them. Official gauges and surveys are used **only for validation**.

**Table 1. Data sources.**

| Data | Period | Use | Role |
|---|---|---|---|
| Landsat 5, 7, 8, 9 Collection-2 Level-2 surface reflectance | 1988-2026 | Water extent; shoreline | Input |
| Sentinel-2 L2A | 2015-2026 | Water extent; seepage indices (NDVI, NDMI); scene classification | Input |
| Sentinel-1 GRD (SAR) | 2015-2026 | Water extent under monsoon cloud | Input |
| JRC Global Surface Water | 1984-2021 | Filling cloud gaps; water-frequency masks | Input |
| SRTM 1-arc-second DEM (Feb 2000) | static | Shoreline height; bank slope | Input |
| Copernicus GLO-30 / NASADEM / FABDEM | static | DEM ensemble (planned) | Input / uncertainty |
| ICESat-2 ATL08 (land) and ATL13 (inland water) | 2018-2026 | Exposed-bed heights; levels; repeat-track test | Input / check |
| SWOT L2 HR LakeSP via Hydrocron, matched through the SWOT Prior Lake Database | 2023-2026 | Water levels | Input |
| DAHITI altimetry | 1990s-2026 (varies) | Water levels where available | Input |
| GloFAS v4 river discharge (Open-Meteo) | 2024-2026 | Daily inflow for monthly updating | Input |
| CHIRPS / Open-Meteo rainfall | varies | Catchment rainfall | Input |
| Global Dam Watch v1.0 | static | Dam list, outlines, dam height, catchment | Input |
| OpenStreetMap dam lines | static | Dam wall location for seepage zones | Input |
| CEA daily reservoir reports | 2017-2026 | Daily official level and live storage, ~31 reservoirs | **Validation only** |
| CWC weekly reservoir bulletins | [years] | Weekly official level, ~150 reservoirs | **Validation only** |
| CWC Compendium 2024 | to 2023 | Hydrographic and SRS resurvey losses, 548 reservoirs | **Validation only** |
| News, state dam-safety and NDSA reports | 2016-2026 | Seepage and failure cases (28 dams) | **Validation only** |

[TODO: proper data citations for Landsat, Sentinel, SRTM, ICESat-2, SWOT, GloFAS, JRC GSW, Global Dam Watch, CHIRPS.]

**Reservoir sample.** [N] Indian reservoirs from Global Dam Watch with a water area of at least [X] km². Of these, [714] have a SWOT Prior Lake Database match; [93] have CWC weekly levels and [28] have CEA daily levels on the same days as SWOT; [399] have CWC survey results usable for the sediment-yield baseline; and [N_survey] have a resurvey whose date window overlaps two of our eras (the main sediment validation set).

---

## 4 Methods

The workflow runs for every reservoir in the catalogue with the same settings. Where a step cannot run (for example no steep banks, or too few clear scenes), a stated fallback is used and the result is labelled as such. Every output carries one of four labels: **Observed** (official data), **Satellite** (measured from satellite data), **Modelled**, or **Projected**.

### 4.1 Water extent

For each clear Landsat or Sentinel-2 scene, water is mapped with the Modified Normalised Difference Water Index (MNDWI = (green - SWIR1)/(green + SWIR1)). Pixels flagged as cloud, cloud shadow or cirrus in the QA band are removed. The reservoir zone is the largest water extent connected to the catalogue outline (within 30 km), over ground no higher than the full reservoir level plus 3 m. This matters: catalogue outlines are often drawn at a lower level (for Hirakud, 499 km² against about 740 km² at full level), which would otherwise cap the measured area. Cloud gaps are filled from the JRC water-occurrence history: a hidden pixel is called water if it is wetter, historically, than the visible shoreline on that date.

We tested several threshold rules against near-same-day Sentinel-2 and Landsat pairs and against official storage (Table S1). A per-scene adaptive (Otsu) threshold on MNDWI gave the smallest median area error ([1.2-1.3]% over [28] reservoirs, preliminary), compared with [1.5]% for a fixed MNDWI > 0 and [3.7]% for NDWI > 0. Dynamic World labels alone did much worse ([6.5]%). Under monsoon cloud, Sentinel-1 SAR is used from 2015 onward [method detail to add].

### 4.2 Gauge-free water level from the shoreline on steep banks

For each clear scene, the largest connected water body is taken as the lake. The **first dry ring** is the set of land pixels that touch the lake, excluding any pixel within two pixels of a cloud or shadow mask. Scenes with more than 20% masked pixels, or fewer than 200 ring pixels, are rejected.

Each ring pixel is given its SRTM height and the local ground slope (from SRTM cells about 60 m apart). The level on that date is then read from the ring heights with a robust statistic. We tested several: the median, the 10th and 25th percentiles, and the mean of the 5th-15th percentile band. The final rule uses **only steep ring pixels (slope ≥ 8%)** and takes the mean of their 5th-15th percentile band (at least 50 steep pixels needed). The reasons are:

- On gentle banks, a 30 m pixel spans a large height range, and wet-dry mixing shifts the edge by whole pixels.
- On gentle banks, the bed may have risen through sedimentation since February 2000. This biases the level low and cancels the sediment signal (Section 5.3).
- A low percentile, rather than the median, guards against ring pixels on vegetation or structures, which read high on a C-band surface model.

Three further rules apply:

1. SRTM flattened water surfaces in February 2000. Levels at or below the February-2000 water stage therefore read the flat lake surface, not the bank. We detect this as a pile-up of identical levels (one rounded value holding at least 15% of scenes) and drop all scenes within 0.5 m of it.
2. A constant offset between SRTM (EGM96) and the local gauge datum does not affect volume differences between eras, so the sediment result does not depend on it. For comparison with official tables only, the offset is estimated as the median gauge-minus-satellite difference and reported separately.
3. In the pipeline version, ring points are pre-selected on stable banks per 1 m height band, excluding inlets and pixels where the JRC water frequency has fallen (a sign of deposition) ("stable-bank points").

A reservoir's shoreline levels are used only if they pass an accuracy gate against whatever reference levels exist (gauge, SWOT or altimetry within ±1 day): median error ≤ 1 m and at least 60% within 1 m. Narrow steep gorges can fail this gate (for example Idamalayar, median 1.85 m). Such reservoirs are flagged, and only SWOT or altimetry levels are used for them.

### 4.3 Era hypsometry and sediment volume

Scenes with a level and an area are grouped into eras of 10 years (sensitivity: 5 and 15 years). An era is kept if it has at least 12 scenes. For each era, a monotonic (isotonic) area-level curve A_e(z) is fitted. This makes no shape assumption other than "area does not shrink as the level rises".

For two eras, the **common level band** [z_lo, z_hi] is set as the overlap of the 10th-90th percentile level ranges of both eras, and must be at least 1 m thick. The volume held in that band is

V_e = ∫ A_e(z) dz over [z_lo, z_hi],

and the storage lost to sediment in the band between eras is ΔV = V_old - V_new, with the rate ΔV / (mean year of new era - mean year of old era).

Uncertainty comes from bootstrapping the scenes of each era (300 resamples). We report the 5th-95th percentile range of ΔV. A loss is called "detected" only if the 5th percentile is above zero. The **minimum detectable change** for each reservoir is the half-width of this range. [Planned additions: bootstrap over the level statistic, the water threshold and the DEM (SRTM vs GLO-30 vs FABDEM), so that the interval reflects method choices as well as scene sampling.]

Two points about what ΔV measures:

- It measures loss **inside the band only**. Sediment below z_lo, or above z_hi, is not included. To compare with a survey, we compare like with like (Section 5.1), or we add the deep-part model (Section 4.4) and say clearly that the total is then partly modelled.
- Because the volume is integrated over level, a constant level offset in both eras cancels out. A level offset that differs between eras does not cancel (Section 5.3).

### 4.4 The deep part (below the lowest observed water)

No optical or radar satellite sees the bed that is always under water. Total capacity, needed for comparison with gross-capacity surveys and for the depth map, requires a model of this part.

Let z_low be the lowest observed level, A_low = A(z_low) the area there, and s = dA/dz the slope of the measured curve at z_low. The riverbed at the dam is estimated from the catalogue dam height H:

z_bed = FRL + f - H,

with an assumed freeboard f = 3 m (crest above full level). Below z_low the area follows a power law reaching zero at the riverbed:

A(z) = A_low · ((z - z_bed) / (z_low - z_bed))^p,

with the exponent chosen so that the curve leaves z_low with the measured slope: p = max(s·(z_low - z_bed)/A_low, 1). The lower bound p ≥ 1 stops the basin from being "fatter" than a straight line. The deep volume is the integral of A(z) from z_bed to z_low (or to MDDL, if lower).

Fallbacks, in order, when the dam height is missing or inconsistent: (i) the 3D-LAKES L2 curve shifted to match our curve's observed part; (ii) a straight tangent from z_low to zero area. The deep part is always labelled **Modelled**.

For maps, always-wet pixels are ranked by distance from the shore, blended with closeness to the dam (weight 0.35), and matched to the deep-part curve. The map then holds exactly the volume the curve holds.

**Measured-volume cap.** A survey rate carried forward for decades can predict more loss than physically possible. The space between the lowest and highest water seen today is certainly still there. We therefore cap the cumulative loss at original capacity - 0.9 × (satellite-measured volume above z_low). The factor 0.9 allows for the satellite volume being a few percent high.

### 4.5 Monthly updating with SWOT and new scenes

From 2023, SWOT measures lake heights directly. For each reservoir, the SWOT Prior Lake Database (PLD) lake is found once: by GRanD id where the PLD has one, else by largest overlap with the reservoir outline. All of India is in one PLD basin file (about 240 MB). Daily heights are then fetched from the Hydrocron service without a login. Only quality flags 0-1 are kept, and outliers are removed with a ±16-day consistency check (minimum tolerance 1 m).

Different level sources (SWOT, DAHITI, shoreline-DEM, uploads) use different height references. They are aligned by the median difference on common days, which requires at least 5 common days; otherwise a source is kept apart and flagged.

Each month the pipeline:

1. adds new Landsat and Sentinel scenes and SWOT heights;
2. updates the current-era curve and the live capacity between MDDL and FRL;
3. compares the current-era curve with the previous era (Section 4.3);
4. produces a daily inflow and sediment-inflow estimate. GloFAS discharge at the river inlets is passed through a sediment rating curve, mud = a·Q^b with b = 1.8, where a is set so that the yearly total equals the measured (or, without a measurement, modelled) loss rate. Trapped mud follows Brune trap efficiency, with a dry density of 1.2 t/m³.

The daily split is a model; only the yearly total is anchored to a measurement. It is labelled as an estimate.

Where no era difference is available, the fallback loss rate is the catchment area multiplied by the median sediment yield of all CWC surveys in India (about 5.7 ha-m per 100 km² per year), with the interquartile range as the uncertainty. This is the "national-yield baseline" in Section 6.

### 4.6 Seepage screening below earthen dams

Water seeping through or under an earthen dam keeps the ground just downstream wet in the dry season, when the land around it is dry. Wet ground is often greener and has a higher shortwave-infrared moisture signal.

For each dam we take the dam line from OpenStreetMap. The downstream side is the side away from the water centroid of the first clear post-monsoon Sentinel-2 scene. Two zones are drawn on the downstream side:

- **Toe strip:** 30-250 m from the dam line.
- **Control ring:** 400-1,500 m from the dam line, on the same side.

For every Sentinel-2 L2A scene from January to May with less than 40% cloud, we keep only pixels classed as vegetation or bare soil in the scene classification layer. This removes water, the river channel, cloud and shadow. A scene is kept if the toe zone has at least 10 such pixels and is at least 70% valid, and the control has at least 30. We compute the median NDVI and NDMI (= (NIR - SWIR1)/(NIR + SWIR1)) in each zone. The **seepage signal** is the toe-minus-control difference, ΔNDVI and ΔNDMI, summarised per dry season.

A dam is flagged if [rule to be set on the training cases, e.g. ΔNDMI in the top X% of all earthen dams of similar climate, or a rising trend over ≥ 2 seasons].

The test set is 28 Indian cases from 2016-2026 compiled from news, SANDRP, state dam-safety and NDSA reports (Supplement S2). Each case is graded:

- **A:** seepage reported months or years before a failure or major repair (Tiware, Luti, Mahim-Kelwa, Mid Manair, Annaram, Gorakallu, Bargi canal);
- **B:** chronic or long-running seepage;
- **C:** sudden events or failures without a seepage warning (Annamayya, Pincha, Peddavagu, Karchul, Medigadda), used to check false positives and false negatives;
- **K:** weak controls (dams not flagged in the Gujarat 2024-25 dam-safety report, such as Ukai and Dharoi, and the right bank of Mid Manair as a within-dam control).

Cases with leaks inside masonry or galleries (Mullaperiyar, KRS, Servalar, Bargi dam gallery, Machhu-2) are not expected to show a surface signal and are reported separately.

---

## 5 Validation design

### 5.1 What is compared with what

**Table 2. Validation pairs.** No validation data enters any estimate.

| Our quantity | Truth | Match rule | Metrics |
|---|---|---|---|
| Water area | Near-same-day Sentinel-2 vs Landsat; area implied by official storage and curve | Same day (±1 day) | Median and 90th-percentile % error |
| Shoreline-DEM level (4.2) | CEA daily gauge; CWC weekly gauge | Same day (daily), ±3 days (weekly) | Median \|error\| after offset, 90th percentile, r, % within 1 m; by era (pre/post 2000), slope class, sensor, season |
| Level from area via curve | CEA daily gauge | Same day | Median \|error\| |
| SWOT level (4.5) | CWC weekly; CEA daily | Same day / ±3 days | Median scatter after offset |
| Live capacity today | CWC latest hydrographic survey (live) | Same level band (MDDL-FRL) | % difference |
| Gross capacity (with deep part) | CWC resurvey gross capacity | Same date window | Median \|error\|, bias, worst case |
| Era loss ΔV in the common band | CWC hydrographic resurvey loss, prorated to the band and the era window | Same band and window, where the survey's curve allows | % error, factor error, Bland-Altman, Spearman rank |
| Loss rate | CWC resurvey rate | Same window | Same as above |
| Seepage flag | Graded case list | Signal before the reported date | Hit rate (A/B), false alarm rate (C/K), lead time |

Matching windows matter. A CWC survey gives the loss between the original survey (often the 1950s-1980s) and the resurvey date, while our eras start in 1988. We therefore compare **rates** for overlapping windows where possible, and otherwise compare our satellite rate with the long-term survey rate, noting that the two need not agree (for example where upstream dams were built in between, as at Mettur).

### 5.2 Null and placebo tests

- **Natural lakes and stable reservoirs.** Run the full method on natural lakes and on reservoirs with negligible recorded silting. ΔV should be about zero.
- **Synthetic loss.** Lift a known volume into the DEM-derived hypsometry of the newer era, regenerate synthetic scenes, and check that the method recovers it (scratch tests exist; [results to report]).
- **Sensor swaps.** Compare near-simultaneous L5/L7 (1999-2011) and L7/L8 (2013-2022) pairs. A sensor change between eras must not create a fake loss.
- **Seepage controls.** Run the seepage method on dams with no reported problem, and on the non-leaking side of a leaking dam.

### 5.3 The shoreline-deposition bias, and how steep-bank filtering addresses it

This is the most important risk to the method.

Suppose that in some part of the reservoir the bed in the fluctuation zone has risen by Δz since February 2000, when SRTM was flown. When the true water level is H, the shoreline in that part sits where the **old** DEM height is H - Δz. A shoreline level read there is therefore biased low by about Δz. The (level, area) pair then falls back onto the old DEM's hypsometry, and the sedimentation signal is partly or fully **cancelled**. The same problem acts in reverse for scenes before 2000.

The effect is strongest in deltas, tails and shallow arms, which is exactly where most sediment settles. It is weakest on steep, rocky banks and near the dam, where little sediment settles and where a small rise in the bed moves the shoreline very little horizontally.

Our design addresses this in three ways:

1. **Steep-bank filtering.** Levels are read only from ring pixels with slope ≥ 8% (Section 4.2), and in the pipeline only from stable-bank points excluding inlets and areas of falling water frequency.
2. **Low-percentile statistic.** This is less sensitive to deposition, which raises the bed (pulling the old-DEM reading down) only in some segments.
3. **Explicit checks.** We will show (a) level error against the gauge before and after 2000, (b) that removing delta and tail segments does not change the levels, and (c) a map of shoreline elevation anomalies (ring height minus scene level), following Ragettli et al. (2022). Positive anomalies mark deposition. They are excluded from the level estimate and kept as an independent deposition map.

A residual bias would make our losses **too small**, not too large. That is the safer direction for a monitoring product, but it must be quantified ([TODO: synthetic test with injected deposition on gentle banks]).

### 5.4 Other error sources

- **SRTM vertical error** is about 9.7 m RMSE in absolute terms and grows with slope (Mukul et al., 2017). Our method relies on relative consistency around one shoreline, and a constant offset cancels.
- **Canopy** on the bank biases a C-band surface model high; we plan to mask tree cover.
- **Mixed pixels** at the shoreline (Manavalan et al., 1993); sub-pixel contouring (Bishop-Taylor et al., 2019b) is planned.
- **Landsat 7 SLC-off gaps**: levels use only valid ring pixels.
- **Drawdown farming** in the fluctuation zone changes the water index (Jain & Jain, 2011; Yao et al., 2023).
- **Monsoon cloud** removes most optical scenes at high stages; this is why Sentinel-1 is used from 2015.

---

## 6 Results

*All results in this section are preliminary.*

### 6.1 Water extent

Median area error against near-same-day reference areas was [1.2-1.5]% across [28] reservoirs for the MNDWI-based rules, with the adaptive threshold best (Table S1). The 90th-percentile error was [5-8]%. [Figure 2: example water masks and area time series 1988-2026.]

### 6.2 Water levels

**Level from area via the current curve.** On the same days as the official gauge, the level read from the satellite area through the fitted curve had a median absolute error of **0.34 m at Mettur, 0.16 m at Rihand and 0.20 m at Bhakra**. At Mettur, the stable-bank shoreline method over 871 matched days gave a median of 0.28 m with 89% within 1 m. In a strict out-of-sample test (reference period 2021-26, tested on 2016-20) it gave 0.34 m with 92% within 1 m. Gauge readings reported in news items from 2007 agreed within 0.3-0.6 m.

**Shoreline-DEM level (gauge-free).** In the first test at Gandhi Sagar, the steep-bank shoreline level agreed with the CEA gauge to a median absolute error of **about 0.2 m, r = 0.995, n = 12** after removing a constant datum offset. This compares well with published SRTM-class results (Pipitone et al., 2018, r² = 0.95-0.97; Park et al., 2020, about 10% error; Duong-Nguyen et al., 2020, 0.93 m), but n = 12 at one reservoir is small. A test over [N] reservoirs and [n] matched days is running. [Table 3: per-reservoir level errors by statistic (median, p10, steep b10) and by slope class; pass rate of the accuracy gate.]

**SWOT levels.** SWOT Prior Lake Database matches were found for **714 Indian reservoirs**. Against CWC weekly gauges the median scatter after offset was **0.13 m (93 reservoirs)**, and against CEA daily gauges **0.25 m (28 reservoirs)**. [Figure 3: SWOT vs gauge scatter; offset distribution.] The larger CEA figure may reflect the different reservoir set and the stricter same-day matching. [Check.]

### 6.3 Live capacity today

At Mettur, satellite live storage today is 2,213 MCM (bootstrap range 2,205-2,219) against 2,206.6 MCM in the CWC 2021 hydrographic survey (+0.3%). Across the reservoirs with a resurvey in the national table, the difference ranges from about -10% to +7% for most reservoirs. One clear outlier, Rihand at -32%, is under investigation (datum and zone). [Table 4: full national live-capacity table; median |difference| = [X]%.]

### 6.4 Gross capacity with the deep part

Against **19 CWC resurveys** of gross capacity (`scripts/deep_model_check.py`, rerun 2026-12-15 on the current curves):

- the production model (stored deep part) has median absolute error **5.4%**, median bias **-1.2%**, worst case **29.1%** (Nagarjuna Sagar);
- a straight tangent extension gives **6.7%**, bias **-5.8%**, worst **26.7%** (n = 19);
- the dam-height power law alone gives **5.7%**, bias **+2.2%**, worst **29.1%** (n = 17; two reservoirs lack a dam height).

An earlier run on older curves gave 8.2% to 6.4% and a worst case of 63% to 20%; the gap narrowed after the national re-measurement improved the measured curves.

[Figure 4: survey vs satellite gross capacity, both deep-part models.] The deep part is a model and is labelled so. The improvement shows that dam height is a useful constraint, but the remaining bias is still negative, meaning total capacity is still slightly underestimated.

### 6.5 Sediment volume from era differences

[Main result, to be filled: era ΔV and rate for [N] reservoirs with shoreline-DEM levels; comparison with CWC resurvey rates for the overlapping windows; Bland-Altman; fraction "detected"; minimum detectable change.]

One worked example: at Mettur, with gauge-calibrated stable-bank levels, the eras 1990-96, 1997-2006, 2007-16 and 2017-26 over 215-241 m showed only 7-22 MCM lost since the 1990s (about 0.2-2.6 MCM a year), compared with a long-term survey average of about 5 MCM a year since 1934. Our reading is that most of the 440 MCM loss happened before the 1990s, and that large upstream dams built in 1974-1982 (Kabini, Hemavathy, Harangi) now trap much of the sediment. This is a hypothesis, not a result: the era loss covers only the band 215-241 m, and the survey loss covers all depths.

**Baseline for comparison.** The national-yield model (catchment area × median CWC yield) was tested against **399 CWC surveys**. It is typically off by a factor of **2.3-2.6**, with only **39-44% of reservoirs within a factor of 2**. Any satellite method must clearly beat this to be useful. [Statement of whether it does.]

**Measured-volume cap.** Carrying a survey or modelled rate forward without a check produced physically impossible losses at 21 reservoirs. Capping the loss by the satellite-measured remaining space corrected all 21. For example, Nizam Sagar went from **94% lost to 38%**. [Check the 38% against its latest survey.]

**Bed change.** At Mettur, bed change between 1997-2006 and 2017-26 in the drawdown zone was about net zero over 98 km², after a stable-bank correction of 0.19 m. 122 of 146 "high-deposition" cells lie near the inlets. [Figure 5: deposition map with shoreline anomalies.]

### 6.6 Seepage screening

Runs have started on three A/B cases (Gorakallu, Mahim-Kelwa, Mid Manair); results are not yet available. [Table 5: per-case ΔNDVI and ΔNDMI by dry season, with the reported seepage date marked. Figure 6: time series for the best A cases and their controls. Summary: hit rate on A/B cases [x/y], false alarms on C/K cases [x/y], median lead time [months].]

Expected difficulties, to be checked:

- irrigated fields and canals just below many dams can mimic seepage;
- many toe strips are narrow relative to 20 m pixels;
- Mahim-Kelwa (dry-season leak, pre-monsoon 2021 to January 2022) is the clearest test because the leak was active in the dry season.

---

## 7 Negative results and limitations

### 7.1 Tested alternatives that did not work

We report these so that others do not repeat them, and because they explain the design.

1. **ICESat-2 repeat-track floor change.** We paired dry-bed ATL08 ground points on the same reference ground track from different years (within 20 m, flat terrain, slope < 5%), inside the reservoir footprint, with dry land outside as a control. The aim was to measure the floor rising directly. Control land showed near-zero change, as expected. However, the floor rates did not rank reservoirs in the same order as the CWC survey rates: **Spearman ρ = -0.03 (n = 31)**. Most reservoirs had few pairs, and wet mud, crops and vegetation on the exposed bed probably dominate the decimetre-scale signal. ICESat-2 remains useful as a check of the bed height (median absolute error against our bed map about [1.0] m, preliminary) but not for measuring sediment rates.

2. **Satellite suspended-sediment concentration (SSC).** We retrained an open global Landsat SSC model (Prum, 2025, Zenodo 18011590 [verify]) on its published data with its published settings. On its held-out test set, it underestimated SSC above 300 mg/L by a factor of about **0.4**. In Indian rivers, most sediment arrives in July and August at high concentrations, exactly where the model fails. On top of that, there are only about **0.4 clear scenes per year** in July and August. SSC from optical satellites cannot give a sediment inflow budget for Indian monsoon reservoirs. This is why the inflow step (4.5) anchors its yearly total to measured storage loss rather than to SSC.

3. **Removing catchment behind upstream dams.** Upstream dams trap sediment, so we tested computing the sediment-yield baseline on the catchment area not controlled by an upstream dam. This gave **no gain** in agreement with CWC surveys. Possible reasons: catalogue gaps in small upstream dams, unknown dam dates relative to survey windows, and passing of fine sediment through upstream reservoirs.

### 7.2 Limitations

- **Live zone only for the measured part.** Era differences measure loss only within the common level band. Deep sediment is modelled, not measured, and total losses including the deep part are partly modelled.
- **Steep, narrow valleys.** Few gentle banks means a small area change per metre of level, so area-based methods are weak there (as CWC also notes). Some gorges also fail the level accuracy gate.
- **Gentle, featureless reservoirs.** Too few steep banks may be available for the level. The fallback (all ring pixels with a low percentile) is more exposed to the deposition bias.
- **SRTM epoch and flattening.** Levels below the February-2000 stage cannot be read from SRTM. Other DEMs have other epochs. A DEM ensemble is planned but not yet done.
- **Datum.** Offsets between SRTM and gauge datums are estimated per reservoir and do not affect era differences. They do affect comparisons with official tables.
- **Validation sample.** The gold-standard sample (CWC resurveys whose windows overlap our eras) is small and biased toward large, centrally reported reservoirs.
- **Dam height** in the catalogue can be wrong (for example Tiware: Wikipedia gives 79.8 m, other sources suggest about 28 m). The deep-part model depends on it.
- **Seepage.** Optical indices can be fooled by irrigation, canals, ponds and natural springs. Leaks inside masonry or galleries are invisible. Our case list comes from news and reports and is incomplete; controls are weak ("no problem reported" is not "proven dry"). The method is a screening tool to direct inspections, not a safety assessment.
- **Not a replacement for surveys.** The goal is to say where and when a survey is most needed, and to fill the decades between surveys.

---

## 8 Conclusions

[To be finalised once Sections 6.5 and 6.6 have results.] Preliminary conclusions:

1. Free satellite data can give daily-to-monthly water levels for most large Indian reservoirs without gauges. SWOT gives about 0.13-0.25 m scatter from 2023. Shoreline-DEM levels on steep banks reach a few decimetres where tested, which opens the 1988-2022 Landsat archive to gauge-free capacity analysis.
2. A simple power-law deep-part model constrained by dam height clearly improves total capacity against CWC resurveys (median absolute error 5.4% against 19 resurveys, mainly by removing the negative bias of a straight extension: -5.8% to -1.2%).
3. A physical cap from the measured remaining volume removes impossible sediment projections.
4. Satellite SSC and ICESat-2 repeat-track floor change do not, at present, measure sediment for Indian reservoirs.
5. [Era-difference sediment result vs CWC: does it beat the 2.3-2.6× baseline?]
6. [Seepage screening result.]

---

## References

*Only references from our literature review are listed. Items marked [verify] were seen only in abstracts, snippets or reference lists.*

- Avisse, N., Tilmant, A., Müller, M.F., Zhang, H. (2017). Monitoring small reservoirs' storage with satellite remote sensing in inaccessible areas. *Hydrology and Earth System Sciences* 21, 6445-6459.
- Bishop-Taylor, R., Sagar, S., Lymburner, L., Beaman, R.J. (2019a). Between the tides: modelling the elevation of Australia's exposed intertidal zone at continental scale. *Estuarine, Coastal and Shelf Science* 223, 115-128.
- Bishop-Taylor, R., et al. (2019b). Sub-pixel waterline extraction: characterising accuracy and sensitivity to indices and spectra. *Remote Sensing* 11(24), 2984.
- CWC (2020). Sedimentation assessment of Idukki reservoir, Kerala through remote sensing. Central Water Commission.
- CWC (2024). *Compendium on Sedimentation of Reservoirs in India 2024*, Vol. I. Central Water Commission, Ministry of Jal Shakti.
- Duong-Nguyen, T., Hoang, T., Vo, B., Le, T. (2020). Water level estimation using Sentinel-1 SAR imagery and DEMs. arXiv:2012.07627 (preprint).
- Foteh, R., Garg, V., Nikam, B.R., Khadatare, M.Y., Aggarwal, S.P., Kumar, A.S. (2018). Reservoir sedimentation assessment through remote sensing and hydrological modelling. *Journal of the Indian Society of Remote Sensing* 46. [verify authors]
- Goel, M.K., Jain, S.K., Agarwal, P.K. (2002). Assessment of sediment deposition rate in Bargi Reservoir using digital image processing. *Hydrological Sciences Journal* 47(S1).
- GRILSS (2025). GRILSS: opening the gateway to global reservoir sedimentation data curation. *Earth System Science Data* 17, 1743. [verify authors]
- Hawker, L., et al. (2022). A 30 m global map of elevation with forests and buildings removed. *Environmental Research Letters* 17, 024016.
- Hou, J., van Dijk, A.I.J.M., Renzullo, L.J., Larraondo, P.R. (2024). GloLakes: water storage dynamics for 27 000 lakes globally from 1984 to present. *Earth System Science Data* 16, 201-218.
- Jain, S.K., Jain, S.K. (2011). Assessment of reservoir sedimentation using remote sensing. IAHS Publ. 349, 163-170.
- Jain, S.K., Singh, P., Seth, S.M. (2002). Assessment of sedimentation in Bhakra Reservoir in the western Himalayan region using remotely sensed data. *Hydrological Sciences Journal* 47(2), 203-212. [verify]
- Khazaei, B., et al. (2022). GLOBathy, the global lakes bathymetry dataset. *Scientific Data* 9, 36.
- Li, Y., Gao, H., Zhao, G., Tseng, K.-H. (2020). A high-resolution bathymetry dataset for global reservoirs using multi-source satellite imagery and altimetry. *Remote Sensing of Environment* 244, 111831.
- Li, Y., Zhao, G., Allen, G.H., Gao, H. (2023). Diminishing storage returns of reservoir construction. *Nature Communications* 14. [verify title]
- Liu, K., Song, C., et al. (2026). Global patterns of reservoir sedimentation and overlooked risks in small reservoirs. *Nature Sustainability*. [verify]
- Manavalan, P., Sathyanath, P., Rajegowda, G.L. (1993). Digital image analysis techniques to estimate waterspread for capacity evaluations of reservoirs. *Photogrammetric Engineering & Remote Sensing* 59(9), 1389-1395. [verify authors]
- Meadows, M., et al. (2024). Vertical accuracy assessment of freely available global DEMs in flood-prone environments. *International Journal of Digital Earth*.
- Mukul, M., Srivastava, V., Jade, S., Mukul, M. (2017). Uncertainties in the SRTM heights: insights from the Indian Himalaya and Peninsula. *Scientific Reports* 7, 41672.
- Nguyen, et al. (2026). A new global hypsometric data set derived from satellite and geometric methods for reservoir storage estimation. *Water Resources Research*. [verify authors]
- Pan, F., Liao, J., Li, X., Guo, H. (2013). Application of the inundation area-lake level rating curves constructed from the SRTM DEM to retrieving lake levels from satellite measured inundation areas. *Computers & Geosciences* 52, 168-176. [verify]
- Park, E., Merino, E., Lewis, Q.W., Lindsey, E.O., Yang, X. (2020). A pathway to the automated global assessment of water level in reservoirs with SAR. *Remote Sensing* 12(8), 1353.
- Pipitone, C., Maltese, A., Dardanelli, G., Lo Brutto, M., La Loggia, G. (2018). Monitoring water surface and level of a reservoir using different remote sensing approaches and comparison with dam displacements evaluated via GNSS. *Remote Sensing* 10(1), 71.
- Prum, (2025). Global Landsat suspended sediment model and training data. Zenodo 18011590. [verify authors and title]
- Ragettli, S., Donauer, T., Molnar, P., Delnoije, R., Siegfried, T. (2022). Unraveling the hydrology and sediment balance of an ungauged lake in the Sudano-Sahelian region of West Africa using remote sensing. *Earth Surface Dynamics* 10, 797-815.
- Roy, D.P., et al. (2016). Characterization of Landsat-7 to Landsat-8 reflective wavelength and normalized difference vegetation index continuity. *Remote Sensing of Environment* 185, 57-70. [verify]
- Sagar, S., Roberts, D., Bala, B., Lymburner, L. (2017). Extracting the intertidal extent and topography of the Australian coastline from a 28 year time series of Landsat observations. *Remote Sensing of Environment* 195. [verify]
- Yao, F., et al. (2023). Satellites reveal widespread decline in global lake water storage. *Science* 380, 743-749.
- Yao, F., Minear, J.T., Rajagopalan, B., Wang, C., Yang, K., Livneh, B. (2023). Estimating reservoir sedimentation rates and storage capacity losses using high-resolution Sentinel-2 satellite and water level data. *Geophysical Research Letters* 50, e2023GL103524.
- Yigzaw, W., et al. (2018). A new global storage-area-depth data set for modeling reservoirs in land surface and Earth system models. *Water Resources Research* 54.
- Zhao, G., Gao, H. (2018). Automatic correction of contaminated images for assessment of reservoir surface area dynamics. *Geophysical Research Letters* 45.
- [3D-LAKES (2025), *Scientific Data*; Kapchagay study (2020), *Cogent Engineering*; Aswan High Dam (2016), *Hydrological Sciences Journal*; Indian case studies (Dholbaha 2023, Chohal 2025, Upper Godavari, Kadana): authors to verify before citing.]
- [Data citations for Landsat, Sentinel-1/2, SRTM, NASADEM, Copernicus DEM, ICESat-2 ATL08/ATL13, SWOT LakeSP and PLD, DAHITI, GloFAS, JRC GSW, CHIRPS, Global Dam Watch, Brune (1953), USBR area-reduction method: to add.]

---

## TODO: numbers, figures and checks still needed

**Numbers**

1. National reservoir counts: catalogue size, minimum area, number passing each step; NRLD large-dam count with citation.
2. Shoreline-DEM level test at scale: median |error|, r, % within 1 m, accuracy-gate pass rate; split by era (pre/post 2000), slope class, sensor and season. Replaces the Gandhi Sagar n = 12 figure.
3. Shoreline-DEM vs SWOT on 2023-2026 days for reservoirs without gauges.
4. Main result: era ΔV and rates for all reservoirs passing the gates; paired comparison with CWC hydrographic resurvey rates in overlapping windows (n, median % error, factor error, % within 2×, Spearman, Bland-Altman). Does it beat the 2.3-2.6× national-yield baseline?
5. Bootstrap intervals and minimum detectable change per reservoir; fraction "detected".
6. Null tests: natural lakes; synthetic injected loss (including deposition on gentle banks to measure the cancellation bias); L5/L7 and L7/L8 sensor-swap pairs.
7. Steep-bank vs all-ring level comparison, showing the deposition bias in practice (expect smaller ΔV with all-ring levels).
8. DEM ensemble (SRTM / NASADEM / GLO-30 / FABDEM) spread.
9. Deep-part result: settled 2026-12-15 (see 6.4). Rerun once more after the national re-measurement finishes.
10. National live-capacity table: final median |difference|; resolve Rihand (-32%), Idukki, Koyna, Periyar, Srisailam, Linganamakki, Almatti.
11. SWOT: confirm 714 / 93 / 28 counts and the reason for 0.13 vs 0.25 m.
12. Nizam Sagar capped 38%: compare with its latest survey; list all 21 capped reservoirs.
13. Water-extent Table S1: final numbers per rule (currently from `water_benchmark_summary.csv`).
14. ICESat-2: bed-height check numbers (median MAE, n reservoirs); repeat-track details (pairs, points).
15. SSC: exact test-set numbers (bias by SSC class, n); clear-scene counts per month across India.
16. Upstream-dam test: exact numbers (before/after factor error).
17. Seepage: run `leak_test.py` on all A/B/C/K cases with dam lines; set the flag rule on part of the cases and test on the rest; hit rate, false alarms, lead time. Locate missing dam lines (Luti, Mahim-Kelwa, Karam, Owk, Brahmamsagar, Kukkarahalli, Khambhala, Karchul). Find stronger controls (NDSA / owner inspection reports stating "no seepage").
18. Sentinel-1 water-extent method details and the share of monsoon scenes it adds.

**Figures**

1. Study map: all reservoirs, coloured by validation data available.
2. Method diagram: water mask → dry ring → steep-bank filter → level → era curves → ΔV; deep-part sketch.
3. Level validation: shoreline-DEM vs gauge, SWOT vs gauge (scatter and error histograms).
4. Example era curves with bootstrap bands and the common band shaded (Mettur and two others).
5. Satellite vs CWC loss rate scatter and Bland-Altman, with the national-yield baseline on the same axes.
6. Deep-part: gross capacity vs survey, old vs new model.
7. Shoreline elevation anomaly / deposition map example.
8. Seepage: zone sketch; ΔNDMI time series for A cases with the report date marked; controls.
9. Negative results panel: ICESat-2 repeat-track vs survey; SSC predicted vs observed by SSC class.

**Writing and literature**

1. Literature review for Part B (satellite and airborne seepage / embankment moisture detection, InSAR on dams). None is cited yet.
2. Verify all [verify] references and complete author lists.
3. Decide venue and length. Possibly split Part B into a separate short paper if its results are weak or the sample stays small.
4. Code and data availability statement (repository, licence; FABDEM is non-commercial).
