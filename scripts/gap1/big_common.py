"""Shared data, folds and scoring for the big technique comparison (EXPLORE lakes only; CONFIRM lakes are never loaded)."""
import os
for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"): os.environ.setdefault(k, "1")
import numpy as np, pandas as pd
from pathlib import Path
from sklearn.model_selection import KFold
ROOT = Path(__file__).resolve().parents[2]; B = ROOT / "data/benchmark"
sp = pd.read_csv(B / "gap1_total_split.csv").drop_duplicates("lake"); LOCKED = set(sp.lake[sp.part == "CONFIRM"])
H = sp[sp.part == "EXPLORE"].reset_index(drop=True); H["f"] = (H.gross_loss / H.gross0).clip(1e-4, .95)
loc = pd.read_csv(B / "gap1_locations.csv").drop_duplicates("lake").set_index("lake")
for c in ("lat", "lon"): H[c] = H.lake.map(loc[c])
atl = pd.read_csv(B / "gap1_catch_feats.csv").drop_duplicates("lake").set_index("lake")
ATLAS = ["trap", "shield", "n_up_dams", "run_mm_syr", "slp_dg_uav", "pre_mm_uyr", "ari_ix_uav", "for_pc_use", "crp_pc_use", "ero_kh_uav", "cly_pc_uav", "ppd_pk_uav"]
H = H.join(atl[ATLAS], on="lake"); H["st"] = H.state.fillna("unknown").str.strip().str.lower()
def base(h):
    c = h.catchment_km2.clip(lower=1)
    return pd.DataFrame({"log_age": np.log(h.year_survey - h.year_built), "log_gross": np.log(h.gross0), "log_catch": np.log(c),
                         "c_over_catch": np.log(h.gross0 / c), "year_built": h.year_built.astype(float)}, index=h.index)
X = base(H); W = pd.concat([X, H[["lat", "lon"] + ATLAS], H.st.astype("category").cat.codes.rename("st").astype(float)], axis=1)
y = np.log(H.f.values); REPS = 5
F = [(r, tr, te) for r in range(REPS) for tr, te in KFold(5, shuffle=True, random_state=r).split(X)]
def score(P, ref):
    """P: {name: OOF log share, averaged over repeats}"""
    from scipy.stats import wilcoxon
    f = H.f.values; l0 = abs(P[ref] - y); rows = []
    for n, p in P.items():
        q = np.clip(np.exp(p), 0, .95); s = abs(q / f - 1) * 100; c = abs((1 - q) / (1 - f) - 1) * 100; l = abs(p - y)
        rows.append(dict(model=n, silt_med=np.median(s), within25=np.mean(s < 25) * 100, mean_log=l.mean(), cap_med=np.median(c), cap_p90=np.quantile(c, .9),
                         better=int((l < l0).sum()), p=1. if n == ref else wilcoxon(l, l0).pvalue))
    return pd.DataFrame(rows).round(3).to_string(index=False)
