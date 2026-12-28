"""Gap 1, feasibility test: can satellites measure silt in the LIVE zone (original live capacity - today's)?
Compares our satellite live-silt rate with the CWC survey's live-silt rate for every matched dam.
Rates are used (not totals) because the satellite curve (mid-year ~2022) and the survey are from different years.

    python scripts/gap1/live_test.py
"""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
rows = []
for f in glob.glob(str(ROOT / "data/results/gdw-*/validation_survey.json")):
    j = json.load(open(f))
    s, sat, c = (j.get("survey") or {}).get("live"), j.get("satellite") or {}, j.get("comparison") or {}
    if not s or not sat.get("live_mcm") or not s.get("loss_mcm") or s["year_survey"] <= s["year_built"]:
        continue
    yrs = sat.get("years") or [2017, 2026]
    sat_mid = (yrs[0] + yrs[-1]) / 2
    if sat_mid <= s["year_built"]:
        continue
    sat_loss = s["initial_mcm"] - sat["live_mcm"]
    rows.append({"rid": Path(f).parent.name, "name": (j["survey"] or {}).get("name"), "built": s["year_built"],
                 "survey_year": s["year_survey"], "live0": s["initial_mcm"],
                 "survey_rate": s["loss_mcm"] / (s["year_survey"] - s["year_built"]),
                 "sat_rate": sat_loss / (sat_mid - s["year_built"]),
                 "measured_share": sat.get("measured_share"), "sat_loss": sat_loss, "survey_loss": s["loss_mcm"]})
d = pd.DataFrame(rows)
d["survey_pct"] = 100 * d.survey_rate / d.live0          # % of live capacity lost per year
d["sat_pct"] = 100 * d.sat_rate / d.live0
d["err_pp"] = d.sat_pct - d.survey_pct                   # error in percentage points per year
d.to_csv(ROOT / "data/benchmark/gap1_live_test.csv", index=False)

def report(x, tag):
    ok = x[x.sat_rate > 0]
    r = stats.spearmanr(x.sat_pct, x.survey_pct)
    ratio = (ok.sat_rate / ok.survey_rate)
    print(f"\n== {tag}: {len(x)} dams ({(x.sat_rate <= 0).sum()} with satellite showing NO loss)")
    print(f"survey loss: median {x.survey_pct.median():.2f}% of live capacity per year")
    print(f"satellite  : median {x.sat_pct.median():.2f}%/yr")
    print(f"rank match (Spearman) {r.statistic:.2f}, p={r.pvalue:.1e}")
    print(f"median |error| {x.err_pp.abs().median():.2f} percentage points/yr; bias {x.err_pp.median():+.2f}")
    print(f"within 2x of survey rate: {((ratio >= .5) & (ratio <= 2)).sum()} of {len(x)} ({100*((ratio >= .5) & (ratio <= 2)).sum()/len(x):.0f}%)")
    print(f"total-loss error as % of live capacity: median {(100*(x.sat_loss - x.survey_loss).abs()/x.live0).median():.1f}%")
report(d, "all matched dams")
report(d[d.measured_share >= 0.8], "live zone >=80% seen by satellite")


# ---- widened test: FRL from CEA or CWC weekly; MDDL from CEA, else where CWC weekly live storage reaches zero
def widened():
    sys.path.insert(0, str(ROOT))
    from ris import storage, store
    est = pd.read_csv(ROOT / "data/benchmark/gap1_mddl_est.csv").set_index("rid")
    out = []
    for f in glob.glob(str(ROOT / "data/results/gdw-*/validation_survey.json")):
        rid = Path(f).parent.name
        j = json.load(open(f)); s = (j.get("survey") or {}).get("live")
        if not s or not s.get("loss_mcm") or s["year_survey"] <= s["year_built"]:
            continue
        cea = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}
        wk = store.read_df(rid, "cwc_weekly", ["date"])
        frl = cea.get("frl_m") or (float(wk.frl_m.dropna().median()) if wk is not None and "frl_m" in wk and wk.frl_m.notna().any() else None)
        mddl, msrc = cea.get("mddl_m"), "CEA"
        if mddl is not None and frl and not (frl - 150 < mddl < frl):   # impossible official value (typo)
            mddl = None
        if mddl is None and rid in est.index:
            mddl, msrc = float(est.loc[rid, "mddl_est"]), "CWC weekly zero-live"
        if not frl or mddl is None or not (mddl < frl):
            continue
        pairs = store.read_df(rid, "pairs", ["date"])
        if pairs is None or not len(pairs):
            continue
        recent = pairs[pairs.date.dt.year >= pairs.date.dt.year.max() - 9]
        cap = storage.live_capacity(recent, mddl, frl)
        if not cap:
            out.append({"rid": rid, "skip": "satellite record does not span MDDL-FRL"}); continue
        mid = (cap["years"][0] + cap["years"][-1]) / 2
        loss = s["initial_mcm"] - cap["live_mcm"]
        out.append({"rid": rid, "name": j["survey"]["name"], "mddl_src": msrc, "live0": s["initial_mcm"],
                    "survey_pct": 100 * s["loss_mcm"] / (s["year_survey"] - s["year_built"]) / s["initial_mcm"],
                    "sat_pct": 100 * loss / (mid - s["year_built"]) / s["initial_mcm"],
                    "sat_loss": loss, "survey_loss": s["loss_mcm"], "measured_share": cap.get("measured_share"),
                    "p05": s["initial_mcm"] - cap["live_p95_mcm"], "p95": s["initial_mcm"] - cap["live_p05_mcm"]})
    w = pd.DataFrame(out)
    print("\n\n######## WIDENED:", len(w), "surveyed dams tried;", w.get("skip", pd.Series()).notna().sum(), "skipped (record too short)")
    w = w[w.get("skip", pd.Series(index=w.index)).isna()].copy()
    w["sat_rate"], w["survey_rate"] = w.sat_pct, w.survey_pct
    w["err_pp"] = w.sat_pct - w.survey_pct
    w.to_csv(ROOT / "data/benchmark/gap1_live_test_wide.csv", index=False)
    report(w, "widened, all")
    report(w[w.measured_share >= 0.8], "widened, live zone >=80% seen")
    inside = ((w.survey_loss >= w.p05) & (w.survey_loss <= w.p95)).mean()
    print(f"survey loss inside our 5-95% range: {100*inside:.0f}% of dams")
widened()
