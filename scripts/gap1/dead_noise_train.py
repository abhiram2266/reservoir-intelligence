"""Bottom part: train with noisy inputs (noise augmentation) so the model does not over-trust a tiny bottom part.
Score with app-like input noise on held-out lakes (EXPLORE only, lake-grouped CV 5x3). Truth = book bottom loss.
Training copies: K noisy copies of each training dam (live x lognormal sd_tr, gross x lognormal 3 %), target = the
true bottom loss as a share of the NOISY bottom size (what the app must predict from what it sees)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltmodel import dead_X  # noqa: E402

d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
E = d[(d.part == "EXPLORE") & d.gross_loss.gt(0)].reset_index(drop=True)


def noisy(df, sd_l, rng):
    gz = df.gross0.values * np.exp(rng.normal(0, .03, len(df)))
    lz = (df.gross0 - df.dead0).values * np.exp(rng.normal(0, sd_l, len(df)))
    return gz, np.clip(gz - lz, .005 * gz, None)


def X(df, d0, g0):
    return dead_X(df.age.values, d0, g0, df.catchment_km2.values, df.year_built.values)


def run(sd_tr, K, sd_te=.06, mode="fill"):
    out = []
    for rep in range(3):
        rng = np.random.default_rng(100 + rep)
        g = E.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
        gt, dt = noisy(E, sd_te, rng)                       # the app-like inputs for the test dams
        P = np.zeros(len(E))
        for tr, te in GroupKFold(5).split(E, groups=g):
            T = E.iloc[tr]
            Xs, ys = [X(T, T.dead0.values, T.gross0.values)], [np.log((T.dead_loss / T.dead0).clip(.005, 1).values)]
            for _ in range(K):
                gz, dz = noisy(T, sd_tr, rng)
                Xs.append(X(T, dz, gz)); ys.append(np.log(np.clip(T.dead_loss.values / dz, .005, 1)))
            m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300,
                                              monotonic_cst=[1, 0, 0, 0, 0, 0, 0], random_state=0)
            m.fit(pd.concat(Xs), np.concatenate(ys))
            P[te] = np.exp(m.predict(X(E.iloc[te], dt[te], gt[te]))).clip(.005, 1) * dt[te]
        out.append(np.abs(P / E.dead_loss.values - 1) * 100)
    e = np.concatenate(out)
    return np.median(e), np.mean(e > 200), np.mean(e <= 25)


print("train noise / copies -> held-out error with app-like inputs (6 % live noise)")
for sd_tr, K in ((0, 0), (.03, 5), (.06, 5), (.06, 10), (.10, 5), (.10, 10), (.15, 10)):
    m, w, g = run(sd_tr, K)
    print(f"  noise {sd_tr:.2f} x{K:2d}: median {m:5.1f}%  >3x off {w:.0%}  within 25% {g:.0%}")
