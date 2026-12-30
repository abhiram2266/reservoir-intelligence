"""Which dams do not need a boat survey for total capacity? Rule: docs/paper/gap1_results.md. usage: boat_mark_test.py <score snapshot.csv>"""
import sys
import pandas as pd
d = pd.read_csv(sys.argv[1]); a = d.copy(); d = d[d.surveyed].reset_index(drop=True)
d["rel"] = (d.est - d.truth).abs() / d.est; d["miss"] = (d.est - d.truth).abs() / d.cap * 100
d["worst"] = [d[(d.fixed == r.fixed) & (d.index != i)].rel.quantile(.9) * r.est / r.cap * 100 for i, r in d.iterrows()]
d["mark"] = d.worst <= 10
print(len(d), "dams, all within 10 %:", round((d.miss <= 10).mean() * 100, 1), "%"); print("Q90:", d.groupby("fixed").rel.quantile(.9).round(2).to_dict())
for m, g in d.groupby("mark"): print("marked" if m else "needs boat", len(g), "| within 10 %:", int((g.miss <= 10).sum()), f"= {(g.miss <= 10).mean() * 100:.1f} %", "| within 5 %:", int((g.miss <= 5).sum()), "| median miss", round(g.miss.median(), 1), "| worst", round(g.miss.max(), 1))
print("marked but wrong:"); print(d[d.mark & (d.miss > 10)][["rid", "name", "cap", "truth", "est", "fixed", "worst", "miss"]].round(1).to_string(index=False))
q = d.groupby("fixed").rel.quantile(.9); u = a[~a.surveyed & a.est.notna()]; w = u.fixed.map(q) * u.est / u.cap * 100; print("dams without a survey in this file:", len(u), "would be marked:", int((w <= 10).sum()))
