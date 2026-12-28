"""Score each dam for a growing local wet patch below the toe (Sentinel-2 dry-season moisture, NDMI).

Input: data/benchmark/leak/<name>_s2.csv from leak_test.py with per-piece columns segNN_ndmi (toe piece minus
control ring, per scene). For every 150 m toe piece:
  baseline = the first two dry seasons in the record; latest = the last dry season before the event;
  rise = median(latest) - median(baseline), in units of the piece's own scene-to-scene spread (robust z).
The dam's score is its largest rise (the wettest-growing piece). Failed dams should score high, healthy control
dams (ctrl_*) low; the gap between the two groups is the test.

usage: python scripts/leak_score.py [names...]   (default: every *_s2.csv)
"""
import glob
import sys
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent.parent / "data" / "benchmark" / "leak"


def _rise(d, cols, years, last_year, prefix):
    """Largest robust-z rise, last year vs the first two, over 3-piece running medians (a real wet patch spans
    neighbouring pieces; one noisy piece does not)."""
    v = d[cols]
    sm = v.T.rolling(3, center=True, min_periods=2).median().T if len(cols) >= 3 else v
    base, last = sm[d.year.isin(years[:2])], sm[d.year == last_year]
    out = {f"{prefix}_z": -np.inf}
    n_ok = 0
    for c in sm.columns:
        b, l = base[c].dropna(), last[c].dropna()
        if len(b) < 3 or len(l) < 3:
            continue
        spread = max(1.4826 * np.median(np.abs(b - b.median())), 0.02)   # floor: 0.02 NDMI is sensor/BRDF noise
        z = (l.median() - b.median()) / spread
        n_ok += 1
        if z > out[f"{prefix}_z"]:
            out = {f"{prefix}_z": round(float(z), 2), f"{prefix}_piece": c[3:5], f"{prefix}_ndmi": round(float(l.median() - b.median()), 3)}
    # fair across dam lengths: a long dam has more pieces, so its best piece is high by chance more often.
    # Chance of a z this high in ANY of the n pieces (Bonferroni; pieces overlap, so this is cautious).
    if n_ok and np.isfinite(out[f"{prefix}_z"]):
        from scipy.stats import norm
        out[f"{prefix}_p"] = round(float(min(1.0, n_ok * norm.sf(out[f"{prefix}_z"]))), 3)
    return out


def head_response(m, lw, segs, dates):
    """Seepage is pushed by the water behind the dam: at a leaking section the toe gets wetter (vs the control
    fields) when the lake is fuller. Works whenever the leak happened, even at first filling (a 'last year vs
    first two' rise cannot see that). Per piece: slope of the month-adjusted moisture on lake fullness, one value
    per date (repeat tiles of the same day merged), 3-piece smoothing; score = the largest t, Bonferroni p."""
    x = m[segs].copy()
    x["lw"] = lw.values
    x["_date"] = dates.values
    return _head(x, segs)


def _head(x, segs):
    from scipy.stats import norm
    g = x.groupby(x["_date"]).median(numeric_only=True) if "_date" in x else x
    sm = g[segs].T.rolling(3, center=True, min_periods=2).median().T if len(segs) >= 3 else g[segs]
    best, n_ok = {"head_t": -np.inf}, 0
    for c in sm.columns:
        ok = sm[c].notna() & g.lw.notna()
        if ok.sum() < 20 or g.lw[ok].std() < 0.02:
            continue
        X, Y = g.lw[ok].values, sm.loc[ok, c].values
        k, a = np.polyfit(X, Y, 1)
        res = Y - (a + k * X)
        se = np.sqrt(res.var(ddof=2) / ((X - X.mean()) ** 2).sum())
        t = k / se if se > 0 else 0.0
        n_ok += 1
        if t > best["head_t"]:
            best = {"head_t": round(float(t), 2), "head_piece": c[3:5], "head_slope": round(float(k), 3),
                    "head_n": int(ok.sum())}
    if n_ok and np.isfinite(best["head_t"]):
        best["head_p"] = round(float(min(1.0, n_ok * norm.sf(best["head_t"]))), 3)
    return best


