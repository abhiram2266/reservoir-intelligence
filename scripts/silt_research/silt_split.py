"""Fix the EXPLORE / CONFIRM split once (by lake, seed 2026). CONFIRM is not looked at until one model is chosen."""
import sys; sys.path.insert(0, r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence")
import numpy as np, pandas as pd
from ris import surveys
d = surveys.load()
g = d[(d.kind == "gross") & (d.year_survey > d.year_built) & (d.loss_mcm > 0) & (d.catchment_km2 > 0) & (d.initial_mcm > 0)].copy()
g["lake"] = (g.state.str.strip().str.lower() + "|" + g.name_river.str.strip().str.lower())
lakes = np.array(sorted(g.lake.unique()))
rng = np.random.default_rng(2026); rng.shuffle(lakes)
conf = set(lakes[: int(round(0.3 * len(lakes)))])
g["part"] = np.where(g.lake.isin(conf), "CONFIRM", "EXPLORE")
g.to_csv("docs/paper/results/silt_split.csv", index=False)
print(len(g), "surveys,", len(lakes), "lakes;", g.groupby("part").lake.nunique().to_dict(), g.part.value_counts().to_dict())
