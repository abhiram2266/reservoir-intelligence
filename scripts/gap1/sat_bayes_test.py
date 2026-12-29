"""Let the satellite-measured space correct the silt model (no survey as input). For each dam:
  prior       silt share f ~ lognormal around the held-out silt model (spread = its tested error)
  measurement loss = starting capacity - capacity measured today, normal error sigma (share of capacity)
  answer      posterior median of f.
Starting capacity from dam_facts. Measured today: (A) usable part from satellite area + gauge levels (needs FRL/MDDL),
plus the dead-zone model; (B) whole depth-map volume. sigma chosen on EXPLORE dams only."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, siltmodel, storage, store  # noqa: E402
part = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake").part
est = pd.read_csv(ROOT / "data/benchmark/gap1_mddl_est.csv").set_index("rid")
def satellite_live(rid):
    """Usable capacity measured by satellite, last 10 years; full / lowest level from the CEA, else CWC weekly bulletins."""
    cea = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}
    wk = store.read_df(rid, "cwc_weekly", ["date"])
    frl = cea.get("frl_m") or (float(wk.frl_m.dropna().median()) if wk is not None and "frl_m" in wk and wk.frl_m.notna().any() else None)
    mddl = cea.get("mddl_m")
    if mddl is not None and frl and not (frl - 150 < mddl < frl): mddl = None
    if mddl is None and rid in est.index: mddl = float(est.loc[rid, "mddl_est"])
    pr = store.read_df(rid, "pairs", ["date"])
    if not frl or mddl is None or not mddl < frl or pr is None or not len(pr): return {}
    return storage.live_capacity(pr[pr.date.dt.year >= pr.date.dt.year.max() - 9], mddl, frl, n_boot=30) or {}
F = catalog.dam_facts(); rows = []
for rid in store.processed_ids():
    v = store.read_json(rid, "validation_survey") or {}; s = v.get("survey") or {}; g = s.get("gross") or {}
    if not rid.startswith("gdw-") or not (g.get("loss_mcm") or 0) > 0 or not g.get("initial_mcm"): continue
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; key = scene.lake_key(res)
    cap, yb, ys = a.get("cap_mcm"), a.get("year_dam"), g["year_survey"]
    catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm")
    if not (cap and yb and catch) or ys <= yb: continue
    live = scene._design_live(res); e = siltmodel.estimate(yb, cap, catch, ys, live, key); di = store.read_json(rid, "depth_info") or {}
    n = siltmodel.estimate(yb, cap, catch, 2021, live, key) if yb < 2021 else e; sh = e["loss_mcm"] / n["loss_mcm"]   # bring 2021 to the survey year
    sat = satellite_live(rid); q = sat.get("live_mcm")
    rows.append(dict(rid=rid, name=res.name, part=part.get(key), cap=cap, src=F.get(int(rid[4:]), {}).get("cap_reason"), truth=g["loss_mcm"], start=g["initial_mcm"],
        model=e["loss_mcm"], dead=e.get("dead_loss_mcm"), live=live, A=((live - q) * sh + e["dead_loss_mcm"]) if q and live and e.get("dead_loss_mcm") else np.nan,
        ashare=sat.get("measured_share"), arange=(sat["live_p95_mcm"] - sat["live_p05_mcm"]) / cap if sat else None, slive=q, tlive=((s.get("live") or {}).get("initial_mcm") or np.nan) - ((s.get("live") or {}).get("loss_mcm") or np.nan), B=(cap - di["volume_mcm"]) * sh if di.get("volume_mcm") else np.nan, bshare=di.get("measured_share"),
        seen=di.get("curve_volume_above_lowest_mcm")))
d = pd.DataFrame(rows); d.to_csv(ROOT / "data/benchmark/sat_bayes.csv", index=False)
f = np.exp(np.linspace(np.log(.002), np.log(.95), 600))
def post(mod, meas, cap, sig, tau=.95):
    if not meas == meas: return mod
    lp = -.5 * ((np.log(f) - np.log(mod / cap)) / tau) ** 2 - .5 * ((f - meas / cap) / sig) ** 2
    w = np.exp(lp - lp.max()); c = np.cumsum(w); return float(f[np.searchsorted(c, c[-1] / 2)] * cap)
def show(lab, x, p):
    if not len(x): return
    m = abs(x.model / x.truth - 1) * 100; q = abs(p / x.truth - 1) * 100; lm, lq = abs(np.log(x.model / x.truth)), abs(np.log(p / x.truth))
    print(f"  {lab:34s} n={len(x):2d} silt error {m.median():5.1f} -> {q.median():5.1f}%  factor x{np.exp(lm.median()):.2f} -> x{np.exp(lq.median()):.2f}  90th {m.quantile(.9):4.0f} -> {q.quantile(.9):4.0f}  better {(lq < lm - 1e-9).sum()}/{(lq != lm).sum()}  p={wilcoxon(lq, lm).pvalue if (lq != lm).sum() > 5 else np.nan:.2f}")
print(len(d), "dams; usable-part measured", d.A.notna().sum(), "; depth map", d.B.notna().sum())
for src, minshare, col in (("A", 0, "ashare"), ("A", .7, "ashare"), ("A", .85, "ashare")):
    for pt in ("EXPLORE",):
        x = d[(d.part == pt) & d[src].notna() & (d[col].fillna(0) >= minshare)]
        z = (x[src] - x.truth) / x.cap * 100; print(f"{src} share>={minshare} {pt}: measured minus survey, % of capacity: median {z.median():.1f}, spread {np.percentile(z, 25):.1f}..{np.percentile(z, 75):.1f}; rank link with silt share {pd.Series(x[src] / x.cap).corr(x.truth / x.start, method='spearman'):.2f}; model's {(x.model / x.cap).corr(x.truth / x.start, method='spearman'):.2f}")
        for sig in (.03, .05, .08, .12, .2): show(f"sigma {sig}", x, pd.Series([post(a, b, c, sig) for a, b, c in zip(x.model, x[src], x.cap)], x.index))
