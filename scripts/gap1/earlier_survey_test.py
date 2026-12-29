"""How good is an estimate that starts from the dam's OWN EARLIER boat survey? US RESSED repeat surveys (we have only one
survey per Indian dam). Prediction: silt at the earlier survey x (age now / age then). Not used in the app."""
import numpy as np, pandas as pd
d = pd.read_csv("data/benchmark/ressed_surveys.csv").sort_values(["lake", "year_survey"]).drop_duplicates(["lake", "year_survey"])
g = d.groupby("lake"); d["pl"], d["py"] = g.gross_loss.shift(), g.year_survey.shift()
last = d[d.pl.notna() & (d.year_survey - d.py >= 5)].drop_duplicates("lake", keep="last")
for lab, x in (("all", last), (">= 1 MCM", last[last.gross0 >= 1]), (">= 10 MCM", last[last.gross0 >= 10])):
    p = np.minimum(x.pl * (x.year_survey - x.year_built) / (x.py - x.year_built), .98 * x.gross0)
    e = abs(p / x.gross_loss - 1) * 100; c = abs((x.gross0 - p) / (x.gross0 - x.gross_loss) - 1) * 100
    print(f"{lab:10s} n={len(x)} gap {(x.year_survey - x.py).median():.0f} yr: silt median {e.median():.1f}% 90th {e.quantile(.9):.0f}%; capacity median {c.median():.1f}% 90th {c.quantile(.9):.1f}%")
