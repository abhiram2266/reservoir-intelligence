"""Silt answer with the gauge hidden. Rule: docs/paper/gap1_results.md. Survey = check only."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, levels, satsilt, scene, store  # noqa: E402
z = pd.read_csv("D:/ris-tools/zero_gap.csv"); z = z[z.gap.abs() < 6].reset_index(drop=True); h = pd.read_csv("D:/ris-tools/hidden_gauge.csv"); rd = store.read_df; R = []
satsilt._tables = lambda: {}
for r in h[h.safe].itertuples():
    res = catalog.Reservoir.from_dict(store.read_json(r.rid, "reservoir")); s = scene.survey_record(res).get("gross") or {}; b, cap = res.attrs.get("year_dam"), res.attrs.get("cap_mcm")
    if not (s.get("loss_mcm") or 0) > 0 or not b or s["year_survey"] <= b: continue
    catch = (store.read_json(r.rid, "catchment") or {}).get("area_km2") or res.attrs.get("catch_skm"); key = scene.lake_key(res); run = lambda: scene._estimate(res, b, cap, catch, s["year_survey"], key)
    store.read_df = rd; g = run(); gap = np.median(z.gap[z.rid != r.rid]); w = rd(r.rid, "swot_levels", ["date"])[["date", "level_m"]].dropna().assign(source="SWOT"); w["level_m"] -= gap
    q = levels.pair_with_areas(rd(r.rid, "water", ["date"]), w); store.read_df = lambda i, n, d=None, q=q, me=r.rid: q if (i == me and n == "pairs") else rd(i, n, d); e = run(); store.read_df = rd
    R.append(dict(rid=r.rid, name=res.name[:20], truth=s["loss_mcm"], model=e.get("model_only_mcm", e["loss_mcm"]), hidden=e["loss_mcm"], gauge=g["loss_mcm"], hid_ok=bool(e.get("corrected")), gauge_ok=bool(g.get("corrected"))))
d = pd.DataFrame(R); print(len(d), "surveyed dams;", d.hid_ok.sum(), "corrected with the gauge hidden,", d.gauge_ok.sum(), "with it"); c = d[d.hid_ok]
for k in ("model", "hidden", "gauge"): e = (c[k] / c.truth - 1).abs() * 100; print(f"{k:7s} median {e.median():.1f} mean {e.mean():.1f} log {np.log(c[k] / c.truth).abs().mean():.3f} within25 {(e <= 25).sum()}")
print("better than model:", int(((c.hidden / c.truth).map(np.log).abs() < (c.model / c.truth).map(np.log).abs()).sum()), "of", len(c)); x = c.copy()
for k in ("model", "hidden", "gauge"): x[k + "%"] = (x[k] / x.truth - 1) * 100
print(x.drop(columns=["hid_ok"]).round(1).to_string(index=False))
