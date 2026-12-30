"""Design half, second round: usable depth from several clues at once (leave one dam out). Plan: docs/paper/gap1_results.md."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np
from space_levels import load, show
D = load(0); A = lambda k: np.array([d[k] for d in D], float); full, low, hi, lo, H, ah, al = (A(k) for k in ("full", "low", "hi", "lo", "dam_h", "a_hi", "a_lo"))
yrs = np.array([(d["q"].date.max() - d["q"].date.min()).days / 365 for d in D]); y = np.log(full - low); seen = np.log(np.maximum(hi - lo, .5)); share = np.clip(al / ah, .01, 1); n = len(D)
F = {"height": [np.log(H)], "seen": [seen], "height+seen": [np.log(H), seen], "height+seen+low area": [np.log(H), seen, np.log(share)], "seen+low area": [seen, np.log(share)], "all+lake size": [np.log(H), seen, np.log(share), np.log(ah)]}
def loo(X, lam=1.0, robust=False):
    X = np.column_stack(X); p = np.empty(n)
    for i in range(n):
        t = np.arange(n) != i; m, s = X[t].mean(0), X[t].std(0) + 1e-9; Z = (X - m) / s; w = np.ones(t.sum())
        for _ in range(8 if robust else 1):
            W = w[:, None]; b = np.linalg.solve((Z[t] * W).T @ Z[t] + lam * np.eye(Z.shape[1]), (Z[t] * W).T @ (y[t] - np.average(y[t], weights=w))); c = np.average(y[t] - Z[t] @ b, weights=w); e = abs(y[t] - Z[t] @ b - c); w = 1 / np.maximum(e / (1.4 * np.median(e) + 1e-6), 1)
        p[i] = c + Z[i] @ b
    return p
print("years of SWOT: median", np.median(yrs).round(1))
for k, X in F.items():
    for rb in (False, True):
        p = loo(X, robust=rb); d = np.exp(p); print(f"{k:22s} {'robust' if rb else '      '} depth miss median {np.median(abs(d / np.exp(y) - 1)) * 100:4.1f} %", end="  "); show("", D, np.fmin(hi - d, lo + .5), hi)
p = loo(F["height+seen+low area"], robust=True); v = show("chosen look: worst dams", D, np.fmin(hi - np.exp(p), lo + .5), hi)
for i in np.argsort(-abs(np.nan_to_num(v)))[:12]: print(f"{D[i]['rid']:10s} {D[i]['name'][:18]:18s} full {full[i]:7.1f} seen {hi[i]:7.1f} | low {low[i]:7.1f} seen {lo[i]:7.1f} est {hi[i] - np.exp(p[i]):7.1f} | height {H[i]:5.1f} area low/high {share[i]:.2f} miss {v[i]:+.0f} %")
