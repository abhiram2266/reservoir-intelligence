"""TabPFN v2 (Hollmann et al. 2025, Nature; pretrained for small tables) vs our tree model for the silt share.
EXPLORE lakes only, same 5x5 lake CV as model_zoo.py. Runs locally. usage (tabpfn venv): tabpfn_test.py"""
import os, sys, time, types, warnings; warnings.filterwarnings("ignore")
os.environ["TABPFN_DISABLE_TELEMETRY"] = "1"; os.environ.setdefault("TABPFN_MODEL_CACHE_DIR", "D:/ris-tools/weights")
import numpy as np, pandas as pd
from pathlib import Path
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import KFold
from scipy.stats import wilcoxon
ROOT = Path(__file__).resolve().parents[2]
from tabpfn import TabPFNRegressor
from tabpfn.constants import ModelVersion
t = pd.read_csv(ROOT / "data/benchmark/gap1_truth.csv"); t["lake"] = (t.state.fillna("").str.lower() + "|" + t.name_river.fillna("").str.lower()).str.strip()
H = t[(t.method == "hydrographic") & t.gross0.gt(0) & t.gross_loss.gt(0) & t.year_survey.gt(t.year_built) & t.catchment_km2.gt(0)].copy()
part = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake").part
H = H[H.lake.map(part) == "EXPLORE"].drop_duplicates("lake").reset_index(drop=True); H["f"] = (H.gross_loss / H.gross0).clip(1e-4, .95)
X = pd.DataFrame({"age": np.log(H.year_survey - H.year_built), "cap": np.log(H.gross0), "catch": np.log(H.catchment_km2.clip(1)), "yb": H.year_built.astype(float)})
Xt = X.assign(cc=X.cap - X.catch); Xs = Xt.assign(state=H.state.astype("category").cat.codes.astype(float))
y = np.log(H.f.values); reps = int(sys.argv[1]) if len(sys.argv) > 1 else 1
P = {k: np.zeros((reps, len(H))) for k in ("trees", "tabpfn", "tabpfn+state")}
for r in range(reps):
    for tr, te in KFold(5, shuffle=True, random_state=r).split(X):
        P["trees"][r, te] = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, random_state=0).fit(Xt.iloc[tr], y[tr]).predict(Xt.iloc[te])
        for k, Q in (("tabpfn", Xt), ("tabpfn+state", Xs)):
            t0 = time.time(); m = TabPFNRegressor.create_default_for_version(ModelVersion.V2, device="cpu", n_estimators=4, random_state=r).fit(Q.values[tr], y[tr])
            P[k][r, te] = m.predict(Q.values[te], output_type="median")
    print("rep", r, round(time.time() - t0, 1), "s per fit", flush=True)
P = {k: v.mean(0) for k, v in P.items()}; P["mean trees+tabpfn"] = (P["trees"] + P["tabpfn"]) / 2
f = H.f.values; l0 = abs(P["trees"] - y)
for k, p in P.items():
    q = np.clip(np.exp(p), 0, .95); s = abs(q / f - 1) * 100; c = abs((1 - q) / (1 - f) - 1) * 100; l = abs(p - y)
    print(f"{k:18s} silt {np.median(s):5.1f}% factor x{np.exp(np.median(l)):.2f} mean log {l.mean():.3f} within 25% {np.mean(s < 25):.0%} | capacity {np.median(c):4.1f}% 90th {np.quantile(c, .9):4.1f}% p={wilcoxon(l, l0).pvalue if k != 'trees' else 1:.3f}")
