"""Can the gap between SWOT heights and a dam's own gauge zero be predicted from neighbouring dams? No survey used.
Gap = median(SWOT - gauge) on days within 2 days of each other, 5+ days. Prediction: leave one dam out."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store  # noqa: E402
R = []
for rid in store.processed_ids():
    if not rid.startswith("gdw-"): continue
    j = store.read_json(rid, "reservoir"); g = store.read_df(rid, "cwc_weekly", ["date"]); o = store.read_df(rid, "official_daily", ["date"])
    fs = [x for x in (Path(ROOT / "data/results" / rid)).glob("*swot*.csv")]
    if not fs: continue
    s = pd.read_csv(fs[0]); c = next((k for k in ("level_m", "wse_m", "wse") if k in s), None); t = next((k for k in ("date", "time") if k in s), None)
    if not c or not t: R.append(dict(rid=rid, cols=str(list(s.columns)))); continue
    s = pd.DataFrame(dict(date=pd.to_datetime(s[t]).dt.tz_localize(None).dt.normalize().astype("datetime64[ns]"), s=s[c])).dropna().sort_values("date")
    ref = [x[["date", "level_m"]].dropna() for x in (g, o) if x is not None and "level_m" in x]
    if not ref: continue
    ref = pd.concat(ref); ref["date"] = ref.date.astype("datetime64[ns]"); m = pd.merge_asof(s, ref.sort_values("date"), on="date", direction="nearest", tolerance=pd.Timedelta("2D")).dropna()
    if len(m) >= 5: d = m.s - m.level_m; R.append(dict(rid=rid, name=j["name"][:20], lat=j["lat"], lon=j["lon"], n=len(m), gap=d.median(), spread=(d - d.median()).abs().median()))
d = pd.DataFrame(R)
if "gap" not in d: print(d.head()); sys.exit()
d = d.dropna(subset=["gap"]).reset_index(drop=True); d.to_csv("D:/ris-tools/zero_gap.csv", index=False); print(len(d), "dams with both; gap quantiles", d.gap.quantile([.05, .25, .5, .75, .95]).round(2).to_dict(), "| own spread", round(d.spread.median(), 2))
near = d[d.gap.abs() < 6].reset_index(drop=True); print("within 6 m:", len(near)); X = np.radians(near[["lat", "lon"]].values); D = 6371 * np.hypot(X[:, None, 0] - X[None, :, 0], (X[:, None, 1] - X[None, :, 1]) * np.cos(X[:, None, 0])); np.fill_diagonal(D, np.inf); g = near.gap.values
mis = lambda p: (np.round(np.median(abs(g - p)), 2), np.round(np.quantile(abs(g - p), .9), 2))
print("miss (median, 90th): no correction", mis(0), "| national median", mis(np.array([np.median(np.delete(g, i)) for i in range(len(g))])), *[f"| {k} nearest {mis(np.array([np.median(g[np.argsort(D[i])[:k]]) for i in range(len(g))]))}" for k in (1, 3, 5, 10)])
