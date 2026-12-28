# Literature review: satellite-only reservoir sedimentation (shoreline + DEM water level, multi-era Landsat hypsometry)

Compiled 2026-12-15. "[unverified]" means I saw the item only in a citation, search snippet, or abstract and did not read the paper. "[unsure]" means my own inference or recall, which should be checked.

---

## A. Closest prior work

### A(i) Waterline / shoreline–DEM methods for water level (or for building DEMs)

| Work | What it does | Relevance / accuracy |
|---|---|---|
| Sagar, Roberts, Bala, Lymburner (2017). "Extracting the intertidal extent and topography of the Australian coastline from a 28 year time series of Landsat observations." *Remote Sensing of Environment* 195. [unverified bibliographic details] https://agris.fao.org/search/fr/records/65dfdbb37c7033e84bef4c1f | The reverse of our method: it uses Landsat waterlines plus known heights (from a tide model) to **build** a DEM. Each waterline is treated as a contour line. | Shows that the "waterline = contour" idea is well established. Validated against GPS. |
| Bishop-Taylor, Sagar, Lymburner, Beaman (2019). "Between the tides: modelling the elevation of Australia's exposed intertidal zone at continental scale (NIDEM)." *Estuarine, Coastal and Shelf Science* 223:115–128. https://github.com/GeoscienceAustralia/nidem | Tags each Landsat scene with a modelled tide height and interpolates the waterlines into a DEM. Adds a per-pixel uncertainty layer. | Accuracy is close to lidar on tidal flats and sandy shores, and worse on rocky or steep shores. The uncertainty-layer design is a good model for ours. |
| Bishop-Taylor et al. (2019). "Sub-Pixel Waterline Extraction: Characterising Accuracy and Sensitivity to Indices and Spectra." *Remote Sensing* 11(24):2984. https://www.mdpi.com/2072-4292/11/24/2984 | Open-source sub-pixel contouring of the water index (MNDWI and others). | Sub-pixel shorelines beat whole-pixel ones (e.g. RMSE 0.72 vs 1.17 m at 4 m pixels). Directly relevant to our "first dry pixel" step. |
| Pan, Liao, Li, Guo (2013). "Application of the inundation area–lake level rating curves constructed from the SRTM DEM to retrieving lake levels from satellite measured inundation areas." *Computers & Geosciences* 52:168–176. [unverified, found only in a reference list] | Builds an area→level curve from SRTM and then converts satellite water areas to levels. | A close cousin of our method. It uses the SRTM hypsometry rather than the elevations along the shoreline. |
| Pipitone, Maltese, Dardanelli, Lo Brutto, La Loggia (2018). "Monitoring Water Surface and Level of a Reservoir Using Different Remote Sensing Approaches and Comparison with Dam Displacements Evaluated via GNSS." *Remote Sensing* 10(1):71. https://doi.org/10.3390/rs10010071 | Water level from Landsat 5/7/8, ASTER and SAR shorelines matched to DEM contours (Magazzolo reservoir, Sicily). | r² = 0.95–0.97 against the gauge. Error is bounded by the DEM resolution. One reservoir only. |
| Park, Merino, Lewis, Lindsey, Yang (2020). "A Pathway to the Automated Global Assessment of Water Level in Reservoirs with SAR." *Remote Sensing* 12(8):1353. https://doi.org/10.3390/rs12081353 | Mean slope-corrected DEM elevation of Sentinel-1 shoreline points. | About 10% error over 6 case studies. Conceptually almost identical to our level step, but SAR-only and recent years only. |
| Duong-Nguyen, Hoang, Vo, Le (2020). "Water Level Estimation Using Sentinel-1 SAR Imagery and DEMs." arXiv:2012.07627 (preprint). https://arxiv.org/abs/2012.07627 | Simulates rising water on the DEM and picks the level with the maximum SAR gradient along the shoreline. | 0.93 m average error over 3 reservoirs. |
| "Shoreline to Height (S2H)" algorithm (ResearchGate 301626794). https://www.researchgate.net/publication/301626794 [authors/venue unverified; appears to be a conference paper about 2016] | Shoreline to height using SRTM and ASTER DEMs, tested with Landsat 8 and SAR. | Same concept, aimed at flood management. |
| Kapchagay reservoir study (2020). "Using the digital elevation model (DEM) and coastlines for satellite monitoring of small reservoir filling." *Cogent Engineering* 7(1):1853305. https://www.tandfonline.com/doi/full/10.1080/23311916.2020.1853305 [authors unverified] | Landsat shorelines plus SRTM to get level and storage. | Same idea as ours, for monitoring filling rather than sedimentation. |
| Ragettli, Donauer, Molnar, Delnoije, Siegfried (2022). "Unraveling the hydrology and sediment balance of an ungauged lake in the Sudano-Sahelian region of West Africa using remote sensing." *Earth Surface Dynamics* 10:797–815. https://esurf.copernicus.org/articles/10/797/2022/ | Waterline method: MNDWI + Canny/Otsu shoreline, and the **median** DEM elevation in a 10 m band on the shoreline gives water height. 541 scenes from Landsat 5/7/8 and Sentinel-2 (1999–2021). The DEM is a 6 cm UAV DEM, not SRTM. | Same-day self-consistency was about 25 mm. Error grows on steeper shores (15 mm at slope ≤1°, 51 mm above 1°). **Key idea for us:** "shoreline elevation anomalies" (shoreline DEM height minus the scene's water height) were used to map local deposition and erosion. No gauge validation. |
| Avisse, Tilmant, Müller, Zhang (2017). "Monitoring small reservoirs' storage with satellite remote sensing in inaccessible areas." *HESS* 21:6445–6459. https://hess.copernicus.org/articles/21/6445/2017/ | Landsat water area plus a statistically corrected DEM, with 3-D reconstruction for clouds and SLC-off gaps. No in-situ data used. | R² = 0.69–0.84 and NRMSE 10–16% for storage at 6 Jordanian reservoirs. Good precedent for handling SLC-off and clouds. |

