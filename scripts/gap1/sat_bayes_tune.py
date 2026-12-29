"""Variants of the satellite correction, EXPLORE dams only (reads data/benchmark/sat_bayes.csv; run sat_bayes_test.py first).
Robust measurement error (Student t): a reading that clashes badly with the model is mostly ignored."""
import numpy as np, pandas as pd
from pathlib import Path
from scipy.stats import wilcoxon
ROOT = Path(__file__).resolve().parents[2]
d = pd.read_csv(ROOT / "data/benchmark/sat_bayes.csv")
f = np.exp(np.linspace(np.log(.002), np.log(.95), 800))
def post(mod, meas, cap, sig, nu, tau):
    if not meas == meas: return mod
    z = (f - meas / cap) / sig; m = -.5 * z ** 2 if nu is None else -(nu + 1) / 2 * np.log1p(z ** 2 / nu)
    lp = -.5 * ((np.log(f) - np.log(min(mod / cap, .95))) / tau) ** 2 + m
    w = np.exp(lp - lp.max()); c = np.cumsum(w); return float(f[np.searchsorted(c, c[-1] / 2)] * cap)
def run(x, sig, nu, tau): return pd.Series([post(a, b, c, sig, nu, tau) for a, b, c in zip(x.model, x.A, x.cap)], x.index)
def score(x, p):
    lm, lq = abs(np.log(x.model / x.truth)), abs(np.log(p / x.truth)); e0, e = abs(x.model / x.truth - 1) * 100, abs(p / x.truth - 1) * 100
    k = abs(lm - lq) > 1e-6
    return f"n={len(x)} silt {e0.median():5.1f} -> {e.median():5.1f}%  factor x{np.exp(lm.median()):.2f} -> x{np.exp(lq.median()):.2f}  mean log {lm.mean():.3f} -> {lq.mean():.3f}  90th {e0.quantile(.9):4.0f} -> {e.quantile(.9):4.0f}  within 25% {(e0 < 25).mean():.0%} -> {(e < 25).mean():.0%}  better {(lq < lm)[k].sum()}/{k.sum()} p={wilcoxon(lq, lm).pvalue:.3f}"
if __name__ == "__main__":
    x = d[(d.part == "EXPLORE") & d.A.notna()]; y = x[x.src != "too large"]
    print("measured loss minus survey, % of capacity: median abs", round((100 * (y.A - y.truth) / y.cap).abs().median(), 1))
    for lab, q in (("all", x), ("without revised register capacities", y)):
        print(lab)
        for nu in (None, 1, 2, 4):
            for sig in (.03, .05, .07, .1): print(f"  t{nu} sigma {sig}: ", score(q, run(q, sig, nu, .95)))
    print("prior width"); 
    for tau in (.6, .8, 1.2): print(f"  t2 sigma .05 tau {tau}: ", score(y, run(y, .05, 2, tau)))


def fuse(mod, meas, cap, sig=.07, nu=2, tau=.95):
    """Most likely silt (posterior mode): if model and satellite agree, that is the answer. The posterior MEDIAN used in the
    first locked run sat below both sources even when they agreed (Bhakra 1,601 and 1,632 gave 1,435)."""
    if not meas == meas: return mod
    lp = -.5 * ((np.log(f) - np.log(min(mod / cap, .95))) / tau) ** 2 - (nu + 1) / 2 * np.log1p(((f - meas / cap) / sig) ** 2 / nu)
    return float(f[np.argmax(lp)] * cap)
