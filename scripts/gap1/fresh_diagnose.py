"""Why did the fresh test fail? Exploratory, on dams whose answers are now open. Also: can survey-free signs tell good readings from bad (leave-one-dam-out)?"""
import io, contextlib, sys
sys.argv = ["x", "score"]
with contextlib.redirect_stdout(io.StringIO()): exec(open("scripts/gap1/fresh_test.py", encoding="utf-8").read().replace("__file__", "'scripts/gap1/x.py'"))
m["miss"] = (m.meas - m.truth) / m.cap * 100; X = []
for r in m.itertuples():
    f = ROOT / f"data/benchmark/fresh/pairs_{r.rid[4:]}.csv"; p = pd.read_csv(f) if r.set == "new" else store.read_df(r.rid, "pairs", ["date"]); p = p[p.seen >= .9] if r.set == "new" else p; x = seen(p); res = store.read_json(r.rid, "reservoir") or {}; a = catalog.get_reservoir(int(r.rid[4:])).attrs
    X.append(dict(low=x["a_lo"] / x["a_hi"], rmse=x["rmse"] * 100, range=x["hi"] - x["lo"], area=x["a_hi"], dam_h=a.get("dam_hgt_m"), gdw_ratio=x["a_hi"] / a["area_skm"]))
m = pd.concat([m.reset_index(drop=True), pd.DataFrame(X)], axis=1); m["range_vs_dam"] = m["range"] / m.dam_h; m["logcap"] = np.log(m.cap)
print("measured silt minus sonar, % of capacity: median", m.miss.median().round(1), "| spread", m.miss.quantile([.1, .9]).round(1).tolist())
print("link of the miss with survey-free signs:", m[["miss", "impl", "low", "rmse", "range", "range_vs_dam", "area", "gdw_ratio", "logcap", "rho", "n"]].corr("spearman").miss.round(2).to_dict())
for a, b in ((0, .5), (.5, .6), (.6, .75), (.75, 1.01)): k = m.impl.between(a, b, inclusive="left"); print(f"  design/seen area ratio {a}-{b}: n={k.sum()} miss median {m.miss[k].median():.1f}")
m.to_csv(ROOT / "data/benchmark/fresh_test_dams.csv", index=False)
