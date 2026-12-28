"""Final capacity-table test, as pre-registered in docs/paper/gap1c_capacity_table_plan.md (2026-12-19).
Rows: capacity today at full level, usable part (MDDL-FRL), bottom part (below MDDL). Truth = CWC sonar survey only.
Methods: D0 design, D1 standard practice (national yield x USBR area-reduction type I), D2 ours, S satellite usable
part (area + gauge pairs), F fused (usable = mean of D2 and S). Locked test = CONFIRM lakes (gap1_total_split.csv)."""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts/silt_research"))
from ris import catalog, scene, siltmodel, storage, store  # noqa: E402
from ear import band_share  # noqa: E402

nat = scene._national_yield()[0]
part = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake").part
est = pd.read_csv(ROOT / "data/benchmark/gap1_mddl_est.csv").set_index("rid")


def satellite_live(rid):
    cea = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}
    wk = store.read_df(rid, "cwc_weekly", ["date"])
    frl = cea.get("frl_m") or (float(wk.frl_m.dropna().median()) if wk is not None and "frl_m" in wk and wk.frl_m.notna().any() else None)
    mddl = cea.get("mddl_m")
    if mddl is not None and frl and not (frl - 150 < mddl < frl):
        mddl = None
    if mddl is None and rid in est.index:
        mddl = float(est.loc[rid, "mddl_est"])
    pairs = store.read_df(rid, "pairs", ["date"])
    if not frl or mddl is None or not mddl < frl or pairs is None or not len(pairs):
        return None
    recent = pairs[pairs.date.dt.year >= pairs.date.dt.year.max() - 9]
    c = storage.live_capacity(recent, mddl, frl, n_boot=50)
    return (c["live_mcm"], (c["years"][0] + c["years"][-1]) / 2) if c else None


rows = []
for p in glob.glob(str(ROOT / "data/results/*/sediment.json")):
    if not json.load(open(p)).get("survey_check"):
        continue
    rid = Path(p).parent.name; res = catalog.get_reservoir(int(rid.split("-")[1])); a = res.attrs
    s = scene.survey_record(res); g = s["gross"]; lv = s.get("live") or {}; ys = g["year_survey"]; key = scene.lake_key(res)
    cap = float(a["cap_mcm"]); yb = float(a["year_dam"])
    catch = float((store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"))
    live0 = scene._design_live(res)
    r = {"rid": rid, "name": res.name, "part": part.get(key, "?"), "T_full": g["initial_mcm"] - g["loss_mcm"]}
    e = siltmodel.estimate(yb, cap, catch, ys, live0, key)
    tot_nat = min(nat * catch * (ys - yb), .95 * cap)
    r.update(D0_full=cap, D1_full=cap - tot_nat, D2_full=cap - e["loss_mcm"])
    has_split = lv.get("loss_mcm") is not None and lv.get("year_survey") == ys and lv.get("initial_mcm")
    if has_split and live0 and live0 < cap:
        r["T_live"] = lv["initial_mcm"] - lv["loss_mcm"]; r["T_dead"] = r["T_full"] - r["T_live"]
        d0 = cap - live0; sh = band_share("I", 0, (d0 / cap) ** (1 / 3.8))
        r.update(D0_live=live0, D0_dead=d0, D1_dead=d0 - min(tot_nat * sh, d0), D1_live=live0 - tot_nat * (1 - sh))
        if e.get("dead_loss_mcm") is not None:
            r["D2_dead"] = d0 - min(e["dead_loss_mcm"], d0); r["D2_live"] = r["D2_full"] - r["D2_dead"]
    if live0 and live0 < cap:
        sat = satellite_live(rid)
        if sat:
            S, mid = sat
            def liveloss(t):
                q = siltmodel.estimate(yb, cap, catch, t, live0, key)
                return q["loss_mcm"] - (q.get("dead_loss_mcm") or 0)
            r["S_live"] = S - (liveloss(ys) - liveloss(max(mid, yb + 1)))       # shift to survey year (model rate)
            if r.get("D2_live") is not None:
                r["F_live"] = (r["D2_live"] + r["S_live"]) / 2; r["F_full"] = r["F_live"] + r["D2_dead"]
    rows.append(r)
d = pd.DataFrame(rows); d.to_csv(ROOT / "data/benchmark/gap1c_capacity_table_final.csv", index=False)


def show(x, title):
    print(f"\n===== {title} =====")
    for row, lab in (("full", "Full level"), ("live", "Usable part"), ("dead", "Bottom part")):
        meths = [m for m in ("D0", "D1", "D2", "S", "F") if f"{m}_{row}" in x]
        y = x.dropna(subset=[f"T_{row}", f"D1_{row}", f"D2_{row}"]) if f"D2_{row}" in x else x.iloc[0:0]
        if not len(y):
            continue
        err = lambda m: np.abs(y[f"{m}_{row}"] / y[f"T_{row}"] - 1) * 100
        e1, e2 = err("D1"), err("D2")
        out = "  ".join(f"{m} {err(m).median():5.1f}%" for m in ("D0", "D1", "D2") if f"{m}_{row}" in y)
        pv = wilcoxon(e2, e1).pvalue if len(y) >= 6 else float("nan")
        print(f"  {lab:12s} n={len(y):2d}  {out}   ours better than standard {int((e2 < e1).sum())}/{len(y)}  p={pv:.3f}")
        if f"S_{row}" in y and y[f"S_{row}"].notna().sum() >= 3:
            z = y.dropna(subset=[f"S_{row}"])
            ez = lambda m: np.abs(z[f"{m}_{row}"] / z[f"T_{row}"] - 1) * 100
            print(f"      where satellite measures (n={len(z)}): standard {ez('D1').median():.1f}%  ours {ez('D2').median():.1f}%"
                  f"  satellite {ez('S').median():.1f}%  fused {ez('F').median():.1f}%  fused better than ours {int((ez('F') < ez('D2')).sum())}/{len(z)}")
    if "F_full" in x:
        z = x.dropna(subset=["F_full", "T_full"])
        if len(z) >= 3:
            ez = lambda m: np.abs(z[f"{m}_full"] / z.T_full - 1) * 100
            print(f"      full level where satellite measures (n={len(z)}): standard {ez('D1').median():.1f}%  ours {ez('D2').median():.1f}%  fused {ez('F').median():.1f}%")


show(d[d.part == "CONFIRM"], "LOCKED TEST (CONFIRM lakes, never used for any choice)")
show(d[d.part == "EXPLORE"], "EXPLORE lakes (used for choices; for information)")
show(d, "ALL surveyed app dams")
