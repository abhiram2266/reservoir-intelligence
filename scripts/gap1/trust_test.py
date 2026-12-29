"""How much trust does each kind of satellite reading deserve? The error size (sigma) is learned with the tested dam left out. Dams already opened: exploratory."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, sys; sys.path.insert(0, ".")
from scipy.stats import wilcoxon
from ris import satsilt
S = np.array([.02, .03, .04, .05, .07, .1, .15, .2, .3, .5, 1.]); f = satsilt._F
def fuse(mod, meas, cap, sig, tau=.95, nu=2):
    lp = -.5 * ((np.log(f) - np.log(min(mod / cap, .95))) / tau) ** 2 - (nu + 1) / 2 * np.log1p(((f - meas / cap) / sig) ** 2 / nu); return float(f[np.argmax(lp)] * cap)
a = pd.read_csv("data/benchmark/sat_bayes.csv").merge(pd.read_csv("data/benchmark/sat_quality.csv")[["rid", "impl", "cover", "msrc"]], on="rid"); a = a[(a.src != "too large") & (a.impl <= 1) & (a.cover >= .8) & a.A.notna()].rename(columns={"A": "meas"})
b = pd.read_csv("data/benchmark/fresh_test_dams.csv")
def run(lab, d):
    d = d.reset_index(drop=True); L = np.array([[abs(np.log(fuse(r.model, r.meas, r.cap, s) / r.truth)) for s in S] for r in d.itertuples()]); l0 = abs(np.log(d.model / d.truth)).values; k = [np.argmin(np.delete(L, i, 0).mean(0)) for i in range(len(d))]; n = np.array([fuse(r.model, r.meas, r.cap, S[j]) for r, j in zip(d.itertuples(), k)]); l1 = abs(np.log(n / d.truth)).values
    e = lambda v: np.median(abs(v / d.truth - 1)) * 100; c = lambda v: np.median(abs((d.cap - v) / (d.start - d.truth) - 1)) * 100
    print(f"{lab:32s} n={len(d)} sigma learned {S[int(np.median(k))]:.2f}  silt {e(d.model):.1f} -> {e(n):.1f}%  mean log {l0.mean():.3f} -> {l1.mean():.3f}  better {(l1 < l0 - 1e-9).sum()}/{len(d)} p={wilcoxon(l0, l1).pvalue:.2f}  capacity {c(d.model):.1f} -> {c(n):.1f}%   miss of reading, % of capacity: {np.median(abs(d.meas - d.truth) / d.cap) * 100:.1f}")
    print("      mean log by sigma", dict(zip(S.tolist(), L.mean(0).round(3).tolist())))
run("levels from dam records (app)", a); run("  of these: published levels", a[a.msrc == "CEA"]); run("  of these: estimated low level", a[a.msrc != "CEA"]); run("levels from space (failed test)", b)
