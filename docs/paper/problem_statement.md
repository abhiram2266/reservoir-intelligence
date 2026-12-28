# Problem Statement

**Measuring silt in Indian reservoirs without a boat: a free, satellite-and-data approach to replace routine sonar surveys**

*Draft, 2026-12-24. Topic as approved by faculty on 2026-12-18: sediment only.*

---

## 1. Background

Dams store water for drinking, farming, power and flood control. Every river carries soil and sand, and when that water slows down inside a reservoir the soil settles to the bottom as silt. Each cubic metre of silt is a cubic metre of water the reservoir can no longer hold. Over the years a reservoir slowly fills up, much like a water tank that collects mud at the bottom.

In India this loss is large and steady. The Central Water Commission (CWC) collects reservoir resurvey results in its *Compendium on Sedimentation of Reservoirs in India* (CWC, 2024). In the 330 reservoirs resurveyed by hydrographic (sonar) survey, the average reservoir has lost about 14.8% of its live storage, or about 0.5% a year. At that rate a dam built in the 1970s has already lost about a quarter of its storage. Planning for water supply, irrigation, power and flood safety depends on knowing how much storage is really left.

## 2. The problem

**India does not know how much silt most of its reservoirs hold today, because the standard way to measure it, the sonar boat survey, is too slow and costly to repeat often.**

A hydrographic survey sends a boat with an echo sounder and a survey crew across the reservoir to map the bed. It is accurate, but:

1. **It is slow and costly.** One reservoir can take months, so surveys are rare.
2. **Coverage is very low.** India has more than 5,000 large dams (National Register of Large Dams; count to be confirmed), but the CWC Compendium lists only 548 reservoirs with any resurvey. Most dams have been surveyed once or never.
3. **Results go out of date.** Many surveys are decades old, and silt keeps building up after each one.
4. **Silt cannot be followed over time.** With one survey every 10 to 20 years, a sudden change, such as a big flood bringing in a lot of silt, goes unseen until the next survey.

## 3. Why existing alternatives are not enough

Several cheaper methods exist. Each one leaves an important gap:

| Existing method | What it does | What it cannot do |
|---|---|---|
| CWC satellite survey (SRS) (CWC, 2024; Goel et al., 2002; Jain & Jain, 2011) | Maps the water area on many dates and combines it with the dam's gauge levels to get the storage between the lowest and highest levels seen | Needs the dam's gauge records. **Blind below the lowest level seen**, so it cannot see silt in the dead storage (the always-wet bottom part, below the lowest usable level, MDDL). CWC itself lists this limit. |
| Empirical rules: national silt rate × catchment area × age, spread by depth with area-reduction curves (Borland & Miller, 1958) | Rough planning estimate for any dam | Typically 2.3 to 2.6 times off when checked against CWC sonar surveys in our tests |
| Global or national machine-learning models (e.g. RECLAIM, Minocha et al., 2025; ANN on 220 Indian reservoirs, Water 2022) | Predict total storage loss from dam and catchment facts | Give the **total** only. They do not split silt between the live and dead parts. They have not been tested on Indian sonar surveys with a held-back test set. |
| Satellite laser heights (ICESat-2) and bed mapping (e.g. 3D-LAKES, 2025) | Measure dry lake-bed heights when the water is low | Indian dams rarely drop below MDDL, and the muddy water hides the bed. These methods treat silted spots as errors rather than measuring them. |
| Optical satellite images (Landsat, Sentinel-2) | Show the water area | Monsoon clouds hide July and August, the months when most silt arrives. |

## 4. Research gaps (in priority order)

1. **Silt in the dead storage.** We found no satellite method that measures silt below MDDL, yet in CWC sonar surveys a median of about 34% of all silt sits in this zone. It matters because outlets and power intakes sit there.
2. **All-India, automatic coverage.** Present methods are run one dam at a time, by hand, and need data (gauge records, surveys) that most dams lack.
3. **Honest error ranges and a fair test against sonar.** Most published results do not report how wrong the method can be for a dam it has never seen, or test on a set of dams kept back before tuning.
4. **Landsat and Sentinel disagree** on water area for the same day, which adds error to any satellite storage curve.
5. **Monsoon clouds** hide the peak silt months.
6. **Methods from abroad are untested in India.** Most were built on US or European dams with clearer water and steadier operation.

