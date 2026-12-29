"""EXPLORE dams: what goes with the satellite's miss on usable space today (all signs need no survey)? Survey = truth only."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store  # noqa: E402
d = pd.read_csv(ROOT / "data/benchmark/sat_bayes.csv").merge(pd.read_csv(ROOT / "data/benchmark/sat_quality.csv")[["rid", "impl", "cover", "frl", "mddl", "msrc", "top"]], on="rid")
d = d[(d.src != "too large") & (d.impl <= 1) & (d.cover >= .8) & (d.part == "EXPLORE") & d.tlive.notna()].copy(); R = []
for r in d.itertuples():
    p = store.read_df(r.rid, "pairs", ["date"]); p = p[p.date.dt.year >= p.date.dt.year.max() - 9]; s = (store.read_json(r.rid, "validation_survey") or {}).get("survey") or {}; o = store.read_df(r.rid, "official_daily", ["date"]); lv, z = p.level_m, p.area_km2
    oc = o.live_cap_frl_mcm.dropna().median() if o is not None and "live_cap_frl_mcm" in o else np.nan
    R.append(dict(rid=r.rid, name=r.name[:16], miss=(r.slive / r.tlive - 1) * 100, year=(s.get("gross") or {}).get("year_survey"), official_vs_sonar=(oc / r.tlive - 1) * 100, design_vs_sonar=(r.live / r.tlive - 1) * 100, range_m=r.frl - r.mddl, msrc=r.msrc,
        shallow=np.polyfit(lv, z, 1)[0] / z.mean() * 100, lvmin=lv.min() - r.mddl, lvmax=lv.max() - r.frl, src=p.level_source.mode()[0], datum=(store.read_json(r.rid, "datum") or {}).get("offset_m")))
x = pd.DataFrame(R).sort_values("miss"); print(x.round(1).to_string()); print(x.select_dtypes("number").corr("spearman").miss.round(2).to_dict())
