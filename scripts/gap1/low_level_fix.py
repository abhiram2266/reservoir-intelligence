"""Estimated lowest usable levels that the official bulletin itself contradicts (usable water reported BELOW them), and their replacement. No survey used.
Rule: docs/paper/gap1_results.md. usage: low_level_fix.py (prints; the levels used are in data/official/low_level_fix.csv)"""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
from mddl_better import power, table  # noqa: E402
from ris import satsilt, store  # noqa: E402
def bulletin(rid, full):
    t = table(rid); return None if t is None else t[(t.L <= full + .5) & (t.L > full - 150)].reset_index(drop=True)
def raw(rid, full):
    w = store.read_df(rid, "cwc_weekly", ["date"]); t = pd.DataFrame(dict(L=w.level_m, S=w.live_bcm * 1000)).dropna(); return t[(t.S > 0) & (t.L <= full + .5) & (t.L > full - 150)]
def contradicted(t, lo, full):
    b = t[t.L < lo - .3]; return not lo < full or (len(b) >= 5 and len(b) >= .02 * len(t) and b.S.median() > .02 * t.S.max())
if __name__ == "__main__":
    e = pd.read_csv(ROOT / "data/benchmark/gap1_mddl_est.csv"); b = []
    for r in e[e.mddl_cea.notna()].itertuples():                       # curve power, from dams with a PUBLISHED lowest level
        full, lo = satsilt.levels(r.rid); t = bulletin(r.rid, full) if full else None
        if t is None or len(t) < 25 or not 5 < full - lo < 120: continue
        ok = t.L > lo + .5
        if ok.sum() > 15: b.append(np.polyfit(np.log(t.L[ok] - lo), np.log(t.S[ok]), 1)[0])
    mu, sd = np.mean(b), np.std(b); print(len(b), "published dams, curve power", round(mu, 2), "+-", round(sd, 2)); out = []
    for r in e[e.mddl_cea.isna()].itertuples():
        full, lo = satsilt.levels(r.rid)
        if not full or store.read_df(r.rid, "cwc_weekly", ["date"]) is None: continue
        t = raw(r.rid, full)
        if len(t) < 15 or not contradicted(t, r.mddl_est, full): continue
        g = bulletin(r.rid, full); z = power(g.L.values, g.S.values, mu, sd)[0] if len(g) >= 15 else np.nan
        out.append(dict(rid=r.rid, full=full, old=r.mddl_est, new=z, still_wrong=bool(contradicted(t, z, full)) if z == z else True, n=len(t), n_below=int((t.L < r.mddl_est - .3).sum()), seen_low=t.L.quantile(.01)))
    o = pd.DataFrame(out); print(o.round(2).to_string(index=False))
