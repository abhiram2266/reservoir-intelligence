"""Can the lowest usable level be found from the level/storage table when the lake never ran low? Test on dams that DID run nearly dry, hiding their
low readings. No survey is used anywhere here."""
import sys; from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from sklearn.isotonic import IsotonicRegression
from cg_score import table


def clean(t, dam):
    x = t[t.dam == dam]; full, cap = x.full.median(), x.live_full.median()
    x = x[x.level.between(full - 60, full + 3) & x.live.between(0, cap * 1.1)].groupby("date", as_index=False)[["level", "live"]].median(); keep = np.ones(len(x), bool)
    for _ in range(3): keep = (np.abs(IsotonicRegression(out_of_bounds="clip").fit(x.level[keep], x.live[keep]).predict(x.level) - x.live) / cap < .03).values
    return x[keep], full, cap


def shape(g, full, cap, below=.6):
    """Lowest level h0 of storage = cap * ((h - h0) / (full - h0)) ^ b, for the lower part of the table (grid search, robust)."""
    y = g[(g.live > .002 * cap) & (g.live < below * cap)].copy(); y["bin"] = (y.level * 5).round(); y = y.groupby("bin")[["level", "live"]].median(); best = (9e9, None)
    top = y.level.max(); v1 = np.interp(top, y.level, y.live)
    for h0 in np.arange(y.level.min() - 25, y.level.min() - .02, .05):
        lx, ly = np.log((y.level - h0) / (top - h0 + 1e-9)), np.log(y.live / v1); b = np.sum(lx * ly) / np.sum(lx * lx)
        if not 1.2 <= b <= 3.5: continue
        c = np.abs(v1 * np.exp(b * lx) - y.live).mean() / cap
        if c < best[0]: best = (c, h0, b)
    return best[1:] if best[1] is not None else (None, None)


if __name__ == "__main__":
    t = table(); R = []
    for dam in t.groupby("dam").date.nunique().loc[lambda s: s > 700].index:
        g, full, cap = clean(t, dam); z = g[g.live <= .01 * cap]
        if len(z) < 5: continue
        true = z.level.quantile(.8)
        for hide in (.08, .15, .25):
            h, b = shape(g[g.live > hide * cap], full, cap); 
            if h: R.append((dam, hide, full - true, h - true, (h - true) / (full - true) * 100))
    d = pd.DataFrame(R, columns="dam hide depth miss_m miss_pct".split()); print(d.dam.nunique(), "dams ran nearly dry"); print(d.pivot(index="dam", columns="hide", values="miss_m").join(d.groupby("dam").depth.first()).round(2).to_string())
    print(d.groupby("hide").miss_pct.agg(bias="median", typical=lambda v: v.abs().median(), p90=lambda v: v.abs().quantile(.9)).round(1))
