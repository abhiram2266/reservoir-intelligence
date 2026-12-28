"""Bottom-part SIZE measured from our own data: depth map (lake shape) + the gap between full level and lowest usable
level from the gauge bulletins (CEA official MDDL, else the CWC-weekly zero-live level). Depth counts down from the
full surface, so only the level GAP is needed (same gauge, no datum problem). No register, no survey.
share_dm = depth-map volume below (FRL - gap) / depth-map volume. Compared with the register share (1 - live/gross)
and the truth (survey book design dead/gross). Then bottom-part silt error with each size (held-out fold models).
Every surveyed dam with a depth map is used (not only the 68 app dams)."""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, depthmap, scene, siltmodel, store  # noqa: E402
from ris.catalog import REGISTER_MATCH_PATH  # noqa: E402

est = pd.read_csv(ROOT / "data/benchmark/gap1_mddl_est.csv").set_index("rid")
m = pd.read_csv(REGISTER_MATCH_PATH); m = m[m.confidence.isin(["high", "medium"])].drop_duplicates("gdw_id").set_index("gdw_id")
nr = pd.read_parquet(REGISTER_MATCH_PATH.parent / "nrld.parquet").set_index("nrld_id")
S = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv"); part = dict(zip(S.lake, S.part))
rows = []
for f in glob.glob(str(ROOT / "data/results/gdw-*/validation_survey.json")):
    rid = Path(f).parent.name; gid = int(rid.split("-")[1])
    sv = (json.load(open(f)).get("survey") or {}); g = sv.get("gross") or {}; lv = sv.get("live") or {}
    if not (g.get("initial_mcm") and lv.get("initial_mcm") and g["initial_mcm"] > lv["initial_mcm"]):
        continue
    true_share = 1 - lv["initial_mcm"] / g["initial_mcm"]
    cea = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}
    wk = store.read_df(rid, "cwc_weekly", ["date"])
    frl = cea.get("frl_m") or (float(wk.frl_m.dropna().median()) if wk is not None and "frl_m" in wk and wk.frl_m.notna().any() else None)
    mddl, src = cea.get("mddl_m"), "CEA"
    if mddl is not None and frl and not (frl - 150 < mddl < frl):
        mddl = None
    if mddl is None and rid in est.index:
        mddl, src = float(est.loc[rid, "mddl_est"]), "CWC zero-live"
    r = {"rid": rid, "name": sv.get("name"), "true_share": true_share, "lvl_src": src if (frl and mddl) else None}
    gd = depthmap.load(rid)
    if gd is not None and frl and mddl and mddl < frl:
        d = gd["depth"][~np.isnan(gd["depth"])]; gap = frl - mddl
        r["share_dm"] = float(np.clip(d - gap, 0, None).sum() / d.sum()); r["gap_m"] = gap; r["maxdepth"] = float(d.max())
    if gid in m.index:
        row = nr.loc[m.loc[gid, "nrld_id"]]
        if row.gross_storage_mcm == row.gross_storage_mcm and row.live_storage_mcm == row.live_storage_mcm and 0 < row.live_storage_mcm < row.gross_storage_mcm:
            r["share_reg"] = 1 - row.live_storage_mcm / row.gross_storage_mcm
    # bottom-part silt with each size (only if survey has a bottom-part result)
    if lv.get("loss_mcm") is not None and lv.get("year_survey") == g.get("year_survey") and g.get("loss_mcm"):
        dl = g["loss_mcm"] - lv["loss_mcm"]
        res = catalog.get_reservoir(gid); a = res.attrs
        cap = a.get("cap_mcm"); catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm")
        if dl > 0 and cap and catch and a.get("year_dam"):
            r["true_dead_loss"] = dl; r["part"] = part.get(scene.lake_key(res), "?")
            for k in ("share_dm", "share_reg"):
                if r.get(k) and 0.003 < r[k] < 0.95:
                    e = siltmodel.estimate(float(a["year_dam"]), float(cap), float(catch), g["year_survey"], float(cap) * (1 - r[k]), scene.lake_key(res))
                    if e.get("dead_loss_mcm") is not None:
                        r["silt_" + k] = abs(e["dead_loss_mcm"] / dl - 1) * 100
    rows.append(r)
d = pd.DataFrame(rows); d.to_csv(ROOT / "data/benchmark/gap1_dead_size_dm.csv", index=False)
for k in ("share_dm", "share_reg"):
    if k in d:
        d[k + "_err"] = np.abs(d[k] / d.true_share - 1) * 100
print(f"surveyed dams {len(d)}; with depth-map size {d.share_dm.notna().sum()}; with register size {d.share_reg.notna().sum()}")
b = d.dropna(subset=["share_dm", "share_reg"])
print(f"\nBOTTOM-PART SIZE (share of lake) error, same dams n={len(b)}:")
for k in ("share_dm", "share_reg"):
    print(f"  {k:10s} median {b[k + '_err'].median():5.1f}%   within 20% {np.mean(b[k + '_err'] <= 20):.0%}   >2x off {np.mean(b[k + '_err'] > 100):.0%}")
b2 = b.copy(); b2["avg"] = np.sqrt(b2.share_dm * b2.share_reg); e = np.abs(b2.avg / b2.true_share - 1) * 100
print(f"  {'geo-mean':10s} median {e.median():5.1f}%   within 20% {np.mean(e <= 20):.0%}")
for s_ in ("CEA", "CWC zero-live"):
    x = b[b.lvl_src == s_]
    print(f"  depth-map via {s_:14s} n={len(x)} median {x.share_dm_err.median():.1f}%")
c = d.dropna(subset=["silt_share_dm", "silt_share_reg"])
print(f"\nBOTTOM-PART SILT error, same dams n={len(c)}: depth-map size {c.silt_share_dm.median():.1f}%  register size {c.silt_share_reg.median():.1f}%"
      f"  (>3x off: {np.mean(c.silt_share_dm > 200):.0%} vs {np.mean(c.silt_share_reg > 200):.0%})")
