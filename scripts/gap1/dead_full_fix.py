"""Bottom-part full fix search, EXPLORE lakes only (lake-grouped CV 5 folds x 3 repeats). Truth = book bottom loss.
Each design is scored twice: with clean book inputs, and with app-like input noise (live capacity x lognormal
error, sd = the spread seen on app dams, ~6 %; gross x lognormal sd 3 %), because the app never has exact inputs.

Designs:
  fill      : current (fill fraction of the bottom part, monotone in age)
  share     : predict the bottom part's share of ALL silt; bottom loss = our total silt x share (capped at bottom size)
  blend     : geometric mean of fill and share
Feature sets add dam height and a hydropower flag (deep hydro dams keep the bottom clean).
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltmodel import dead_X, total_X  # noqa: E402

d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
sh = pd.read_csv(ROOT / "data/benchmark/gap1_dam_shape.csv").drop_duplicates(["lake", "year_survey"])
d = d.merge(sh[["lake", "year_survey", "hgt", "hydro"]], on=["lake", "year_survey"], how="left")
d["hgt"] = d.hgt.fillna(d.height_m)
E = d[(d.part == "EXPLORE") & d.gross_loss.gt(0)].reset_index(drop=True)
E["fd"] = (E.dead_loss / E.dead0).clip(.005, 1); E["fs"] = (E.dead_loss / E.gross_loss).clip(.005, 1); E["ft"] = E.gross_loss / E.gross0
print(f"EXPLORE bottom-part surveys {len(E)}, lakes {E.lake.nunique()}, hydro {int(E.hydro.eq(1).sum())}, height known {E.hgt.notna().sum()}")
rng = np.random.default_rng(7)


def feats(df, dead0, gross0, extra):
    X = dead_X(df.age, dead0, gross0, df.catchment_km2, df.year_built)
    for c in extra:
        X[c] = df[c].values
    return X


def hgb(mono=None):
    return HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300,
                                         min_samples_leaf=10, monotonic_cst=mono, random_state=0)


def run(extra, noise):
    res = {k: np.zeros(len(E)) for k in ("fill", "share", "blend")}; n = 0
    for rep in range(3):
        g = E.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
        if noise:
            gz = E.gross0 * np.exp(rng.normal(0, .03, len(E)))
            lz = (E.gross0 - E.dead0) * np.exp(rng.normal(0, .06, len(E)))
            dz = (gz - lz).clip(lower=.005 * gz)
        else:
            gz, dz = E.gross0, E.dead0
        for tr, te in GroupKFold(5).split(E, groups=g):
            Xc = feats(E, E.dead0, E.gross0, extra)                       # train on clean book values
            Xn = feats(E, dz, gz, extra)                                  # predict from (possibly noisy) inputs
            mono = [1] + [0] * (Xc.shape[1] - 1)
            pf = np.exp(hgb(mono).fit(Xc.iloc[tr], np.log(E.fd[tr])).predict(Xn.iloc[te])).clip(.005, 1) * dz.values[te]
            ps = np.exp(hgb().fit(Xc.iloc[tr], np.log(E.fs[tr])).predict(Xn.iloc[te])).clip(.005, 1)
            Xt = total_X(E.age, E.gross0, E.catchment_km2, E.year_built); Xtn = total_X(E.age, gz, E.catchment_km2, E.year_built)
            pt = np.exp(hgb().fit(Xt.iloc[tr], np.log(E.ft[tr])).predict(Xtn.iloc[te])) * gz.values[te]
            ps = np.minimum(ps * pt, dz.values[te])
            res["fill"][te] += pf; res["share"][te] += ps; res["blend"][te] += np.sqrt(pf * ps)
        n += 1
    out = {}
    for k, v in res.items():
        e = np.abs((v / n) / E.dead_loss.values - 1) * 100
        out[k] = (np.median(e), np.mean(e > 200))
    return out


for extra in ([], ["hgt"], ["hydro"], ["hgt", "hydro"], ["hgt", "hydro", "rain_mm"]):
    for noise in (False, True):
        o = run(extra, noise)
        print(f"+{'+'.join(extra) or 'none':18s} {'app-like inputs' if noise else 'clean inputs   '}  " +
              "  ".join(f"{k} {m:5.1f}% (>3x {w:.0%})" for k, (m, w) in o.items()))
