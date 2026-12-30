"""LOCKED half, frozen rule (docs/paper/gap1_results.md). Constants come from the design half only. Run once."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from space_levels import load, volume
def cols(D): return (np.array([d[k] for d in D], float) for k in ("full", "low", "hi", "lo", "dam_h", "a_hi", "a_lo"))
def answer(d, kh, ks):
    seen = max(d["hi"] - d["lo"], .5); dh, ds = kh * d["dam_h"], ks * seen
    v = lambda dep: volume(d, min(d["hi"] - dep, d["lo"]), d["hi"])  # noqa: E731
    V, a, b, s = v(np.sqrt(dh * ds)), v(dh), v(ds), volume(d, d["lo"], d["hi"])
    ok = abs(np.log(a / b)) < .15 and 1 - s / V < .3 and d["q"].area_km2.quantile(.99) / d["a_hi"] > .95
    return V, bool(ok)
if __name__ == "__main__":
    D = load(0); full, low, hi, lo, H, _, _ = cols(D); kh = float(np.nanmedian((full - low) / H)); ks = float(np.median((full - low) / np.maximum(hi - lo, .5))); print("constants from the design half:", round(kh, 3), round(ks, 3))
    T = load(1); R = pd.DataFrame([dict(rid=d["rid"], name=d["name"], truth=d["truth"], est=e[0], ok=e[1], miss=(e[0] / d["truth"] - 1) * 100) for d in T for e in [answer(d, kh, ks)]]); R.to_csv("D:/ris-tools/space_levels_locked.csv", index=False)
    for t, g in (("all", R), ("trusted", R[R.ok]), ("not trusted", R[~R.ok])): a = g.miss.abs(); print(f"{t:12s} n {len(g)} median {a.median():.1f} 90th {a.quantile(.9):.1f} worst {a.max():.1f} bias {g.miss.median():+.1f}")
    print(R[R.ok].sort_values("miss", key=abs, ascending=False).head(8).round(1).to_string(index=False))
