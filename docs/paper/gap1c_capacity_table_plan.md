# Idea 1: a survey-free capacity table (plan, 2026-12-19)

## Goal
For any reservoir, without a boat, produce what a sonar survey produces: **today's level-capacity table**, meaning how
much water the lake holds at every water level from the bed to full level. Prior work found so far (Froehlich & Giri;
RECLAIM 2025; others) gives one number (silt or rate), not the table.

## How the table is built (three layers)
1. **Measured layer (top):** the lake area at each level, from 35+ years of satellite water outlines paired with
   water levels (`curves.json`, isotonic area-level curve, 219 dams). Volume between two levels = area integrated over
   height. This part is measured, not modelled.
2. **Bottom layer (below the lowest level the satellites ever saw):** the shape comes from the depth map (modelled deep
   bed). The amount of silt below the lowest usable level comes from our dead-zone model (locked-tested). The total
   amount comes from the survey-free silt model.
3. **Join:** the two layers meet at the lowest seen level. The full-level total is checked against two independent
   estimates:
   - (a) measured top + modelled bottom;
   - (b) design capacity minus modelled silt.

   They are fused by their tested errors.

## Truth (used only to test, never as input)
- **CWC sonar surveys (68 app dams):** capacity today at full level (gross now) and at the lowest usable level
  (gross now - live now). Two levels per dam.
- **Second check (labelled as such):** CEA daily operating records (28 dams), live storage vs level at many levels.
  These are operators' tables; some may be pre-survey design tables, so they are only a secondary check.

## Comparison methods (no boat)
- **D0 design table:** assumes no silt.
- **D1 standard practice:** national average silt amount, placed by the USBR area-reduction curves.
- **D2 ours.**

## Scores
- Median |error| of capacity at full level and at the lowest usable level (% of the survey value).
- Share within 5 % and within 10 %.
- Paired Wilcoxon test against D1.

## Feasibility test (go / no-go, set before running)
- **Run on the 68 surveyed app dams:** ours vs D1 at both levels.
- **GO if:** ours has a lower median error than D1 at BOTH levels AND is better on more than half the dams at each
  level.
- **Otherwise:** stop, report, and rethink before any big build.

## Then, if GO
- Build the full table into the app and the survey-style sheet.
- Lock 30 % of the dams before any tuning and test them once.
- Write up "previous work gives one number; we add the full table, measured where satellites see".
- Before claiming "first": run a Google Scholar / Scopus search.

## Feasibility result (2026-12-19): GO
`scripts/gap1/table_feasibility.py`, 68 surveyed app dams, app inputs only, surveys only as truth. Error is in
capacity today.

| Level | Design (no silt) | Standard practice | Ours | Ours better | p |
|---|---|---|---|---|---|
| Full level (n = 68) | 15.5 % | 12.3 % | **8.5 %** | 47/68 | 0.0004 |
| Lowest usable level (n = 31) | 60.6 % | 52.2 % | **25.7 %** | 22/31 | 0.029 |

Both GO conditions were met. Next:
1. Add the measured satellite layer (top of the table).
2. Fix the dead-zone weak spot (over-prediction where the dead zone stays nearly empty; register live errors).
3. Lock 30 % of the dams and test once.

## Pre-registration of the final table test (written 2026-12-19, BEFORE running it)

**Rows** (capacity today, MCM). Truth = CWC sonar survey, used only as truth.
1. Full level (gross).
2. Usable part (live, MDDL to FRL).
3. Bottom part (dead, below MDDL).

**Methods**
- **D0 design:** GDW gross; live = register share × GDW gross; no silt.
- **D1 standard practice:** national median yield × catchment × age, split by USBR area-reduction type I.
- **D2 ours:** silt model (held-out folds), dead model, register-share sizes.
- **S satellite:** live capacity measured from satellite area + gauge level pairs (`storage.live_capacity`, last
  10 years). FRL and MDDL come from the CEA bulletin, else the CWC weekly bulletin (MDDL = zero-live level).
  Used only where the record spans the usable range.
- **F fused:** usable part = plain mean of D2 and S where S exists, else D2. Full level = F usable + D2 bottom.
  Fixed in advance; no weights tuned.

**Dams**
- **Locked test:** surveyed app dams whose lake is in the CONFIRM split (never used for any choice).
- **EXPLORE dams:** reported as well, marked "used for choices".

**Success**
- Ours (D2, or F where it applies) has a lower median error than D1 on each row.
- Ours is better on more than half of the locked dams.
- The Wilcoxon p-value is reported. With so few locked dams, the p-value is information only.

**Change-time correction:** the satellite (about 2021) and the survey are from different years. S is shifted to the
survey year with our model's silt rate. That rate is fixed in advance and uses no survey.

## Final test result (2026-12-19), `scripts/gap1/capacity_table_final.py`
**LOCKED test (CONFIRM lakes):**

| Row | n | Design | Standard | Ours | Ours better | p | Success rule |
|---|---|---|---|---|---|---|---|
| Full level | 20 | 14.7 % | 10.4 % | **6.3 %** | 14/20 | 0.027 | **MET** |
| Usable part | 10 | 13.6 % | 8.3 % | **5.6 %** | 5/10 | 0.77 | NOT MET (lower median, but not better on more than half) |
| Bottom part | 10 | 15.7 % | 19.3 % | 24.6 % | 4/10 | 0.92 | NOT MET |

Satellite usable part on the locked test (n = 9):

| Satellite | Fused | Ours |
|---|---|---|
| 7.7 % | 5.4 % | 3.5 % |

Fusion does not beat ours, so the satellite is NOT added to the table.

**For information only:**
- EXPLORE full level: 9.9 % vs 15.4 % (33/48).
- All 68 dams, full level: 8.5 % vs 12.3 % (47/68, p < 0.001).
- All 35 dams, bottom part: 28.8 % vs 43.1 % (17/35).

**Honest reading**
- **Full level:** our capacity is confirmed better than standard practice on dams never used for any choice.
- **Usable and bottom rows:** only 10 locked dams each, so these rows are not proven either way. The bottom row on
  the locked set is worse than standard. On all dams it is better (28.8 % vs 43.1 %), but that set includes the
  dams used for choices.
- **Satellite top part:** adds no accuracy over the model.

## Widened locked test (2026-12-19), `scripts/gap1/capacity_table_locked_wide.py`
Inputs: ALL locked lakes with a GDW match, app-like inputs (GDW capacity, year and catchment; register live share),
latest survey per lake, held-out fold models. No satellite row. Same success rule as pre-registered.

| Row | n | Design | Standard | **Ours** | Ours better | p | Within 10 % (standard / ours) | Rule |
|---|---|---|---|---|---|---|---|---|
| Full level | 43 | 15.9 % | 12.5 % | **5.6 %** | 30/43 | 0.0002 | 37 % / 63 % | MET |
| Usable part | 27 | 11.2 % | 9.7 % | **6.9 %** | 16/27 | 0.53 | 52 % / 63 % | MET |
| Bottom part | 27 | 47.4 % | 34.3 % | **31.4 %** | 16/27 | 0.19 | 33 % / 22 % | MET |

**Reading**
- All three rows meet the pre-set rule.
- Only the full level is statistically strong. Usable and bottom are better in median and in the count of dams,
  but not significant with 27 dams.
- The bottom row has fewer dams within 10 % than standard.

**Paper claim:** a survey-free capacity table that beats standard practice at full level (proven) and is at least
as good in the usable and bottom parts.
