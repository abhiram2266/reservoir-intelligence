"""Level/area pairs that contradict the rest of the same lake's pairs (a mistyped gauge level or a bad image). No survey. A pair is odd when its area is far from the median area of the 15 pairs nearest in level."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store


def odd(p, k=15, rel=.25):
    """True where the area misses the local median by over `rel` of it and by over 6 robust spreads"""
    p = p.reset_index(drop=True); z, a = p.level_m.values, p.area_km2.values; out = np.zeros(len(p), bool)
    if len(p) < 40: return out
    for i in range(len(p)):
        j = np.argsort(np.abs(z - z[i]))[1:k + 1]; m = np.median(a[j]); s = max(1.48 * np.median(np.abs(a[j] - m)), .02 * m); out[i] = abs(a[i] - m) > max(rel * m, 6 * s)
    return out


if __name__ == "__main__":
    R = []
    for rid in store.processed_ids():
        p = store.read_df(rid, "pairs", ["date"])
        if p is None or len(p) < 40: continue
        p = p[p.date.dt.year >= p.date.dt.year.max() - 9].reset_index(drop=True); o = odd(p)
        if o.sum(): R.append((rid, store.read_json(rid, "reservoir")["name"][:22], len(p), int(o.sum()), round(o.mean() * 100, 1), p[o].level_source.value_counts().to_dict()))
    d = pd.DataFrame(R, columns="rid name pairs odd pct sources".split()).sort_values("odd", ascending=False); print(len(d), "dams with odd pairs,", d.odd.sum(), "pairs in all"); print(d.head(25).to_string(index=False))
