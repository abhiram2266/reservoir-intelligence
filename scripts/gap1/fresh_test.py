"""Fresh test of satellite-corrected silt on surveyed dams never used before (rules: docs/paper/gap1_results.md, written first).
`fresh_test.py` lists eligible dams without survey values; `fresh_test.py score` compares with the surveys (run once)."""
import sys, warnings; warnings.filterwarnings("ignore")
from range_from_space import *
from ris import catalog, satsilt, siltmodel  # noqa: E402
F = catalog.dam_facts(); b = pd.read_csv(ROOT / "data/benchmark/sat_bayes.csv"); q = pd.read_csv(ROOT / "data/benchmark/sat_quality.csv"); b = b[b.A.isna() | ~b.rid.isin(q.rid)]; J = []
sp = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake")
for r in b.itertuples():
    p = store.read_df(r.rid, "pairs", ["date"]); a = store.read_json(r.rid, "reservoir")["attrs"]; s = store.read_json(r.rid, "validation_survey")["survey"]["gross"]; from ris import scene
    J.append(dict(rid=r.rid, name=r.name, cap=r.cap, live0=r.live, src=r.src, p=p[p.date.dt.year >= p.date.dt.year.max() - 9] if p is not None and len(p) else None, yb=a["year_dam"], catch=(store.read_json(r.rid, "catchment") or {}).get("area_km2") or a["catch_skm"], ys=s["year_survey"], truth=r.truth, start=r.start, key=scene.lake_key(catalog.Reservoir.from_dict(store.read_json(r.rid, "reservoir"))), set="app"))
c = pd.read_csv(ROOT / "data/benchmark/fresh_candidates_raw.csv").drop_duplicates("g"); cat = catalog.load_catalog()
for r in c[c.cap >= 10].itertuples():
    f = ROOT / f"data/benchmark/fresh/pairs_{int(r.g)}.csv"; p = pd.read_csv(f, parse_dates=["date"]) if f.exists() else None; a = catalog.get_reservoir(int(r.g)).attrs; s = sp.loc[r.lake]
    J.append(dict(rid=f"gdw-{int(r.g)}", name=r.lake.split("|")[1], cap=r.cap, live0=r.cap * r.ls, src=r.why, p=p[p.seen >= .9] if p is not None else None, yb=a.get("year_dam"), catch=a.get("catch_skm"), ys=s.year_survey, truth=s.gross_loss, start=s.gross0, key=r.lake, set="new"))
R = []
for j in J:
    p = j.pop("p"); x = seen(p) if p is not None and len(p) >= 15 else None; why = ""
    if not j["live0"] == j["live0"] or not j["live0"]: why = "no usable-capacity record"
    elif not (j["yb"] and j["catch"] and j["yb"] < j["ys"]): why = "no build year / catchment"
    elif j["src"] == "too large": why = "capacity too large"
    elif x is None: why = "no levels, images or curve"
    elif x["rho"] < .8: why = "area and level do not agree"
    elif x["a_lo"] / x["a_hi"] >= .45: why = "never seen low"
    else:
        h = x["hi"] - x["lo"]; imp = j["live0"] / (1.24 * h) / x["a_hi"]; now = x["v"] + .24 * h * x["a_lo"] * .7
        why = "impossible area" if imp > 1 else "more space than at the start" if now > 1.15 * j["live0"] else ""; j.update(now=now, impl=imp, n=x["n"], rho=x["rho"], yr=(p.date.dt.year.min() + p.date.dt.year.max()) / 2)
    R.append(dict(j, why=why))
d = pd.DataFrame(R)
if len(sys.argv) < 2: print(d.groupby(["set", "why"]).size().to_string()); print(d[d.why == ""][["rid", "name", "set", "cap", "live0", "now", "impl", "n", "rho"]].round(2).to_string()); print("eligible", (d.why == "").sum())
else:
    from scipy.stats import wilcoxon
    m = d[d.why == ""].copy(); E = [siltmodel.estimate(r.yb, r.cap, r.catch, r.ys, r.live0, r.key) for r in m.itertuples()]; Z = [siltmodel.estimate(r.yb, r.cap, r.catch, r.yr, r.live0, r.key) for r in m.itertuples()]
    assert all(e["held_out"] for e in E), "a dam's own survey was in its model"
    m["model"] = [e["loss_mcm"] for e in E]; m["meas"] = [(r.live0 - r.now) * e["loss_mcm"] / z["loss_mcm"] + e["dead_loss_mcm"] for r, e, z in zip(m.itertuples(), E, Z)]
    m["new"] = [satsilt.fuse(a, k, c)[0] for a, k, c in zip(m.model, m.meas, m.cap)]; e0, e1 = abs(m.model / m.truth - 1) * 100, abs(m.new / m.truth - 1) * 100; l0, l1 = abs(np.log(m.model / m.truth)), abs(np.log(m.new / m.truth)); c = lambda s: (abs((m.cap - s) / (m.start - m.truth) - 1) * 100).median()
    print(m.assign(e0=(m.model / m.truth - 1) * 100, e1=(m.new / m.truth - 1) * 100)[["name", "set", "ys", "cap", "truth", "model", "meas", "new", "e0", "e1"]].round(1).to_string())
    print(f"n={len(m)} silt median {e0.median():.1f} -> {e1.median():.1f}% mean {e0.mean():.0f} -> {e1.mean():.0f}%  mean log {l0.mean():.3f} -> {l1.mean():.3f}  better {(l1 < l0).sum()}/{len(m)}  p={wilcoxon(l0, l1).pvalue:.3f}  capacity {c(m.model):.1f} -> {c(m.new):.1f}%")
    for lab, k in (("new lakes only", m.set == "new"), ("app lakes only", m.set == "app"), ("survey 2015+", m.ys >= 2015)): print(f"  {lab}: n={k.sum()} silt median {e0[k].median():.1f} -> {e1[k].median():.1f}%  mean log {l0[k].mean():.3f} -> {l1[k].mean():.3f}")
