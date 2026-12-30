"""Design half, third round: which dams to trust. Plan: docs/paper/gap1_results.md."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np
from space_levels import load, volume
D = load(0); A = lambda k: np.array([d[k] for d in D], float); full, low, hi, lo, H, ah, al = (A(k) for k in ("full", "low", "hi", "lo", "dam_h", "a_hi", "a_lo")); n = len(D); T = A("truth")
loo = lambda x: np.array([np.exp(np.median(np.log(np.delete(x, i)))) for i in range(n)])
seen = np.maximum(hi - lo, .5); dH = H * loo((full - low) / H); dS = seen * loo((full - low) / seen); d = np.sqrt(dH * dS); L = np.fmin(hi - d, lo)
top = np.array([x["q"].level_m.nlargest(5).std() for x in D]); aq = np.array([np.quantile(x["q"].area_km2, .99) for x in D]); reach = aq / ah; share = al / ah
v = np.array([volume(x, a, b) for x, a, b in zip(D, L, hi)]); m = (v / T - 1) * 100
v1 = np.array([volume(x, a, b) for x, a, b in zip(D, np.fmin(hi - dH, lo), hi)]); v2 = np.array([volume(x, a, b) for x, a, b in zip(D, np.fmin(hi - dS, lo), hi)]); split = abs(np.log(v1 / v2)); ext = np.array([1 - volume(x, x["lo"], x["hi"]) / y for x, y in zip(D, v)])
def out(t, k): a = abs(m[k & np.isfinite(m)]); print(f"{t:46s} n {len(a):2d} median {np.median(a):5.1f} 90th {np.quantile(a, .9):5.1f} worst {a.max():5.1f} bias {np.median(m[k & np.isfinite(m)]):+5.1f}")
al_ = np.ones(n, bool); out("both clues, geometric mean", al_)
for c in (.1, .15, .2, .3): out(f"two volumes agree within {c}", split < c)
for c in (.2, .3, .4): out(f"unseen part below {c}", ext < c)
for c in (.35, .45): out(f"lowest area below {c} of highest", share < c)
out("SWOT saw the lake near its 10-year largest", reach > .95)
for c, e, s in ((.2, .3, .45), (.2, .3, 1), (.3, .3, .45), (.15, .3, 1), (.2, .4, .45)): out(f"agree {c}, unseen {e}, low area {s}, near full", (split < c) & (ext < e) & (share < s) & (reach > .95)); out(f"   same without near-full", (split < c) & (ext < e) & (share < s))
print("rank link of miss with: split", np.corrcoef(np.argsort(np.argsort(split)), np.argsort(np.argsort(abs(m))))[0, 1].round(2), "unseen", np.corrcoef(np.argsort(np.argsort(ext)), np.argsort(np.argsort(abs(m))))[0, 1].round(2), "share", np.corrcoef(np.argsort(np.argsort(share)), np.argsort(np.argsort(abs(m))))[0, 1].round(2), "reach", np.corrcoef(np.argsort(np.argsort(-reach)), np.argsort(np.argsort(abs(m))))[0, 1].round(2))
