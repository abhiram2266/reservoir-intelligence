# RIS build roadmap: from satellite monitoring to measured sediment

Goal: for any reservoir, measure the storage lost to sediment and show where the sediment is, as
accurately as free data allows. Every number is checked against official surveys, and every map is
clean, minimal and in 3D where that helps.

Test site: **Mettur (Stanley) reservoir**.

Official answer to aim for (CWC *Compendium on Sedimentation of Reservoirs in India*, 2024, Vol. I):

| | Initial (MCM) | Lost by 2021 survey (MCM) | % lost | Rate |
|---|---|---|---|---|
| Gross storage | 2,708.76 | 484.47 | 17.89 % | ≈ 5.6 MCM/yr (1934–2021) |
| Live storage | 2,646.75 | 440.14 | 16.63 % | |

CEA daily reports list a full reservoir level (FRL) of 240.79 m and a minimum drawdown level (MDDL) of 211.23 m.

---

## Where we are (updated 2026-12-08)

**Phase A (official data): done.**
- `ris/official.py`: 2,992 CEA daily reports (2017→) → 31 large Indian reservoirs; Mettur 3,497 clean
  days (2016-10 → 2026-12). SWOT agrees with the gauge to 0.17 m (offset −0.57 m, corrected).
- `ris/surveys.py`: CWC compendium → 478 gross and 293 live survey results.
- **Result: satellite live storage today 2,213 MCM (2,205–2,219) vs CWC 2021 survey 2,206.6 MCM:
  +0.3 %.** Loss since 1934: 434 MCM (satellite) vs 440 MCM (survey).
- CEA daily storage figures use an older capacity table (2,504.7 MCM at FRL) and overstate today's
  storage by ~12 %.

**Phase B (historical levels): done.**
- `ris/waterline.py`: wet/dry split on 12,000 stable-bank points (chosen per 1 m height band; inlets and
  ground with JRC water-frequency loss excluded).
- Accuracy vs official levels (871 days): median 0.28 m, 89 % within 1 m. Strict out-of-sample test
  (reference 2021–26, tested 2016–20): median 0.34 m, 92 % within 1 m. News gauge readings from 2007:
  within 0.3–0.6 m.
- 504 usable levels before 2016 (1990 →). ICESat (2003–09) has no track over Mettur; ICESat-2 ATL13 has
  92 passes (9.2 GB as whole files, so not downloaded; covers years with official data anyway).

**Phase C (measuring the sediment): first results.**
- Era curves: 1990–96, 1997–2006, 2007–16, 2017–26 (215–241 m).
- Storage lost in that range since the 1990s is small: 7–22 MCM (≈ 0.2–2.6 MCM/yr) against a
  long-term average of ≈ 5 MCM/yr. Most of the 440 MCM was lost before the 1990s. Likely reason:
  the large upstream dams (Kabini 1974, Hemavathy 1979, Harangi 1982) now trap most sediment
  (433 upstream dams in the catalogue).
- Bed change 1997–2006 → 2017–26 (stable-bank corrected, 0.19 m): net ≈ 0 over 98 km²; 122 of 146
  "high deposition" cells lie near the inlets.

**Scale-up across reservoirs (started early, 2026-12-08).** The method is meant for any reservoir,
so it is now scored on every Indian reservoir with official daily levels, not on one test site:
- `ris/links.py`: hand-checked links between the dam catalogue and the official CEA / CWC names for 27
  reservoirs (several are unnamed or renamed in the catalogue, e.g. Rengali, Idamalayar, Machkund = Jalaput).
- Pipeline step `history` (stable-bank levels) runs for every reservoir, calibrated against whatever
  observed levels exist (gauge, SWOT, altimetry, ±1 day), and is used only if it passes an accuracy check
  (median error ≤ 1 m, ≥ 60 % within 1 m). Narrow steep gorges (e.g. Idamalayar, 1.85 m) fail it.
