import sys, pandas as pd, numpy as np
from scipy.stats import spearmanr
D = "c:/Users/abhik/Desktop/ASCII/reservoir-intelligence-leak/data/benchmark/leak/"
for name in sys.argv[1:]:
    for suf, cols in [("s1", ["diff_vv", "diff_vh"]), ("lst", ["diff"])]:
        try: df = pd.read_csv(D + f"{name}_{suf}.csv", parse_dates=["date"])
        except Exception as e: print(name, suf, "missing", e); continue
        if not len(df): print(name, suf, "empty"); continue
        g = df.groupby(df.date.dt.year)
        t = g[cols].median().round(2); t["iqr"] = g[cols[0]].apply(lambda s: round(s.quantile(.75)-s.quantile(.25),2)); t["n"] = g.size()
        print(f"--- {name} {suf}"); print(t.to_string())
        for c in cols:
            r = spearmanr(df.date.map(pd.Timestamp.toordinal), df[c])
            print(f"  {c}: scene-level spearman vs time rho={r.statistic:.2f} p={r.pvalue:.3f}")
