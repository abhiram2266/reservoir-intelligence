"""Put the Chhattisgarh state gauge levels and level tables into the app. usage: cg_install.py   (needs scripts/cg_parse.py output)
Writes data/results/<rid>/levels_uploaded.csv (levels) and data/official/level_tables.csv (rid, level_m, live_mcm, full_m): the department's own original table."""
import sys
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parent / "gap1"), str(Path(__file__).resolve().parents[1])]
import numpy as np, pandas as pd
from sklearn.isotonic import IsotonicRegression
from cg_score import DAMS, table
from cg_low_check import clean
from ris import store
from ris.config import ROOT
t, T = table(), []
for dam, g in DAMS.items():
    rid = f"gdw-{g}"; q, full, cap = clean(t, dam)
    store.write_df(rid, "levels_uploaded", q[["date", "level"]].rename(columns={"level": "level_m"}).assign(level_unc_m=.01, source="State gauge (CG WRD)"))
    z = np.unique(np.r_[np.arange(q.level.min(), full, .1), full]).round(2); v = IsotonicRegression(out_of_bounds="clip").fit(q.level, q.live).predict(z); v[-1] = cap
    T.append(pd.DataFrame(dict(rid=rid, level_m=z, live_mcm=v.round(3), full_m=full)))
pd.concat(T).to_csv(ROOT / "data/official/level_tables.csv", index=False); print(len(T), "dams")