### A(ii) Reservoir sedimentation from multi-date satellite area–elevation curves

**The Indian SRS ("satellite remote sensing") capacity survey method (CWC/NRSC/NIH).** Water-spread area is mapped on several image dates, and the **water level on each date comes from dam records**. Volume between levels is then computed with the trapezoidal or prismoidal formula and compared with the previous elevation–capacity table. The method works only between the lowest and highest observed levels, usually MDDL to FRL (live storage).
- CWC (2024). *Compendium on Sedimentation of Reservoirs in India 2024*, Vol. I. Ministry of Jal Shakti. https://cwc.gov.in/sites/default/files/vol-i-compendium-2024.pdf. Section 3.2.3 sets out the method and its stated limits:
  - no sediment below the lowest observed level;
  - clouds;
  - unsuitable for narrow, steep-sided valleys.

  It covers 548 reservoirs: 466 by hydrographic survey and 82 by SRS, of which 71 were usable.
- CWC (2020). "Sedimentation assessment of Idukki reservoir, Kerala through remote sensing." https://cwc.gov.in/sites/default/files/sedimentation-assessment-idukki-reservoir-kerala-through-remote-sensing-2020.pdf. Sentinel-1 SAR scenes on 10 dates plus gauge levels.
- Jain, S.K. & Jain, S.K. (2011). "Assessment of reservoir sedimentation using remote sensing." IAHS Publ. 349:163–170. https://iahs.info/uploads/dms/16303.21-163-170-349-16-Res-Sed-Hyderabad-Jain.pdf. Summarises 23 Indian reservoirs. Levels "obtained from the reservoir authorities". Uses the prismoidal formula.
- Goel, Jain, Agarwal (2002). "Assessment of sediment deposition rate in Bargi Reservoir using digital image processing." *Hydrological Sciences Journal* 47(S1). https://www.tandfonline.com/doi/abs/10.1080/02626660209493024. IRS-1C LISS-III, 9 dates.
- Jain, Singh, Seth (2002). "Assessment of sedimentation in Bhakra Reservoir in the western Himalayan region using remotely sensed data." *Hydrological Sciences Journal* 47(2):203–212. [unverified, read only via reference lists]
- Manavalan, Sathyanath, Rajegowda (1993). "Digital image analysis techniques to estimate waterspread for capacity evaluations of reservoirs." *Photogrammetric Engineering & Remote Sensing* 59(9):1389–1395. https://asprs.org/wp-content/uploads/pers/1993journal/sep/1993_sep_1389-1395.pdf. Treats error from mixed land–water pixels. [authors per my recall; the PDF OCR did not confirm them]
- Foteh, Garg, Nikam, Khadatare, Aggarwal, Kumar (2018). "Reservoir Sedimentation Assessment Through Remote Sensing and Hydrological Modelling." *J. Indian Soc. Remote Sensing* 46. https://link.springer.com/article/10.1007/s12524-018-0843-6. Jayakwadi reservoir: Landsat 8 plus in-situ levels, combined with SWAT. Reports agreement with the hydrographic survey. [author list unverified]
- Recent Indian case studies, all using gauge levels:
  - Dholbaha dam: *Water Practice & Technology* 18(11):2901 (2023). https://iwaponline.com/wpt/article/18/11/2901/98579
  - Chohal dam: *Water Supply* 25(5):844 (2025). https://iwaponline.com/ws/article/25/5/844/108181. Capacity loss over 32 years was about 30% with Landsat and about 25% with Sentinel-2, so the result depends on the sensor.
  - Upper Godavari: three reservoirs, Landsat 8 + Sentinel-1. *J. Hydrologic Engineering* (ASCE). https://ascelibrary.com/doi/10.1061/JHYEFF.HEENG-5995. Landsat-only data overestimated the annual sedimentation rate compared with optical+SAR.
  - Kadana reservoir: https://www.researchgate.net/publication/381962433. About 15% error against the hydrographic survey at some levels.

  [authors of these four not verified]

