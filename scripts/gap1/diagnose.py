"""Gap 1 diagnosis: where does the error in satellite live-zone silt come from? Hydrographic (sonar) truth only.

Error pieces per dam (all in % of original live capacity):
  total   = satellite live loss (to ~2022) - survey live loss scaled to the same age (constant rate)
Candidate causes tested: MDDL source, share of live zone seen, level source (gauge vs satellite), years between
survey and satellite epoch, reservoir size, drawdown depth.
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ris import store

w = pd.read_csv(ROOT / "data/benchmark/gap1_live_test_wide.csv")
t = pd.read_csv(ROOT / "data/benchmark/gap1_truth.csv")
t["k"] = t.name_river.str.lower().str.replace(r"\W", "", regex=True).str[:18]
rows = []
for _, r in w.iterrows():
    vs = store.read_json(r.rid, "validation_survey") or {}
    sv = vs.get("survey") or {}; live = sv.get("live") or {}
    k = "".join(ch for ch in (sv.get("name") or "").lower() if ch.isalnum())[:18]
    m = t[(t.k == k) & (t.year_survey == live.get("year_survey"))]
    method = m.method.iloc[0] if len(m) else "unmatched"
    li = (store.read_json(r.rid, "levels_info") or {}).get("sources") or {}
    gauge = any(s in li and (li[s] or {}).get("status") == "ok" for s in ("CEA official", "CWC weekly"))
    sat = vs.get("satellite") or {}
    age_sat = 2022 - live["year_built"]; age_sv = live["year_survey"] - live["year_built"]
    sv_loss_now = live["loss_mcm"] * age_sat / age_sv
    rows.append({**r.to_dict(), "method": method, "gauge_levels": gauge, "years_apart": 2022 - live["year_survey"],
                 "err_pct_live": 100 * (r.sat_loss - sv_loss_now) / r.live0,
                 "survey_pct_live_now": 100 * sv_loss_now / r.live0})
d = pd.DataFrame(rows)
d.to_csv(ROOT / "data/benchmark/gap1_diagnose.csv", index=False)
print(d.method.value_counts().to_dict())
h = d[d.method == "hydrographic"]
print(f"\nHYDROGRAPHIC ONLY: {len(h)} dams")
print(f" survey silt by ~2022: median {h.survey_pct_live_now.median():.1f}% of live capacity")
print(f" satellite error: median {h.err_pct_live.median():+.1f}%  |error| median {h.err_pct_live.abs().median():.1f}%  (signal/noise {h.survey_pct_live_now.median()/h.err_pct_live.abs().median():.1f})")
base = np.array([np.median(np.delete(h.survey_pct.values, i)) for i in range(len(h))])
print(f" rate error: satellite {np.abs(h.sat_pct-h.survey_pct).median():.3f} vs average-guess {np.abs(base-h.survey_pct).median():.3f} pp/yr")
print("\n|error| (% of live) by possible cause:")
for col in ["mddl_src", "gauge_levels"]:
    print(" ", col, h.groupby(col).err_pct_live.apply(lambda x: f"n={len(x)} median|e|={x.abs().median():.1f} bias={x.median():+.1f}").to_dict())
for col in ["measured_share", "years_apart", "live0"]:
    r = stats.spearmanr(h[col], h.err_pct_live.abs())
    print(f"  {col}: Spearman with |error| {r.statistic:+.2f} (p={r.pvalue:.2f})")
print("\nworst 8:")
print(h.reindex(h.err_pct_live.abs().sort_values(ascending=False).index)[["name","mddl_src","gauge_levels","measured_share","survey_pct_live_now","err_pct_live"]].head(8).round(2).to_string())
