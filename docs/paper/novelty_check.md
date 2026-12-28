# Novelty check (2026-12-19)

**Searched:** web search across publishers, preprint servers (EarthArXiv, SSRN, arXiv) and Indian sources.

**Not yet searched:** Scopus and Google Scholar directly. Scopus needs an institution login. Ask faculty to run
the queries at the end before we write "first".

## Already done by others (we must NOT claim these)

**Total silt / capacity loss from dam facts with machine learning:**
- Froehlich & Giri (neural network, 220 Indian reservoirs).
- RECLAIM (Minocha, Hossain et al. 2025; 1,315 reservoirs).
- Nature Sustainability 2026, "Global patterns of reservoir sedimentation and overlooked risks in small reservoirs"
  (physics-guided ML, >550,000 reservoirs, trained on >6,000 field observations).
- RATTES (57,117 US reservoirs; Nature Communications 2026, "Reservoir sedimentation diminishes water storage and
  coastal delta resiliency").
- Updated deep neural network on the RSI dataset (EarthArXiv).

Our total model is a regional application of this idea. It is not a contribution in itself.

**Satellite water-spread capacity curves for ONE reservoir:**
- Many Indian case studies (Dholbaha, Damsal, Patratu, Bhandardara (CWC), Sipu (CWC)).
- Sentinel-2 + water level, 8 US reservoirs (4 % error).

All of these need gauge levels, cover the live zone only, and treat each dam separately. Dead storage is
extrapolated or assumed.

**Where silt settles vertically:** "Reservoir sediment deposition: behaviour analysis and distribution predictive
modelling" (LRTM vs AI vs EAR; Panchet, Elephant Butte). It needs repeated surveys of the same reservoir, so it is
not survey-free.

**Stage–storage curve from satellites plus physics-constrained ML for one reservoir:** BATHYRES (SSRN 2026,
Itezhi-Tezhi, Zambia). Only the abstract listing was found; the method and checks are not verified. A single dam.

## Nothing found (candidate contributions, all with locked held-out sonar tests)

1. **Bottom-part (dead zone) silt model trained across many reservoirs and tested on held-out surveys.** It comes
   with a reliability tier that identifies itself. Search summary: "no paper explicitly models deposition within
   dead storage below minimum drawdown with ML" and "no paper separates dead from live storage, trains on many
   reservoirs, and validates on held-out surveys".
2. **Survey-free full capacity table (capacity at the full AND lowest usable level) for any dam,** checked against
   68 sonar surveys and beating standard practice (national rate + USBR area reduction):
   - full level: 8.5 % vs 12.3 %;
   - lowest usable level: tested.

   Closest prior work is one dam at a time and needs a survey or gauge (BATHYRES, Sentinel-2 + gauge).
3. **Survey-style bed and silt map for every dam,** placed by a model learned from ICESat-2 bed rise. It is no
   worse than USBR on the locked test, so the claim is "survey-free placement", not "better placement".
4. **Strict leakage control:** a dam's own survey is never used. Held-out fold models are used for surveyed dams.

## Systematic database search (OpenAlex, 2026-12-19)
Scopus is not available to us. OpenAlex (open index, more than 250 M works) was searched with 12 queries. The search
covered:
- dead storage + ML;
- dead storage prediction;
- vertical distribution / area reduction;
- EAR alternatives;
- capacity curve without a survey;
- stage–storage + ML;
- India capacity loss ML;
- survey-free estimates;
- ICESat-2 sediment;
- the Compendium;
- deposition below the minimum drawdown level.

The closest papers, with abstracts read:

**Total-loss models (not new):**
- Froehlich 2018 (E3S): India regression on catchment, area, volume, age.
- Estimating Reservoir Sedimentation Using ML (J. Hydrol. Eng. 2024): US RSI, about 400 dams, DNN, total loss.
- Country-wise global assessment (Sustainability 2022).
- Ebro basin framework (Water 2026): erosion maps + trap functions, calibrated on surveys.

**Elevation–capacity curve changing over time, ONE dam:**
- Wadi Fatimah (Hydrology 2026): needs a sediment rating curve + rainfall-runoff model.
- BATHYRES (SSRN 2026, Itezhi-Tezhi).
- Satellite level–area–storage reconstruction (WRM 2025).

**Distribution with height:** LRTM (Hydrol. Sci. J. 2026). It fits the trend over REPEATED surveys of the same
reservoirs, so it is not usable for a dam that was never surveyed.

**Result:** no paper found that (a) predicts dead-zone (below MDDL) silt for unsurveyed dams, or (b) builds the
capacity at full AND lowest usable level for any dam without a survey, tested on held-out sonar surveys across many
dams. Claim wording: "to our knowledge, based on searches of OpenAlex and the publisher literature". Do not say
"first" without a Scopus or Web of Science check by someone with access.

## Queries for faculty to run in Scopus / Scholar
- TITLE-ABS-KEY("dead storage" AND sediment* AND ("machine learning" OR "data-driven" OR regression) AND reservoir*)
- TITLE-ABS-KEY(("elevation-area-capacity" OR "stage-storage" OR "capacity table") AND sediment* AND (satellite OR
  "remote sensing") AND NOT bathymetr*)
- TITLE-ABS-KEY("sediment distribution" AND reservoir AND ("area reduction" OR "empirical area") AND (learn* OR model))
- "Compendium on silting of reservoirs" AND (model OR prediction)

## Sources
- https://www.nature.com/articles/s41893-026-01859-y
- https://www.nature.com/articles/s41467-026-76986-3
- https://eartharxiv.org/repository/object/16224/download/28050/
- https://www.researchgate.net/publication/397053120_Reservoir_sediment_deposition_behaviour_analysis_and_distribution_predictive_modelling
- https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7506826
- https://www.researchgate.net/publication/373092501_Estimating_Reservoir_Sedimentation_Rates_and_Storage_Capacity_Losses_Using_High-Resolution_Sentinel-2_Satellite_and_Water_Level_Data
- https://link.springer.com/article/10.1007/s12518-026-00732-z
- https://iwaponline.com/wpt/article/18/11/2901/98579/Reservoir-capacity-loss-and-sedimentation
- https://www.tandfonline.com/doi/full/10.1080/02626667.2014.993988
- https://essd.copernicus.org/articles/17/1743/2025/
- https://agupubs.onlinelibrary.wiley.com/doi/full/10.1029/2026WR044312