- `storage.live_capacity` now measures the part of MDDL→FRL the satellites saw and bridges short gaps
  along the curve's tangent (labelled, with `measured_share`); refuses if more than half is unseen.
- **Water zone fix.** Catalogue outlines are often drawn at a lower water level (Hirakud: 499 km² vs
  ≈ 740 km² at full level), which capped the measured area and made Hirakud's live storage 19 % low.
  The zone is now the maximum water extent *connected* to the outline (≤ 30 km) over ground no higher than
  the full level + 3 m (official FRL, else highest observed level, else the DEM shoreline). Hirakud's zone:
  734 km².
- `scripts/benchmark.py` → `data/benchmark/india.csv`; the dashboard's landing page shows the table and a
  satellite-vs-survey chart.

**Next:** finish the national table, then C3–C5 (independent bed checks, deep part), then D, E, F.

---

## Phase A. Official data and validation (first)

| Step | What | Free source | Why |
|---|---|---|---|
| A1 | Daily official level (m) and live storage, 2018 → today | CEA daily hydro reservoir reports, `npp.gov.in/public-reports/cea/daily/dgr/DD-MM-YYYY/dgr6-YYYY-MM-DD.pdf` (≈43 KB each, ≈130 MB in total) | Second level source; anchors the SWOT datum (official FRL 240.79 m vs SWOT ≈ 241.3 m); gives official level–storage pairs to check our curve |
| A2 | Official survey losses for 548 reservoirs | CWC compendium 2024 (8.5 MB PDF) | Validation set across India; Mettur's 2021 survey figure is our target |
| A3 | Older weekly levels | CWC weekly bulletins (`cwc.gov.in`, PDFs); India-WRIS; data.gov.in "Daily data of reservoir level" | Extends official levels as far back as archives allow |
| A4 | Gauge upload | TN WRD records (user upload, already supported) | Best possible levels if available |

Accuracy check: our 2018–2026 area–level–volume curve against the official live storage on the same
days. Target: within ±5 % over the observed range.

## Phase B. Historical levels without gauges (the key innovation)

Free satellite levels start in 2023. Instead of waiting for gauges, reconstruct 1985–2022 levels from the images themselves:

| Step | Method | Data |
|---|---|---|
| B1 | **Stable-shore waterline levels.** Each Landsat shoreline touches the ground at the water level. Sample the shoreline only along *steep, rocky, non-depositional* banks (slope > 10°, no bed change), where the ground elevation is the same in every decade. Median shoreline elevation = level on that day. | Landsat 1985→, shore elevations from the SWOT-era bed map and Copernicus GLO-30 |
| B2 | **Laser altimetry anchors**: ICESat (2003–2009) and ICESat-2 ATL13 inland-water heights (2018→) | NASA via `earthaccess` (same Earthdata login), or SlideRule |
| B3 | Merge B1, B2, CEA and SWOT into one 1985–2026 series with uncertainty; calibrate B1 on 2018–2026 days that have official levels | — |

Accuracy check: B1 against CEA levels on overlap days. Target: RMSE < 1 m. The literature reports
sub-metre errors for DEM-shoreline methods on steep reservoirs (Landsat+DEM methods; Yao et al. 2024,
*WRR*, ICESat + Landsat reconstruction).

## Phase C. Measuring the sediment

| Step | What |
|---|---|
| C1 | Area–level curves per decade (1990s, 2000s, 2010s, 2020s) → **storage lost between decades**, bootstrap 5–95 % range. Compare cumulative loss with CWC 2021 (484 MCM). |
| C2 | **Bed-change map** in the drawdown zone (bed of decade *n* minus bed of decade *n−1*) → where the bed rose (deposition) and by how much; shown on the 3D model as a red/blue surface. |
| C3 | **ICESat-2 ATL03 photons over exposed bed** in low-water years (e.g. 2019, 2024, 2026): direct laser profiles of the bed; independent check of C2. |
| C4 | **Old elevation models of the exposed bed**: SRTM (Feb 2000), ALOS AW3D30 (2006–11), Copernicus (2011–15). Where the bed was dry on those dates, the DEM *is* the bed → DEM differencing. |
| C5 | **The deep part** (always under water): extend the curve down to the MDDL / riverbed using the shape from 3D-LAKES (Huang et al. 2025, ICESat-2 + Landsat, 510k lakes) or GLOBathy, constrained by the official MDDL and dead storage. Labelled *Modelled*. |

