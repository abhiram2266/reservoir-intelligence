"""Capacity-table locked test, widened: ALL locked (CONFIRM) lakes that match a GDW reservoir, not only the ones with
an app page. App-like inputs only (GDW capacity, year, catchment; register live share). The lake's own survey is
truth only. Same methods and success rule as the pre-registration (gap1c_capacity_table_plan.md); no satellite row.
One survey per lake (the latest)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts/silt_research"))
from ris import catalog, scene, siltmodel  # noqa: E402
from ear import band_share  # noqa: E402

nat = scene._national_yield()[0]
t = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv")
sh = pd.read_csv(ROOT / "data/benchmark/gap1_dam_shape.csv").drop_duplicates("lake")[["lake", "GDW_ID"]]
ex = pd.read_csv(ROOT / "data/benchmark/gap1_lake_gdw_extra.csv")[["lake", "GDW_ID"]]
gmap = pd.concat([sh.dropna(), ex]).drop_duplicates("lake").set_index("lake").GDW_ID
rows = []
for part in ("CONFIRM", "EXPLORE"):
    T = t[(t.part == part) & t.lake.isin(gmap.index)].sort_values("year_survey").drop_duplicates("lake", keep="last")
    for r in T.itertuples():
        try:
            res = catalog.get_reservoir(int(gmap[r.lake]))
        except Exception:
            continue
        a = res.attrs; cap, yb, catch = a.get("cap_mcm"), a.get("year_dam"), a.get("catch_skm")
        if not (cap and yb and catch) or any(v != v for v in (cap, yb, catch)) or r.year_survey <= yb:
            continue
        cap, yb, catch = float(cap), float(yb), float(catch)
        live0 = scene._design_live(res)
        o = {"lake": r.lake, "part": part, "T_full": r.gross0 - r.gross_loss}
        e = siltmodel.estimate(yb, cap, catch, r.year_survey, live0, r.lake)     # held-out fold for this lake
        tot_nat = min(nat * catch * (r.year_survey - yb), .95 * cap)
        o.update(D0_full=cap, D1_full=cap - tot_nat, D2_full=cap - e["loss_mcm"])
        if r.dead0 == r.dead0 and r.dead_loss == r.dead_loss and r.live0 == r.live0 and live0 and live0 < cap:
            o["T_dead"] = r.dead0 - r.dead_loss; o["T_live"] = o["T_full"] - o["T_dead"]
            d0 = cap - live0; s_ = band_share("I", 0, (d0 / cap) ** (1 / 3.8))
            o.update(D0_live=live0, D0_dead=d0, D1_dead=d0 - min(tot_nat * s_, d0), D1_live=live0 - tot_nat * (1 - s_))
            if e.get("dead_loss_mcm") is not None:
                o["D2_dead"] = d0 - min(e["dead_loss_mcm"], d0); o["D2_live"] = o["D2_full"] - o["D2_dead"]
        rows.append(o)
d = pd.DataFrame(rows); d.to_csv(ROOT / "data/benchmark/gap1c_table_locked_wide.csv", index=False)
for part, title in (("CONFIRM", "LOCKED TEST, widened"), ("EXPLORE", "EXPLORE (information)")):
    x = d[d.part == part]; print(f"\n===== {title}: {len(x)} lakes =====")
    for row, lab in (("full", "Full level"), ("live", "Usable part"), ("dead", "Bottom part")):
        y = x.dropna(subset=[f"T_{row}", f"D1_{row}", f"D2_{row}"]); y = y[y[f"T_{row}"] > 0]
        err = {m: np.abs(y[f"{m}_{row}"] / y[f"T_{row}"] - 1) * 100 for m in ("D0", "D1", "D2")}
        b = int((err["D2"] < err["D1"]).sum()); ok = err["D2"].median() < err["D1"].median() and b > len(y) / 2
        print(f"  {lab:12s} n={len(y):3d}  design {err['D0'].median():5.1f}%  standard {err['D1'].median():5.1f}%  ours {err['D2'].median():5.1f}%"
              f"  ours better {b}/{len(y)}  p={wilcoxon(err['D2'], err['D1']).pvalue:.4f}  within 10%: std {np.mean(err['D1'] <= 10):.0%} ours {np.mean(err['D2'] <= 10):.0%}"
              f"  -> {'MET' if ok else 'not met'}")
