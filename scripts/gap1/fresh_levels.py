"""SWOT water levels for surveyed dams that are not in the app (fresh test). Nothing is written to data/results."""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); from ris import catalog, levels, store
D = ROOT / "data/benchmark/fresh"; c = pd.read_csv(ROOT / "data/benchmark/fresh_candidates_raw.csv"); c = c[c.cap >= 10].drop_duplicates("g")
def one(g):
    f = D / f"levels_{g}.csv"
    if f.exists(): return g, "ok", len(pd.read_csv(f))
    try:
        rid = f"gdw-{g}"; w = store.read_df(rid, "swot_levels", ["date"])
        if w is None or not len(w):
            l = store.read_json(rid, "swot_lake") or levels._pld_lake(catalog.get_reservoir(g)) or {}
            if not l.get("lake_id"): f.write_text("date,level_m\n"); return g, "no SWOT lake", 0
            w = levels.swot_levels(int(l["lake_id"]))
        w[["date", "level_m"]].to_csv(f, index=False); return g, "ok", len(w)
    except Exception as e: return g, f"{type(e).__name__} {str(e)[:70]}", 0
t = time.time(); R = []
with ThreadPoolExecutor(12) as ex:
    for f in as_completed([ex.submit(one, int(g)) for g in c.g]): R.append(f.result())
r = pd.DataFrame(R, columns=["g", "s", "n"]); print(round(time.time() - t), "s"); print(r.s.value_counts().to_string()); print("levels per dam", r.n.describe().round(0).to_dict(), "with 15+:", (r.n >= 15).sum())