**Outside India**
- Yao, Minear, Rajagopalan, Wang, Yang, Livneh (2023). "Estimating Reservoir Sedimentation Rates and Storage Capacity Losses Using High-Resolution Sentinel-2 Satellite and Water Level Data." *Geophysical Research Letters* 50:e2023GL103524. https://doi.org/10.1029/2023GL103524
  - Sentinel-2 (2015–2022) water areas plus daily **gauge** levels give near-present bathymetry. Sediment = design capacity minus present capacity.
  - Validated on 8 US (USBR) reservoirs. Mean error 4.08% for bathymetry and **0.05% yr⁻¹** for sedimentation rate.
  - Also tested simulated altimetry levels (27-day sampling, ±0.2 m error) as a gauge-free route. This is the closest published "large-scale validated" satellite sedimentation study. It is not gauge-free in practice.
  - Its Table S1 lists earlier single-reservoir studies.
- Aswan High Dam: "Development of storage capacity and morphology of the Aswan High Dam Reservoir." *Hydrological Sciences Journal* (2016). https://www.tandfonline.com/doi/full/10.1080/02626667.2016.1151979. DEM-based new curve, about 12% storage loss from 1964 to 2013. [authors unverified]

### A(iii) Shoreline-derived levels from a static DEM + multi-decade Landsat + era-wise hypsometry → capacity loss, without gauges

**I found no published study that does this end to end.** I searched for combinations of waterline/shoreline, SRTM/DEM, Landsat, sedimentation, capacity loss and ungauged. Nearest neighbours:
- Ragettli et al. (2022) is gauge-free and uses waterlines for sediment balance, but:
  - it is one lake;
  - it uses a recent high-resolution UAV DEM, not SRTM;
  - it measures sediment as shoreline elevation anomalies, not as volume loss between hypsometric curves;
  - it has no gauge validation.
- Park et al. (2020), Pipitone et al. (2018), the Kapchagay study (2020) and S2H use DEM shoreline levels for storage or level monitoring only. None estimates sedimentation.
- Yao et al. (2023), CWC SRS, Foteh et al. (2018) and Jain & Jain (2011) estimate sedimentation from satellite area–level pairs, but all use **gauge** levels. Yao et al. only *suggest* altimetry for ungauged sites.
- Global products (A(iv)) build hypsometry from altimetry or DEMs but treat it as static.

