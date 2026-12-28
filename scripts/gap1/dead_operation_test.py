"""Feasibility: does HOW THE DAM IS RUN explain the bottom-part model's misses? A dam kept near full traps silt far
upstream, so the bottom stays clean. Clue from the CWC weekly level record (no survey):
  pos  = median weekly level position between the lowest seen and full level (1 = always full)
  p10  = 10th-percentile position (how low it is drawn down in a dry year)
Test on EXPLORE dams only: Spearman between clue and the held-out model error (log predicted / true bottom fill)."""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store  # noqa: E402
from ris.siltmodel import dead_X  # noqa: E402

d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
E = d[d.part == "EXPLORE"].reset_index(drop=True); E["fd"] = (E.dead_loss / E.dead0).clip(.005, 1)
X = dead_X(E.age, E.dead0, E.gross0, E.catchment_km2, E.year_built); P = np.zeros((3, len(E)))
for rep in range(3):
    g = E.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
    for tr, te in GroupKFold(5).split(X, groups=g):
        m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300,
                                          monotonic_cst=[1, 0, 0, 0, 0, 0, 0], random_state=0)
        P[rep, te] = m.fit(X.iloc[tr], np.log(E.fd[tr])).predict(X.iloc[te])
E["miss"] = P.mean(0) - np.log(E.fd)          # > 0 = over-predicted
clue = {}
for f in glob.glob(str(ROOT / "data/results/gdw-*/validation_survey.json")):
    sv = json.load(open(f)).get("survey") or {}
    key = ((sv.get("state") or "").lower() + "|" + (sv.get("name") or "").lower()).strip()
    wk = store.read_df(Path(f).parent.name, "cwc_weekly", ["date"])
    if wk is None or len(wk) < 100 or "frl_m" not in wk:
        continue
    lv = wk.level_m.dropna(); frl = wk.frl_m.dropna().median()
    lo = lv.quantile(.01)
    if not frl or frl - lo < 2:
        continue
    pos = ((lv - lo) / (frl - lo)).clip(0, 1.1)
    clue[key] = {"pos": pos.median(), "p10": pos.quantile(.1), "weeks": len(lv)}
C = pd.DataFrame.from_dict(clue, orient="index"); E = E.join(C, on="lake")
x = E.dropna(subset=["pos"])
print(f"EXPLORE bottom-part dams {len(E)}; with a weekly level record {len(x)}")
for c in ("pos", "p10"):
    r = spearmanr(x[c], x.miss)
    print(f"  {c}: Spearman with over-prediction {r.statistic:+.2f} (p = {r.pvalue:.3f})")
hi = x.pos >= x.pos.median()
print(f"  kept fuller half: median over-prediction x{np.exp(x.miss[hi].median()):.2f};  other half x{np.exp(x.miss[~hi].median()):.2f}")
