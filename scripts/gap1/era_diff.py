"""Gap 1b round 8: silt between two eras from the satellite compared WITH ITSELF (no design table, no survey input).
Era A 2002-2011: Landsat 5/7 water areas paired with DAHITI altimetry levels (linear interpolation between passes
<= 40 days apart). Era B 2016-2026: Landsat 8/9 areas (same 30 m class of sensor) paired with gauge levels.
Lost volume in the common level band = integral of (A_A(h) - A_B(h)) dh, isotonic curves, bootstrap 90% range.
Scored against the CWC survey's average live-zone rate (% of live capacity per year)."""
import sys, json, glob
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.isotonic import IsotonicRegression
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store
GAUGE = ("CEA official", "CWC weekly bulletin")

def interp_levels(lv, dates, maxgap=40):
    lv = lv.sort_values("date"); t = lv.date.values.astype("datetime64[D]").astype(float); y = lv.level_m.values
    out = []
    for d in dates.values.astype("datetime64[D]").astype(float):
        i = np.searchsorted(t, d)
        if 0 < i < len(t) and t[i] - t[i-1] <= maxgap: out.append(y[i-1] + (y[i]-y[i-1])*(d-t[i-1])/(t[i]-t[i-1]))
        elif i < len(t) and t[i] == d: out.append(y[i])
        else: out.append(np.nan)
    return np.array(out)

def pairs_era(rid, y0, y1, level_src, sensors):
    w = store.read_df(rid, "water", ["date"]); lv = store.read_df(rid, "levels", ["date"])
    w = w[(w.date.dt.year >= y0) & (w.date.dt.year <= y1) & w.sensor.isin(sensors) & w.usable.astype(bool) & (w.clear_frac >= 0.9)]
    if "outlier" in w: w = w[~w.outlier.astype(bool)]
    l = lv[lv.source.isin(level_src)]
    if not len(w) or not len(l): return pd.DataFrame()
    l = l.assign(level_m=l.level_m + l.offset_m.fillna(0)) if "offset_m" in l else l
    l = l.groupby("date", as_index=False).level_m.mean()
    w = w.assign(level_m=interp_levels(l, w.date, 40 if "DAHITI" in level_src else 3))
    return w.dropna(subset=["level_m"])[["date", "level_m", "area_km2", "sensor"]]

def vol(p, z):
    return np.trapezoid(IsotonicRegression(out_of_bounds="clip").fit(p.level_m, p.area_km2).predict(z), z)

def one(rid, B=300):
    A = pairs_era(rid, 2002, 2011, ("DAHITI",), ("L5", "L7"))
    Bp = pairs_era(rid, 2016, 2026, GAUGE + ("DAHITI",), ("L8", "L9"))
    if len(A) < 12 or len(Bp) < 12: return dict(rid=rid, nA=len(A), nB=len(Bp), skip="too few pairs")
    lo = max(A.level_m.quantile(.05), Bp.level_m.quantile(.05)); hi = min(A.level_m.quantile(.95), Bp.level_m.quantile(.95))
    if hi - lo < 1: return dict(rid=rid, nA=len(A), nB=len(Bp), skip="no common band")
    z = np.linspace(lo, hi, 300); dt = (Bp.date.mean() - A.date.mean()).days / 365.25
    lost = vol(A, z) - vol(Bp, z); rng = np.random.default_rng(0); bs = []
    for _ in range(B):
        bs.append(vol(A.sample(len(A), replace=True, random_state=rng.integers(1e9)), z) - vol(Bp.sample(len(Bp), replace=True, random_state=rng.integers(1e9)), z))
    return dict(rid=rid, nA=len(A), nB=len(Bp), lo=lo, hi=hi, years=dt, band_vol_A=vol(A, z), lost_mcm=lost, lost_p05=np.quantile(bs, .05), lost_p95=np.quantile(bs, .95), rate_mcm_yr=lost/dt)

if __name__ == "__main__":
    rows = []
    for f in glob.glob(str(ROOT/"data/results/gdw-*/levels_info.json")):
        rid = Path(f).parent.name; s = (json.load(open(f)).get("sources") or {}).get("DAHITI") or {}
        if s.get("status") != "ok": continue
        r = one(rid); vs = (store.read_json(rid, "validation_survey") or {}).get("survey") or {}
        for k in ("gross", "live"):
            q = vs.get(k)
            if q and q.get("loss_mcm") and q["year_survey"] > q["year_built"]: r[f"{k}_rate_true"] = q["loss_mcm"]/(q["year_survey"]-q["year_built"]); r[f"{k}0"] = q["initial_mcm"]
        r["name"] = vs.get("name"); rows.append(r)
    d = pd.DataFrame(rows); d.to_csv(ROOT/"data/benchmark/gap1_era_diff.csv", index=False)
    cols = [c for c in ["rid","name","nA","nB","lo","hi","years","band_vol_A","lost_mcm","lost_p05","lost_p95","rate_mcm_yr","live_rate_true","gross_rate_true","skip"] if c in d]
    print(d[cols].round(2).to_string())
