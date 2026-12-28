"""Gap 1b round 5: live-zone silt measured ONLY where the satellite saw it (no extrapolation), against the dam's own
gauge table on the same datum.
  satellite volume in band [L1,L2] = integral of the satellite area-level curve (isotonic fit of water area vs gauge level,
      last 10 years, gauge-read levels only, clear photos)
  table volume in the same band   = CWC weekly live storage at L2 minus at L1 (operator's table, isotonic in level)
  band silt %                     = (table - satellite) / table
Truth: CWC hydrographic live-zone survey, loss % of original live capacity (assumes silt % similar across the live zone).
Also reports satellite vs table AGREEMENT ITSELF, which needs no survey."""
import sys, json, glob
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.isotonic import IsotonicRegression
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store
GAUGE = ("CEA official", "CWC weekly bulletin", "DAHITI", "India-WRIS", "Gauge")

def band(rid, min_band_share=0.5, years=10, src="gauge"):
    p = store.read_df(rid, "pairs", ["date"]); w = store.read_df(rid, "cwc_weekly", ["date"])
    if p is None or w is None or "live_bcm" not in w: return None
    w = w.dropna(subset=["level_m", "live_bcm"])
    if len(w) < 30: return None
    p = p[(p.date.dt.year >= p.date.dt.year.max() - years + 1) & (p.clear_frac >= 0.9)]
    if src == "gauge": p = p[p.level_source.isin(GAUGE)]
    if len(p) < 25: return None
    lo, hi = np.quantile(p.level_m, [.02, .98]); wlo, whi = w.level_m.quantile([.0, 1.0])
    L1, L2 = max(lo, wlo), min(hi, whi)
    if L2 - L1 < 1: return None
    a = IsotonicRegression(out_of_bounds="clip").fit(p.level_m, p.area_km2)
    v = IsotonicRegression(out_of_bounds="clip").fit(w.level_m, 1000 * w.live_bcm)
    z = np.linspace(L1, L2, 400); sat = np.trapezoid(a.predict(z), z)          # km2 * m = MCM
    tab = float(v.predict([L2])[0] - v.predict([L1])[0])
    cap = float(1000 * w.live_cap_bcm.median()) if "live_cap_bcm" in w else np.nan
    if tab <= 0 or tab / cap < min_band_share: return dict(rid=rid, skip="band too small", band_share=tab / cap if cap else np.nan)
    return dict(rid=rid, L1=L1, L2=L2, sat_mcm=sat, table_mcm=tab, table_cap=cap, band_share=tab / cap, band_silt_pct=100 * (tab - sat) / tab, n_pairs=len(p))

if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "gauge"
    rows = []
    for f in glob.glob(str(ROOT / "data/results/gdw-*/validation_survey.json")):
        rid = Path(f).parent.name; j = json.load(open(f)); s = (j.get("survey") or {}).get("live")
        r = band(rid, src=src)
        if not r or "skip" in r: continue
        if s and s.get("loss_mcm") and s["year_survey"] > s["year_built"]:
            r.update(name=j["survey"]["name"], live0=s["initial_mcm"], survey_pct=100 * s["loss_mcm"] / s["initial_mcm"], survey_year=s["year_survey"],
                     built=s["year_built"], tbl_vs_live0=r["table_cap"] / s["initial_mcm"])
        rows.append(r)
    d = pd.DataFrame(rows); d.to_csv(ROOT / f"data/benchmark/gap1_band_test_{src}.csv", index=False)
    print(f"dams with satellite band + gauge table: {len(d)}; band covers median {100*d.band_share.median():.0f}% of the live zone")
    print(f"band silt (no survey used): median {d.band_silt_pct.median():+.1f}%, IQR {d.band_silt_pct.quantile(.25):+.1f} to {d.band_silt_pct.quantile(.75):+.1f}")
    t = d.dropna(subset=["survey_pct"]).copy()
    if len(t):
        # survey loss moved to the satellite epoch (~mid of last 10 years) at the survey's own average rate
        t["survey_now"] = t.survey_pct * (2021.5 - t.built) / (t.survey_year - t.built)
        t["table_is_original"] = (t.tbl_vs_live0 - 1).abs() <= 0.03
        for tag, m in (("all surveyed", t), ("gauge table = original design (+-3%)", t[t.table_is_original])):
            e = m.band_silt_pct - m.survey_now
            from scipy.stats import spearmanr
            print(f"\n{tag}: n={len(m)} | median error {e.median():+.2f} pp | median |error| {e.abs().median():.2f} pp of capacity | survey silt median {m.survey_now.median():.1f}% | "
                  f"rank rho {spearmanr(m.band_silt_pct, m.survey_now).correlation:.2f} | % error median {100*(e.abs()/m.survey_now).median():.0f}%")
        print(t.sort_values("band_silt_pct")[["rid","name","band_share","tbl_vs_live0","band_silt_pct","survey_pct","survey_now","survey_year","n_pairs"]].round(2).to_string())