Accuracy target: total loss within ±20 % of the CWC survey; rate within its uncertainty band.

## Phase D. Where the sediment comes from

| Step | What | Data |
|---|---|---|
| D1 | Check our RUSLE against **GloSEM** (global 25 m soil-loss maps); add bank/gully erosion; **calibrate the delivery ratio so the catchment budget matches the measured loss** (C1) | ESDAC GloSEM, CHIRPS, MERIT |
| D2 | Replace the NDTI indicator with **calibrated suspended-sediment concentration** (Dethier et al. 2020 Landsat SSC model), giving sediment inflow in tonnes | Landsat |
| D3 | **Upstream-dam cascade**: trap efficiency of KRS, Kabini, Hemavathy and others in series | GDW catalogue |

## Phase E. Forecast and decisions

- Combine the measured rate (C1) and the calibrated model (D1) into one forecast with ranges.
- Climate scenarios: rainfall erosivity from **NEX-GDDP-CMIP6** (free in Earth Engine).
- Outputs:
  - year live storage drops below 75 % / 50 %;
  - remaining useful life;
  - effect of desilting a hotspot.

## Phase F. Visuals and scale

- 3D:
  - bed-change surface;
  - 1985→2026 water time-lapse on the terrain;
  - cross-section tool (click two points → bed profile per decade).
- Minimal design pass; a one-screen "story" view per reservoir.
- Scale-up: precompute the large Indian reservoirs and **score the method against all CWC-surveyed
  reservoirs**. A national accuracy table is the strongest research result.

---

## Order of work

1. A1, A2 (official data) → validate today's curve.
2. B1 → B3 (historical levels) → C1, C2 (measured loss and bed change for Mettur) → **first full
   answer to the research question**.
3. C3–C5 (independent bed checks, deep part).
4. D (sources), E (forecast), F (visuals, scale-up).

All downloads above are small (well under 5 GB). Large datasets (for example 3D-LAKES ≈ 3 GB) are used
through Earth Engine or their own code where possible, and are downloaded only after asking.

## To redo when the Earth Engine quota resets (1 Jan 2027)
Found by `scripts/audit/map_audit.py` after the outline redo (2026-12-19). These water-area records were measured
with an older, wrong possible-water zone and were never re-measured after the zone was fixed on 2026-12-12:
- **gdw-1925 Kadra:** the old zone took in the sea, 9,909 km² against the true 16.7 km², so every record reads about 9,700 km².
- **gdw-7663 Mylavaram:** zone 116 km² against 48 km²; records read about 100 km².
- **gdw-7337 North Koel:** the old zone ran onto the Son river below the dam (210 km² against 37 km² after the 2026-12-19 cut, scripts/audit/trim_big_river.py); past water records include Son water. Redo them on the cut zone.
- **gdw-38907 Obra, gdw-39578 Parvati:** never had water records (zone unfinished); run the water step on the cut zones.

Redo: `scripts/run_reservoir.py --gdw-id <id> --steps water levels storage --full`, then
`redo_recent_water.py --outlines-only` and `finish_all.py --ids <id> --force`, as in `scripts/redo_all_water.sh`.
Until then, these two dams' storage and area numbers are not trustworthy.

The "outline area" audit flag on the other 31 dams is expected, not an error. The outline shows only water seen
through cloud gaps, while the stated area includes the hidden part.
