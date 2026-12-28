"""Idea 1 feasibility (go / no-go set in docs/paper/gap1c_capacity_table_plan.md): capacity TODAY at full level and at the
lowest usable level (MDDL), for the 68 surveyed app dams. Inputs are app-only (GDW, register, catchment); the survey
is truth only.
  D0 design: no silt
  D1 standard practice: national median yield x catchment x age; dead share from USBR area-reduction type I
     (the best type on EXPLORE, scripts/gap1/ear_baseline.py)
  D2 ours: design minus our silt model (held-out fold), dead part from our dead-zone model
"""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts/silt_research"))
from ris import catalog, scene, siltmodel, store  # noqa: E402
from ear import band_share  # noqa: E402

nat = scene._national_yield()[0]
rows = []
for p in glob.glob(str(ROOT / "data/results/*/sediment.json")):
    if not json.load(open(p)).get("survey_check"):
        continue
    rid = Path(p).parent.name; res = catalog.get_reservoir(int(rid.split("-")[1])); a = res.attrs
    s = scene.survey_record(res); g = s["gross"]; lv = s.get("live") or {}; ys = g["year_survey"]; key = scene.lake_key(res)
    cap = float(a["cap_mcm"]); yb = float(a["year_dam"])
    catch = float((store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"))
    live = scene._design_live(res)
    r = {"name": res.name, "T_full": g["initial_mcm"] - g["loss_mcm"]}
    e = siltmodel.estimate(yb, cap, catch, ys, live, key)
    tot_nat = min(nat * catch * (ys - yb), 0.95 * cap)
    r.update({"D0_full": cap, "D1_full": cap - tot_nat, "D2_full": cap - e["loss_mcm"]})
    if lv.get("loss_mcm") is not None and lv.get("year_survey") == ys and lv.get("initial_mcm"):
        r["T_mddl"] = (g["initial_mcm"] - lv["initial_mcm"]) - (g["loss_mcm"] - lv["loss_mcm"])
        if live and live < cap and r["T_mddl"] > 0:
            d0 = cap - live
            sh = band_share("I", 0, (d0 / cap) ** (1 / 3.8))
            r.update({"D0_mddl": d0, "D1_mddl": d0 - min(tot_nat * sh, d0),
                      "D2_mddl": d0 - min(e["dead_loss_mcm"], d0) if e.get("dead_loss_mcm") is not None else np.nan})
    rows.append(r)
d = pd.DataFrame(rows)
d.to_csv(ROOT / "data/benchmark/gap1c_table_feasibility.csv", index=False)
go = True
for lvl in ("full", "mddl"):
    x = d.dropna(subset=[f"T_{lvl}", f"D2_{lvl}", f"D1_{lvl}"])
    err = {k: np.abs(100 * (x[f"{k}_{lvl}"] - x[f"T_{lvl}"]) / x[f"T_{lvl}"]) for k in ("D0", "D1", "D2")}
    print(f"\ncapacity today at {'FULL level' if lvl == 'full' else 'LOWEST USABLE level'} (n={len(x)}):")
    for k, lab in (("D0", "design, no silt"), ("D1", "standard practice"), ("D2", "ours")):
        print(f"  {lab:18s} median {err[k].median():6.1f}%  within 5% {np.mean(err[k] <= 5):4.0%}  within 10% {np.mean(err[k] <= 10):4.0%}")
    better = int((err["D2"] < err["D1"]).sum()); pv = wilcoxon(err["D2"], err["D1"]).pvalue
    print(f"  ours better than standard on {better}/{len(x)}, Wilcoxon p = {pv:.4f}")
    go &= (err["D2"].median() < err["D1"].median()) and better > len(x) / 2
print("\nFEASIBILITY:", "GO" if go else "NO-GO")
