"""Do US surveys (USGS RESSED) help the Indian whole-lake silt model? Indian EXPLORE lakes only are tested, by
lake-grouped 5-fold CV x 5; US rows are added to the TRAINING side of every fold (never tested). CONFIRM stays locked."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltmodel import total_X  # noqa: E402

t = pd.read_csv(ROOT / "data/benchmark/gap1_truth.csv"); t["lake"] = (t.state.fillna("").str.lower() + "|" + t.name_river.fillna("").str.lower()).str.strip()
H = t[(t.method == "hydrographic") & t.gross0.gt(0) & t.gross_loss.gt(0) & t.year_survey.gt(t.year_built) & t.catchment_km2.gt(0)].copy()
part = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake").part
H = H[H.lake.map(part) == "EXPLORE"].reset_index(drop=True)
U = pd.read_csv(ROOT / "data/benchmark/ressed_surveys.csv"); U = U[U.catchment_km2.gt(0) & U.gross_loss.gt(0)].reset_index(drop=True)
for x in (H, U):
    x["f"] = (x.gross_loss / x.gross0).clip(1e-4, .95)
def X(df, flag=None):
    o = total_X(df.year_survey - df.year_built, df.gross0, df.catchment_km2, df.year_built)
    if flag is not None:
        o["us"] = flag
    return o
mk = lambda: HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, random_state=0)
big = U.gross0 >= 1; india_like = big & (U.year_survey - U.year_built >= 10) & (U.catchment_km2 >= 20)
V = {"India only (now)": (None, 0, False), "+ US, all": (U.index == U.index, 1, False), "+ US, >= 1 MCM": (big, 1, False),
     "+ US, >= 1 MCM, weight 0.3": (big, .3, False), "+ US, >= 1 MCM, US flag": (big, 1, True),
     "+ US, India-like (>=1 MCM, >=10 yr, >=20 km2)": (india_like, 1, False), "+ US, India-like, weight 0.3": (india_like, .3, False)}
last = H.sort_values("year_survey").drop_duplicates("lake", keep="last").index
print(f"India EXPLORE: {len(H)} surveys; US rows: all {len(U)}, >=1 MCM {big.sum()}, India-like {india_like.sum()}")
for name, (sel, w, flag) in V.items():
    XH = X(H, 0 if flag else None); P = np.zeros((5, len(H)))
    if sel is not None:
        Us = U[sel]; XU = X(Us, 1 if flag else None)
    for rep in range(5):
        g = H.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(H.lake.unique()))})
        for tr, te in GroupKFold(5).split(XH, groups=g):
            Xtr, ytr, wtr = XH.iloc[tr], np.log(H.f.values[tr]), np.ones(len(tr))
            if sel is not None:
                Xtr = pd.concat([Xtr, XU]); ytr = np.r_[ytr, np.log(Us.f.values)]; wtr = np.r_[wtr, np.full(len(Us), w)]
            P[rep, te] = mk().fit(Xtr, ytr, sample_weight=wtr).predict(XH.iloc[te])
    p = np.clip(np.exp(P.mean(0)), 0, .95)
    cap = np.abs((1 - p) / (1 - H.f) - 1)[last] * 100; silt = np.abs(p / H.f - 1)[last] * 100
    print(f"  {name:46s} today's capacity: median {cap.median():4.1f}%  within 10% {np.mean(cap <= 10):.0%}  90th {cap.quantile(.9):5.1f}%"
          f"  | silt median {silt.median():5.1f}%")