def fair_scores(d, segs, years, last_year):
    """Two crop-safe versions of the score, for every dam:
    month: each photo minus the same piece's median for that calendar month (all years), so years with photos
           from different months compare fairly (winter crops make Feb-Mar much wetter than May);
    bare:  only photos when the strip is least green (toe NDVI in the dam's lowest 40%), i.e. fields bare or
           harvested: crops cannot fake moisture then, seepage still can."""
    d = d.copy()
    month = d.date.astype(str).str[5:7]
    m = d[segs] - d[segs].groupby(month).transform("median")
    m["year"] = d.year
    out = _rise(m, segs, years, last_year, "month")
    # full: also remove the effect of lake fullness (a fuller lake wets any toe; a defect wets it more at the same
    # fullness). Per piece: month anomaly ~ lake_water, fitted on all photos; the rise of what is left is the score.
    if "lake_water" in d and d.lake_water.notna().sum() >= 30 and d.lake_water.std() > 0.02:
        lw = d.lake_water
        f = m[segs].copy()
        for c in segs:
            ok = f[c].notna() & lw.notna()
            if ok.sum() >= 20:
                k, a = np.polyfit(lw[ok], f.loc[ok, c], 1)
                f[c] = f[c] - (a + k * lw)
        f["year"] = d.year
        out.update(_rise(f, segs, years, last_year, "full"))
        out.update(head_response(m, lw, segs, d.date))
        out["lake_water_trend"] = round(float(d.groupby("year").lake_water.median().iloc[-1]
                                              - d.groupby("year").lake_water.median().iloc[:2].mean()), 3)
    bare = d[d.toe_ndvi <= d.toe_ndvi.quantile(0.4)]
    yrs = sorted(bare.year.unique())
    cnt = bare.groupby("year").size()
    ly = next((y for y in reversed(yrs) if cnt[y] >= 3), None)
    if ly is not None and len(yrs) >= 3:
        out.update(_rise(bare, segs, yrs, ly, "bare"))
    return out


def score(path: Path) -> dict | None:
    d = pd.read_csv(path)
    segs = [c for c in d.columns if c.startswith("seg") and c.endswith("_ndmi")]
    if not len(d) or not segs:
        return None
    d = d.copy()
    d["year"] = pd.to_datetime(d.date).dt.year
    years = sorted(d.year.unique())
    if len(years) < 3:
        return None
    # latest = the last dry season with enough photos (an event early in a year leaves only a few)
    counts = d.groupby("year").size()
    last_year = next((y for y in reversed(years) if counts[y] >= 5), years[-1])
    base, last = d[d.year.isin(years[:2])], d[d.year == last_year]
    best = {"rise_z": -np.inf}
    for c in segs:
        b, l = base[c].dropna(), last[c].dropna()
        if len(b) < 4 or len(l) < 3:
            continue
        spread = 1.4826 * np.median(np.abs(b - b.median())) or 1e-3
        z = (l.median() - b.median()) / spread
        if z > best["rise_z"]:
            best = {"piece": c[3:5], "rise_z": round(float(z), 2), "rise_ndmi": round(float(l.median() - b.median()), 3)}
    fair = fair_scores(d, segs, years, last_year)
    whole = (last.toe_ndmi - last.ctrl_ndmi).median() - (base.toe_ndmi - base.ctrl_ndmi).median()
    return {"dam": path.name.replace("_s2.csv", ""), "pieces": len(segs), "years": f"{years[0]}-{last_year}",
            "whole_strip_rise_ndmi": round(float(whole), 3), **best, **fair}


if __name__ == "__main__":
    names = sys.argv[1:]
    paths = [OUT / f"{n}_s2.csv" for n in names] if names else [Path(p) for p in sorted(glob.glob(str(OUT / "*_s2.csv")))]
    rows = [r for r in (score(p) for p in paths if p.exists()) if r]
    t = pd.DataFrame(rows)
    if len(t):
        t["group"] = np.where(t.dam.str.startswith("ctrl_"), "healthy", "failed")
        t = t.sort_values(["group", "month_z"], ascending=[True, False])
        print(t.to_string(index=False))
        t.to_csv(OUT / "leak_scores.csv", index=False)
