"""Gap 1b round 9: two satellite clues per dam, no water levels needed.
 ndti_*   : lake/inlet muddiness (NDTI, Landsat/Sentinel-2), median over post-monsoon months (Sep-Nov) and all months.
 shrink   : full-lake area change 1988-1999 vs 2016-2026 = 1 - (95th pct clear area, late era) / (same, early era).
Then (EXPLORE lakes only) Spearman of each clue with the residual of the register model and with the silt rate."""
import sys, json, glob
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import spearmanr
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store
rows = []
for f in glob.glob(str(ROOT/"data/results/gdw-*/validation_survey.json")):
    rid = Path(f).parent.name; vs = json.load(open(f)).get("survey") or {}
    if not vs.get("name"): continue
    r = dict(rid=rid, lake=(str(vs.get("state") or "").lower()+"|"+str(vs["name"]).lower()).strip())
    n = store.read_df(rid, "ndti", ["date"])
    if n is not None and len(n):
        n = n[n.pixels >= 50]
        pm = n[n.date.dt.month.isin([9, 10, 11])]
        r.update(ndti_all=n.ndti.median(), ndti_pm=pm.ndti.median() if len(pm) else np.nan,
                 ndti_inlet_pm=pm[pm.zone.str.startswith("inlet")].ndti.median() if len(pm) else np.nan,
                 ndti_p90=n.ndti.quantile(.9))
    w = store.read_df(rid, "water", ["date"])
    if w is not None and len(w):
        w = w[w.usable.astype(bool) & (w.clear_frac >= 0.95)]
        if "outlier" in w: w = w[~w.outlier.astype(bool)]
        a = w[w.date.dt.year <= 1999].area_km2; b = w[w.date.dt.year >= 2016].area_km2
        if len(a) >= 10 and len(b) >= 10: r.update(shrink=1 - b.quantile(.95)/a.quantile(.95), a_early=a.quantile(.95))
    rows.append(r)
c = pd.DataFrame(rows); c.to_csv(ROOT/"data/benchmark/gap1_sat_clues.csv", index=False)
t = pd.read_csv(ROOT/"data/benchmark/gap1_total_split.csv")
sys.path.insert(0, str(ROOT/"scripts/gap1"))
from total_explore2 import feats, fit_pred
from sklearn.model_selection import GroupKFold
E = t[t.part=="EXPLORE"].reset_index(drop=True); X = feats(E, "base"); P = np.zeros(len(E))
for tr, te in GroupKFold(5).split(X, groups=E.lake): P[te] = fit_pred("hgb", X.iloc[tr], E.f.values[tr], X.iloc[te])
E["resid"] = np.log(E.f/P); E["rate"] = E.f/E.age
m = E.merge(c, on="lake", how="inner"); print("EXPLORE lakes with satellite clues:", len(m))
for k in ["ndti_all","ndti_pm","ndti_inlet_pm","ndti_p90","shrink"]:
    q = m.dropna(subset=[k])
    if len(q) > 8:
        a = spearmanr(q[k], q.resid); b = spearmanr(q[k], q.rate)
        print(f"{k:14s} n={len(q):3d} | vs model residual rho {a.correlation:+.2f} (p {a.pvalue:.2g}) | vs silt rate rho {b.correlation:+.2f} (p {b.pvalue:.2g})")