**Where our approach is new (claims a reviewer would accept if they hold up):**
1. Gauge-free levels from SRTM shoreline elevations, applied across 1988–2026 Landsat at national scale.
2. Era-wise (about 10-year) hypsometric curves built from those levels, with volume differences between eras at common levels read as sediment in the fluctuation zone.
3. Validation against CWC hydrographic surveys that are used only as independent truth. Published SRS work instead compares against the *original design* table.
4. Monthly operational updating.

Single elements are not new: waterline-to-level, SRS-style volume differencing, and Landsat hypsometry each exist. The novelty is the combination, the gauge independence, and the national validated scale. Say this plainly to avoid an over-claim.

**Important methodological risk specific to (iii): DEM-epoch circularity** [my own analysis; I found no paper that states it]
- Suppose the bed in the fluctuation zone has risen by Δz since the DEM was acquired. The shoreline at true level H then sits where the DEM height is H − Δz.
- A shoreline-DEM level read from *deposition-affected* shoreline segments is therefore biased low by about Δz. The (level, area) pair then falls back onto the old DEM's hypsometry, and the sedimentation signal is partly cancelled.
- The signal survives only if the level is set by shoreline segments where the bed has not changed (steep rocky banks, the near-dam reach). The low-percentile statistic does this implicitly; it should be made explicit, for example with stable-segment masks.
- The same problem works in reverse for pre-2000 scenes.
- Ragettli's "shoreline elevation anomaly" is the tool to detect this: deposition areas show up as positive anomalies, which should be excluded from the level estimate and kept as a separate deposition map.
- A reviewer will ask about this. Show (a) level error against the gauge by era (pre-2000 vs post-2000) and (b) that removing delta and tail shoreline segments does not change the levels.

### A(iv) Global / national bathymetry and capacity products — do any estimate sedimentation?