## 5. Research question

> **Using only free data, can we estimate how much silt each Indian reservoir holds, including the silt in its dead storage, accurately enough to be a useful alternative to routine sonar surveys, and how accurate is it against independent sonar surveys?**

Sub-questions:

- Q1. How well can silt below MDDL be predicted for a dam that has never been surveyed?
- Q2. How well can the total silt, and the storage left today, be estimated for every reservoir in India?
- Q3. Can the method tell in advance when its own answer is reliable?
- Q4. Does it do better than standard engineering practice (empirical rate and area-reduction curves) on the same dams?

## 6. Objectives

1. Build a free workflow that gives, for any Indian reservoir, today's silt volume, the silt in the dead zone and in the live zone, and the remaining storage, each with an error range.
2. Use only free data: Landsat, Sentinel-1 and -2, SWOT, ICESat-2, SRTM and other free elevation models, the Global Dam Watch dam list, and official dam registers and daily water levels.
3. Cover **all** Indian reservoirs automatically, with a fallback method for dams that lack some of the data.
4. Update the results at least monthly as new satellite data arrives.
5. Present each dam's result as a sheet in the same form as a sonar survey report, so engineers can use it the way they use survey results.

## 7. Rules for testing (to keep the results honest)

- **Sonar surveys are only used to check results.** A dam's own survey is never an input for that dam. For surveyed dams, the answer shown comes from a model that never saw that dam.
- **Only hydrographic (sonar) surveys count as truth.** Satellite (SRS) surveys are never used as truth.
- **Locked test set.** A set of test dams is chosen and set aside before any tuning, and tested only once.
- **Compared with standard practice** on the same dams, with a proper statistical test.
- **Every number is labelled** as measured, from satellite, modelled or projected, and failures are reported too.
- **No claim of "first"** until a full Scopus and Google Scholar search is done. Until then the paper says "not found in our search".

## 8. Scope and limits

- **Area:** India, all reservoirs in the Global Dam Watch list. Sonar truth comes from the CWC Compendium 2024 (hydrographic surveys in Appendices II and IV).
- **Topic:** sediment and storage only. Dam leaks and seepage are out of scope (faculty decision, 2026-12-18).
- **Known limits:** satellites cannot see the bed under deep or muddy water. Silt is a small difference between two large volumes, so small errors in either volume become big errors in the silt figure. Operators' level-storage tables are not always consistent. The Earth Engine free quota is limited.

## 9. Expected outcome and how success is judged

The work succeeds if, on the locked set of sonar-surveyed dams:

- the dead-zone silt estimate has a clearly smaller error than the baseline, with a significant paired test;
- the total silt and storage-left estimates beat the national empirical method;
- the stated error ranges hold, so a 90% range contains the sonar value for about 90% of dams;
- the method runs for every Indian reservoir at no cost and updates every month.

The aim is not to remove sonar surveys entirely. It is to give a free, regular, all-India estimate between surveys, and to show which dams most need a boat survey next.

## Key references (to verify before submission)

- CWC (2024). *Compendium on Sedimentation of Reservoirs in India*, Vol. I.
- Borland, W. M. & Miller, C. R. (1958). Distribution of sediment in large reservoirs.
- Goel, M. K., Jain, S. K. & Agarwal, P. K. (2002). Assessment of sediment deposition rate in Bargi reservoir using remote sensing.
- Jain, S. K. & Jain, S. K. (2011). Reservoir sedimentation studies in India (National Institute of Hydrology).
- Yao, F. et al. (2023). Satellite-based sedimentation in US reservoirs. *Geophysical Research Letters*.
- Minocha, S., Hossain, F. et al. (2025). RECLAIM. SSRN preprint.
- 3D-LAKES (2025). ICESat-2 based lake bathymetry.
- Chaudhuri, D. (2006). Empirical sediment distribution in reservoirs.
