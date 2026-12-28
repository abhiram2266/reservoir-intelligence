"""Does the satellite 'how full is the lake kept' clue (JRC occurrence, gap1_fullness.csv) fix the bottom-part
over-prediction? EXPLORE only. (1) Spearman between clue and the held-out miss; (2) lake-grouped CV 5x5 with the clue
added, clean book inputs; missing clue left as NaN (the tree handles it)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import spearmanr, wilcoxon
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltmodel import dead_X  # noqa: E402

d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
F = pd.read_csv(ROOT / "data/benchmark/gap1_fullness.csv").drop_duplicates("lake").set_index("lake")
E = d[d.part == "EXPLORE"].reset_index(drop=True).join(F[["occ_mean", "core", "occ_p25"]], on="lake")
E["fd"] = (E.dead_loss / E.dead0).clip(.005, 1)
print(f"EXPLORE {len(E)}; with clue {E.occ_mean.notna().sum()}")


def cv(extra, reps=5):
    X = dead_X(E.age, E.dead0, E.gross0, E.catchment_km2, E.year_built)
    for c in extra:
        X[c] = E[c].values
    P = np.zeros((reps, len(E)))
    for rep in range(reps):
        g = E.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
        for tr, te in GroupKFold(5).split(X, groups=g):
            m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300,
                                              monotonic_cst=[1] + [0] * (X.shape[1] - 1), random_state=0)
            P[rep, te] = m.fit(X.iloc[tr], np.log(E.fd[tr])).predict(X.iloc[te])
    return P.mean(0)


base = cv([]); E["miss"] = base - np.log(E.fd)
x = E.dropna(subset=["occ_mean"])
for c in ("occ_mean", "core", "occ_p25"):
    r = spearmanr(x[c], x.miss); print(f"  {c}: Spearman with over-prediction {r.statistic:+.2f} (p = {r.pvalue:.4f})")
eb = np.abs(np.exp(base) / E.fd - 1) * 100
for extra in (["occ_mean"], ["core"], ["occ_p25"], ["occ_mean", "core"], ["occ_mean", "core", "occ_p25"]):
    p = cv(extra); e = np.abs(np.exp(p) / E.fd - 1) * 100
    print(f"+{'+'.join(extra):24s} median {np.median(e):5.1f}% (base {np.median(eb):.1f}%)  >3x {np.mean(e > 200):.0%} (base {np.mean(eb > 200):.0%})"
          f"  better {int((e < eb).sum())}/{len(E)}  Wilcoxon p {wilcoxon(e, eb).pvalue:.3f}"
          f"  | with clue only: {np.median(e[E.occ_mean.notna()]):.1f}% vs {np.median(eb[E.occ_mean.notna()]):.1f}%")