| Product | Reference | Method | Sedimentation? |
|---|---|---|---|
| GRSAD | Zhao, G. & Gao, H. (2018). "Automatic correction of contaminated images for assessment of reservoir surface area dynamics." *Geophysical Research Letters* 45. (Monthly area for about 6,800–7,250 GRanD reservoirs, 1984–2015/2020; corrects cloud contamination in JRC GSW.) https://hgao.engr.tamu.edu/research | Area only | No |
| Global Reservoir Bathymetry Dataset | Li, Y., Gao, H., Zhao, G., Tseng, K.-H. (2020). "A high-resolution bathymetry dataset for global reservoirs using multi-source satellite imagery and altimetry." *Remote Sensing of Environment* 244:111831. https://www.sciencedirect.com/science/article/abs/pii/S0034425720302017. Data: https://dataverse.tdl.org/dataset.xhtml?persistentId=doi:10.18738/T8/TO5HJG | Altimetry + Landsat area–elevation, extrapolated below the observed range. 347 reservoirs. Validation R² 0.82–0.99 at 4 reservoirs. | No (static) |
| GRS (Global Reservoir Storage) | Li, Y., Zhao, G., Allen, G.H., Gao, H. (2023). *Nature Communications* 14 (s41467-023-38843-5). https://www.nature.com/articles/s41467-023-38843-5 | GRSAD area → storage via the bathymetry above or simulated. About 7,245 reservoirs. | No (static curves) |
| ReGeom | Yigzaw, W., Li, H.-Y., Demissie, Y., Hejazi, M.I., Leung, L.R., Voisin, N., Payn, R. (2018). "A New Global Storage-Area-Depth Data Set for Modeling Reservoirs in Land Surface and Earth System Models." *Water Resources Research* 54. https://zenodo.org/records/1322884 | Geometric shapes fitted to GRanD. 6,824 reservoirs. Storage error ≤5% for 66% of reservoirs and ≤50% for 99%. | No |
| GLOBathy | Khazaei, B. et al. (2022). "GLOBathy, the global lakes bathymetry dataset." *Scientific Data* 9:36. https://www.nature.com/articles/s41597-022-01132-9 | Maximum depth from geostatistics plus distance-to-shore bathymetry for 1.4 million HydroLAKES water bodies. h–A–V curves. | No |
| 3D-LAKES | *Scientific Data* (2025). "3D-LAKES: Three-Dimensional Global Lake and Reservoir Bathymetry from ICESat-2 Altimetry and Landsat Imagery." https://www.nature.com/articles/s41597-025-05911-y [authors not verified] | ICESat-2 + Landsat occurrence to area–elevation for about 510,000 water bodies. Does not cover levels outside the 1984–2021 Landsat range (dead storage). | No |
| GloLakes | Hou, J., van Dijk, A.I.J.M., Renzullo, L.J., Larraondo, P.R. (2024). "GloLakes: water storage dynamics for 27 000 lakes globally from 1984 to present derived from satellite altimetry and optical imaging." *Earth System Science Data* 16:201–218. https://essd.copernicus.org/articles/16/201/2024/ | Altimetry + optical imagery for relative and absolute storage | No |
| GRDL / SAGE hypsometry | Nguyen et al. (2026). "A New Global Hypsometric Data Set Derived From Satellite and Geometric Methods for Reservoir Storage Estimation." *Water Resources Research*. https://agupubs.onlinelibrary.wiley.com/doi/10.1029/2026WR043399 | 7,250 reservoirs, validated on 132 US/Vietnam reservoirs | No. It explicitly lists missing sedimentation in static curves as a limitation and future work. |
| GLWS (lake storage trends) | Yao, F. et al. (2023). "Satellites reveal widespread decline in global lake water storage." *Science* 380:743–749. https://doi.org/10.1126/science.abo2812 | Landsat + multi-mission altimetry, 1,972 large lakes and reservoirs | Attributes reservoir storage declines mainly to sedimentation, but the sedimentation term comes from **in-situ surveys plus upscaling**, not from satellite hypsometry. |
| GRILSS | ESSD 17:1743 (2025). "GRILSS: opening the gateway to global reservoir sedimentation data curation." https://essd.copernicus.org/articles/17/1743/2025/ | Curated **survey** sedimentation data for 1,013 reservoirs in 54 countries | Yes, from surveys. Useful as a check and for context outside India. |
| Global reservoir sedimentation | Liu, K., Song, C. et al. (2026). "Global patterns of reservoir sedimentation and overlooked risks in small reservoirs." *Nature Sustainability*. https://www.nature.com/articles/s41893-026-01859-y | GREI inventory (550,000+ reservoirs) plus field sedimentation data from 6,000+ reservoirs plus physics-guided machine learning. About 7.3 ± 2.8% storage loss per decade. [press summary only] | Yes, but **modelled**, not satellite-measured per reservoir. A strong comparison baseline. |

**Bottom line for A(iv):** none of the global products measures sedimentation from multi-epoch satellite hypsometry. The global sedimentation numbers come from surveys plus upscaling or machine learning.

---

## B. Pitfalls and how others handled them

1. **SRTM vertical error (vegetation, slope, voids).**
   - Mission spec: 16 m absolute error at 90% confidence (about 9.7 m RMSE).
   - Mukul, Srivastava, Jade, Mukul (2017). "Uncertainties in the SRTM Heights: Insights from the Indian Himalaya and Peninsula." *Scientific Reports* 7:41672. https://doi.org/10.1038/srep41672. About 200 GPS check points across India. Error grows with slope and elevation; the Himalaya has the most voids.
   - C-band SRTM is a surface model: it reads canopy height, so it is biased high over vegetation.
   - *Mitigation:*
     - Our method only needs *relative* consistency around one shoreline, so a constant offset cancels in era-to-era volume differences.
     - Use a robust low percentile or median over many shoreline pixels; Ragettli used the median in a band.
     - Slope-weight or exclude steep shoreline pixels (Park 2020 used slope correction).
     - Mask forest and tree-covered shoreline using a land-cover layer.
     - Treat void-filled pixels (skadi tiles fill voids from other DEMs) as lower quality.
