"""Bottom-part weak spot: which public 'live capacity' source gives the best bottom-part size (dead0 = gross - live)?
Sources (none is the dam's own survey): register NRLD, CWC weekly bulletin live_cap (median), CEA daily live_cap_frl
(median). Combined rule: median of whichever exist. Truth for the INPUT: the survey's original design dead capacity.
Then the bottom-part silt error with each input (held-out fold model), 68 app dams.
"""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, siltmodel, store  # noqa: E402


def med(rid, name, col, k):
    try:
        d = store.read_df(rid, name, ["date"]); v = d[col].dropna(); v = v[v > 0]
        return float(v.median()) * k if len(v) >= 3 else None
    except Exception:
        return None


rows = []
for p in glob.glob(str(ROOT / "data/results/*/sediment.json")):
    if not json.load(open(p)).get("survey_check"):
        continue
    rid = Path(p).parent.name; res = catalog.get_reservoir(int(rid.split("-")[1])); a = res.attrs
    s = scene.survey_record(res); g = s["gross"]; lv = s.get("live") or {}
    if not (lv.get("initial_mcm") and lv.get("loss_mcm") is not None and lv.get("year_survey") == g["year_survey"]):
        continue
    dead_true0 = g["initial_mcm"] - lv["initial_mcm"]; dead_loss = g["loss_mcm"] - lv["loss_mcm"]
    if dead_true0 <= 0 or dead_loss <= 0:
        continue
    cap = float(a["cap_mcm"]); yb = float(a["year_dam"])
    catch = float((store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"))
    src = {"register": scene._design_live(res), "cwc": med(rid, "cwc_weekly", "live_cap_bcm", 1000),
           "cea": med(rid, "official_daily", "live_cap_frl_mcm", 1)}
    ok = [v for v in src.values() if v and v < cap]
    src["combined"] = float(np.median(ok)) if ok else None
    src["bulletin_first"] = next((src[k] for k in ("cwc", "cea", "register") if src[k] and src[k] < cap), None)
    r = {"name": res.name, "true_dead0": dead_true0, "true_f": min(dead_loss / dead_true0, 1)}
    for k, live in src.items():
        if live and live < cap:
            d0 = cap - live
            e = siltmodel.estimate(yb, cap, catch, g["year_survey"], live, scene.lake_key(res))
            r[f"{k}_d0err"] = abs(d0 / dead_true0 - 1) * 100
            if e.get("dead_loss_mcm") is not None:
                r[f"{k}_lossErr"] = abs(e["dead_loss_mcm"] / dead_loss - 1) * 100
    rows.append(r)
d = pd.DataFrame(rows); d.to_csv(ROOT / "data/benchmark/gap1_live_source.csv", index=False)
print(f"dams with a bottom-part survey: {len(d)}")
for k in ("register", "cwc", "cea", "combined", "bulletin_first"):
    if f"{k}_d0err" not in d:
        continue
    x = d.dropna(subset=[f"{k}_d0err"])
    print(f"{k:15s} has it {len(x):3d}  bottom-size error {x[f'{k}_d0err'].median():6.1f}%  "
          f"bottom-silt error {x[f'{k}_lossErr'].median():6.1f}%  (silt >3x off: {np.mean(x[f'{k}_lossErr'] > 200):.0%})")
both = d.dropna(subset=["register_lossErr", "bulletin_first_lossErr"])
print(f"\nsame dams (n={len(both)}): register {both.register_lossErr.median():.1f}%  bulletin-first {both.bulletin_first_lossErr.median():.1f}%")
