"""Where does the satellite-corrected silt error come from, and does better use of the images lower it? EXPLORE dams only.
 1. oracle swaps: put the survey's own figure in for one input at a time (diagnosis only, never a method)
 2. image variants: which area-level pairs are used and how the curve is drawn"""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
from joblib import Parallel, delayed
from sklearn.isotonic import IsotonicRegression
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import satsilt, storage, store  # noqa: E402
d = pd.read_csv(ROOT / "data/benchmark/sat_bayes.csv").merge(pd.read_csv(ROOT / "data/benchmark/sat_quality.csv")[["rid", "impl", "cover", "frl", "mddl"]], on="rid")
d = d[(d.src != "too large") & (d.impl <= 1) & (d.cover >= .8) & (d.part == "EXPLORE") & d.A.notna()].reset_index(drop=True)
sv = [(store.read_json(r, "validation_survey") or {}).get("survey") or {} for r in d.rid]
g = lambda k, f: pd.Series([(s.get(k) or {}).get(f) for s in sv], dtype=float)
d["l0"], d["ll"] = g("live", "initial_mcm"), g("live", "loss_mcm"); d["dl"] = d.truth - d.ll; d["sh"] = (d.A - d.dead) / (d.live - d.slive)
def score(lab, meas, x):
    n = np.array([satsilt.fuse(a, b, c)[0] if b == b else a for a, b, c in zip(x.model, meas, x.cap)]); e = abs(n / x.truth - 1) * 100; l = abs(np.log(n / x.truth)); l0 = abs(np.log(x.model / x.truth))
    print(f"  {lab:44s} n={len(x):2d} silt {e.median():5.1f}%  mean log {l.mean():.3f}  within25 {np.mean(e < 25):.0%}  better than model {int((l < l0).sum())}  raw measurement miss {(abs(meas - x.truth) / x.cap * 100).median():.1f}% of capacity")
print("ORACLE SWAPS (dams whose survey splits usable / bottom part)"); x = d[d.ll.notna() & d.sh.notna()]
print(f"  model alone {(abs(x.model / x.truth - 1) * 100).median():.1f}%"); score("as in the app", x.A, x)
score("true starting usable capacity", (x.l0 - x.slive) * x.sh + x.dead, x); score("true usable capacity today", x.live - (x.l0 - x.ll) + x.dead, x)
score("true bottom-part silt", (x.live - x.slive) * x.sh + x.dl, x); score("true start and bottom", (x.l0 - x.slive) * x.sh + x.dl, x); score("true start and today", x.ll + x.dead, x)
def vol(p, lo, hi, curve):
    if len(p) < 12: return np.nan
    if curve == "poly": c = storage.live_capacity(p, lo, hi, n_boot=1); return c["live_mcm"] if c else np.nan
    z, a = p.level_m.values, p.area_km2.values
    for _ in range(2):
        m = IsotonicRegression(out_of_bounds="clip").fit(z, a); r = a - m.predict(z); s = 1.4826 * np.median(abs(r - np.median(r))); k = abs(r) < 3.5 * max(s, 1e-6)
        if curve == "upper": k &= r > -1.5 * max(s, 1e-6)     # missed water is far more common than false water
        z, a = z[k], a[k]
    m = IsotonicRegression(out_of_bounds="clip").fit(z, a); q = np.linspace(lo, hi, 400); v = m.predict(q); b = z.min()
    if lo < b: v = np.where(q < b, np.interp(q, [lo, b], [m.predict([b])[0] * .7, m.predict([b])[0]]), v)
    return float(np.trapezoid(v, q))
SEL = {"all images (now)": lambda p: p, "Sentinel-2 only": lambda p: p[p.sensor == "S2"], "clear sky >= 0.95": lambda p: p[p.clear_frac >= .95], "S2 + clear >= 0.95": lambda p: p[(p.sensor == "S2") & (p.clear_frac >= .95)],
       "same-day gauge": lambda p: p[p.gap_days == 0], "last 5 years": lambda p: p[p.date.dt.year >= p.date.dt.year.max() - 4], "Nov-May only (no monsoon haze)": lambda p: p[~p.date.dt.month.isin([6, 7, 8, 9, 10])]}
def one(i):
    r = d.loc[i]; p = store.read_df(r.rid, "pairs", ["date"]); p = p[p.date.dt.year >= p.date.dt.year.max() - 9]; return {(s, c): vol(f(p), r.mddl, r.frl, c) for s, f in SEL.items() for c in ("poly", "isotonic", "upper")}
V = pd.DataFrame(Parallel(8)(delayed(one)(i) for i in d.index)); print("\nIMAGE VARIANTS (missing -> model alone)"); tl = d.l0 - d.ll
for k in V: v = V[k]; m = abs(v / tl - 1) * 100; print(f"{k[0]:32s}{k[1]:9s} usable space vs sonar: median miss {m.median():.1f}% bias {((v / tl - 1) * 100).median():+.1f}%", end=""); score("", (d.live - v) * d.sh.fillna(1) + d.dead, d)