2. **Vertical datum (EGM96 vs dam gauge "m above MSL").**
   - SRTM, NASADEM and AW3D30 are referenced to EGM96. Copernicus GLO-30 and FABDEM use EGM2008.
   - Indian dam gauges refer to local Survey of India / GTS mean-sea-level benchmarks. The offset to EGM96 is reservoir-specific and could be decimetres to metres [unsure of typical magnitude; I found no India-wide study].
   - *Handling:*
     - A constant offset does not affect volume *differences* between eras at common levels.
     - It does matter when comparing against CWC tables at FRL/MDDL. Estimate the offset per reservoir (gauge minus satellite median) and report it as a diagnostic only. Report both raw and offset-corrected agreement, and keep the sedimentation number independent of the offset.
     - Never mix DEMs on different geoids without converting.
3. **SRTM water flattening (Feb 2000).**
   - SRTM water surfaces were flattened and edited (SRTM Water Body Data), so the DEM inside the Feb-2000 water edge is the water surface, not the bed.
   - Levels below the Feb-2000 stage cannot be read, and shoreline pixels touching the flattened area must be rejected.
   - Copernicus GLO-30 (TanDEM-X, 2011–2015) also edits and flattens water, but at a *different* stage. AW3D30 (ALOS PRISM, 2006–2011) is another epoch. Per reservoir, the DEM whose water stage was lowest gives the widest usable level range.
   - That DEM also carries the bed as it was at a later date (sediment already deposited). This links to the circularity risk in A(iii).
4. **Mixed pixels at the shoreline.**
   - Manavalan et al. (1993) analysed mixed-pixel error in water-spread estimates. Jain & Jain (2011) note that the SRS result "is highly sensitive to determination of the water body area".
   - *Mitigation:* sub-pixel waterline contouring (Bishop-Taylor et al. 2019), and the band (buffer) sampling used by Ragettli et al. (2022).
   - The Chohal study found Sentinel-2 gave about 33% more area than Landsat at one elevation [unverified], so resolution matters. Check the Landsat area against Sentinel-2 on near-same-day pairs.
5. **Landsat 7 SLC-off (after May 2003).**
   - Avisse et al. (2017) reconstructed gaps with a 3-D algorithm. Pipitone et al. (2018) used SLC-off scenes.
   - *Simplest option:* compute the shoreline level only from valid (non-gap) shoreline pixels; the level step is robust to gaps. Fill area only if the gap fraction over the lake is small, or use the GSW-style "occurrence" ranking to fill.
6. **Sensor harmonisation (TM/ETM+/OLI/OLI-2).**
   - Roy, D.P. et al. (2016). "Characterization of Landsat-7 to Landsat-8 reflective wavelength and normalized difference vegetation index continuity." *Remote Sensing of Environment* 185:57–70. Use Collection-2 Level-2 surface reflectance with cross-sensor coefficients or a per-scene adaptive (Otsu) threshold. [citation from memory]
   - Era curves built from one sensor per era can create a fake "sedimentation" step. Test by comparing near-simultaneous L7/L8 (2013–2022) and L5/L7 (1999–2011) pairs.
7. **Cloud and shadow.**
   - Use Fmask / QA_PIXEL masks. Zhao & Gao (2018) corrected contaminated areas using the GSW occurrence image.
   - The Indian monsoon removes most optical scenes at high stages (Idukki, Upper Godavari).
   - *Mitigation:* Sentinel-1 SAR from 2015 on (CWC now uses it). Idukki 2003 shows the failure mode: SRS gave capacity *above* original because cloud-free scenes covered only 61.5% of the live zone.
8. **Drawdown agriculture and vegetation in the fluctuation zone.**
   - Indian reservoir beds are farmed in rabi season, and SRTM was flown in February.
   - Crops, aquatic weeds and wet soil can cause water-index omission or commission errors. Jain & Jain (2011) discuss wetland vs shallow water, and Yao et al. (2023) mention aquatic vegetation.
   - *Mitigation:* use multi-index rules (MNDWI with NIR/SWIR), monotonic "topographic constraint" refinement (Yao et al. 2019/2023 rank scenes by level and enforce nesting), and per-pixel occurrence consistency.
9. **Free DEM alternatives — which to use for shoreline reading.**
   - Meadows et al. (2024). "Vertical accuracy assessment of freely available global DEMs (FABDEM, Copernicus DEM, NASADEM, AW3D30 and SRTM) in flood-prone environments." *International Journal of Digital Earth*. https://www.tandfonline.com/doi/full/10.1080/17538947.2024.2308734. **FABDEM ranked first, Copernicus second**, with SRTM and NASADEM behind; AW3D30 results were mixed. Other studies favour Copernicus in open or urban terrain, FABDEM in vegetated terrain, and judge AW3D30 weaker where high vertical accuracy is needed.
   - FABDEM: Hawker, L. et al. (2022). *Environmental Research Letters* 17:024016. It is Copernicus GLO-30 with forests and buildings removed. Licence is CC BY-NC-SA (non-commercial). [licence from memory]
   - NASADEM is reprocessed SRTM with better void filling (same Feb-2000 epoch).
   - *Recommendation:*
     - Use **Copernicus GLO-30 or FABDEM as the main DEM** for shoreline reading where its 2011–2015 water stage was lower than SRTM's.
     - Otherwise use **NASADEM** (or skadi SRTM) for the Feb-2000 epoch.
     - Run SRTM vs GLO-30 as an *ensemble* and report the spread as DEM uncertainty.
     - Prefer lowest stage + bare ground + both epochs over picking one "best" DEM, because which one is best at the shoreline depends on the reservoir's stage at each DEM's acquisition.
     - ICESat-2 ATL08/ATL13 points can de-bias a DEM per reservoir (dry-season ground photons in the fluctuation zone).

---

## C. Reported accuracy of satellite capacity loss vs hydrographic surveys (India first)

| Source | Comparison | Number |
|---|---|---|
| Jain & Jain (2011), IAHS 349 (23 Indian reservoirs, NIH studies) | SRS vs hydrographic, **within the observed zone only** | "generally within ±4%". The authors warn that a precise comparison is hard because SRS cannot see below the lowest observed level. Annual storage loss across the 23 reservoirs ranged 0.027–0.95%/yr (mean about 0.5%/yr). |
| NIH Bhakra report (IRS-1B LISS-II, 1988–89 and 1996–97) | RS vs 1989–90 hydrographic | The hydrographic loss rate (12.65 Mm³/yr in the study zone) was "appreciably lower" than the RS rate. [numbers from the India Water Portal summary] |
| CWC Compendium 2024 | Different reservoir sets, **not paired** | 71 SRS-surveyed reservoirs: mean live-storage loss 11.35%, 0.75%/yr, deposition rate 3.82 thousand m³/km²/yr. 330 hydrographically surveyed reservoirs: 14.78%, 0.49%/yr, 1.28 thousand m³/km²/yr. Read as: SRS tends to give higher annual rates, but the populations differ. CWC is also replacing older SRS results with new hydrographic surveys. |
| CWC Idukki (2020) | SRS 2019 vs original 1974 and hydrographic 1999 | Live capacity 1449.9 (SRS 2019) vs 1453.0 (hydrographic 1999) vs 1461.8 MCM (original). The 2003 optical SRS gave 1464.4 MCM, *higher* than the original, because of partial level coverage. The hydrographic and SRS 2019 curves differ by several percent at intermediate levels. |
| Kadana (Gujarat) case study | RS vs hydrographic | About 15% error at some levels. [snippet only] |
| Upper Godavari (JHE, ASCE) | Landsat-only vs Landsat+Sentinel-1 | Landsat-only overestimated the annual sedimentation rate (amount not seen). |
| Chohal dam (Water Supply 2025) | Landsat vs Sentinel-2 | About 30% vs about 25% loss over 32 years, i.e. about 5 percentage points of sensor dependence. |
| Yao et al. (2023), 8 US reservoirs (USBR surveys) | Satellite + gauge vs surveys | Bathymetry mean error 4.08%. Sedimentation rate error **0.05% of capacity per year**. |
| Li et al. (2020), global bathymetry | vs survey maps | R² 0.82–0.99 at 4 reservoirs. Larger errors in the extrapolated (unobserved) part. |
| Level-only benchmarks (DEM shoreline) | vs gauge | Pipitone 2018: r² 0.95–0.97. Park 2020: about 10% error. Duong-Nguyen 2020: 0.93 m mean error. Avisse 2017: storage NRMSE 10–16%. Ragettli 2022: 25 mm internal consistency with a cm-scale UAV DEM. **Our Gandhi Sagar test (0.2 m median, r = 0.995, n = 12) compares well with SRTM-class results, but n = 12 is small.** |

Rule of thumb for an Indian reviewer: SRS live-zone capacity agrees with hydrographic surveys to a few percent (about ±4%) when good levels and enough dates are available. Annual *rates* are much more uncertain, and published SRS rates tend to be higher than hydrographic ones.

Scale check: typical Indian loss is about 0.5%/yr, so a 10-year era difference is about 5% of live capacity. To detect it, the era-curve volume error between common levels must be well below 5%, roughly ≤1.5–2.5% for a 2σ detection [my estimate].

---

## D. What reviewers will expect (J. Hydrology, RSE, WRR, JH Regional Studies, JISRS)

1. **Level validation at scale, independent of the sediment result.**
   - Compare against daily gauge levels for many reservoirs: CWC's roughly 150 monitored reservoirs via India-WRIS, used only as validation.
   - Report bias, MAE, RMSE, r and NSE per reservoir, and by sensor, era, season, slope class and DEM.
   - Add independent altimetry (DAHITI/Hydroweb, ICESat-2 ATL13, SWOT LakeSP from 2023) where gauges are absent.
2. **Area validation.** Compare Landsat areas against near-same-day Sentinel-2 or high-resolution imagery and against GSW/GRSAD. Quantify omission and commission errors near shore.
3. **Capacity validation against CWC hydrographic surveys.**
   - Compare **like for like**: the same elevation band, the same date window, and live-zone volume only.
   - Report percentage difference per band, and test both capacity and rate (Mm³/yr, %/yr).
   - Show a scatter of SRS-free satellite loss vs hydrographic loss across reservoirs, with a Bland–Altman plot.
4. **Uncertainty propagation.**
   - Monte Carlo or bootstrap over scenes, water-index threshold, shoreline percentile, DEM choice (SRTM / NASADEM / GLO-30 / FABDEM) and the curve-fit method.
   - Give confidence intervals on every sedimentation estimate, a **minimum detectable change**, and flag reservoirs where change is not significant.
5. **Sensitivity and robustness tests.**
   - Era length (5/10/15 years) and the common-level range.
   - Sensor-only subsets (L5-only vs L8-only), SLC-off in vs out, monsoon vs dry-season scenes.
   - Shoreline-segment exclusion (delta/tail vs stable banks) to address DEM-epoch circularity.
   - Results before vs after the DEM epoch.
6. **Placebo / null tests.** Run the method on natural lakes or reservoirs with negligible recorded silting, and on synthetic shifted hypsometry. The method should recover about 0, or the injected loss.
7. **Applicability limits, stated up front.**
   - Live (fluctuation) zone only; dead storage is not observed.
   - Steep, narrow valley reservoirs are poorly constrained (CWC also says so).
   - Minimum reservoir size and number of scenes.
   - Report the fraction of reservoirs where the method fails or is flagged.
8. **Comparison with existing products** (GRSAD/GRS, Li 2020 bathymetry, ReGeom, GLOBathy) and with the CWC Compendium national means (0.49%/yr hydrographic; 0.75%/yr SRS). Also compare with global sedimentation estimates (Liu & Song 2026, Nature Sustainability; GRILSS 2025).
9. **Reproducibility.** Release open code and per-reservoir curves with uncertainties, and say which DEM and geoid each curve uses. Data from Copernicus, NASADEM and Landsat are open; FABDEM is non-commercial.
10. **Venue fit (my judgement).**
    - National validated dataset plus method: RSE or WRR.
    - Method plus a few basins: J. Hydrology or JH Regional Studies.
    - India operational focus: JISRS.
    - A data paper (ESSD or Scientific Data) is also plausible.

---

## Other sources consulted
- Codjia et al., global review of satellite reservoir area/level/volume methods (CGIAR). https://cgspace.cgiar.org/server/api/core/bitstreams/906c6062-e55a-4b7a-995f-83aeb675134a/content
- Global Waterbody Calculator (arXiv 2605.16323, 2026). https://arxiv.org/pdf/2605.16323. Compares ReGeom, GLOBathy and GRDL limitations.
