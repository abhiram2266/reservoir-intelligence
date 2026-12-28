"""Bottom-part size: app today = GDW gross - register live (two different sources). Alternative: the register's OWN
share, dead share = 1 - register live / register gross, times GDW gross. Also register gross - register live.
Survey = truth only. Prints size error and bottom-part silt error; EXPLORE and CONFIRM shown separately."""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, siltmodel, store  # noqa: E402
from ris.catalog import REGISTER_MATCH_PATH  # noqa: E402

m = pd.read_csv(REGISTER_MATCH_PATH); m = m[m.confidence.isin(["high", "medium"])].set_index("gdw_id")
nr = pd.read_parquet(REGISTER_MATCH_PATH.parent / "nrld.parquet").set_index("nrld_id")
S = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv"); part = dict(zip(S.lake, S.part))
rows = []
for p in glob.glob(str(ROOT / "data/results/*/sediment.json")):
    if not json.load(open(p)).get("survey_check"):
        continue
    rid = Path(p).parent.name; gid = int(rid.split("-")[1]); res = catalog.get_reservoir(gid); a = res.attrs
    s = scene.survey_record(res); g = s["gross"]; lv = s.get("live") or {}
    if not (lv.get("initial_mcm") and lv.get("loss_mcm") is not None and lv.get("year_survey") == g["year_survey"]):
        continue
    t0 = g["initial_mcm"] - lv["initial_mcm"]; dl = g["loss_mcm"] - lv["loss_mcm"]
    if t0 <= 0 or dl <= 0 or gid not in m.index:
        continue
    row = nr.loc[m.loc[gid, "nrld_id"] if np.ndim(m.loc[gid, "nrld_id"]) == 0 else m.loc[gid, "nrld_id"].iloc[0]]
    rg, rl = row.gross_storage_mcm, row.live_storage_mcm
    cap = float(a["cap_mcm"]); catch = float((store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"))
    key = scene.lake_key(res); r = {"name": res.name, "part": part.get(key, "?")}
    cands = {"app (GDW - reg live)": (cap, rl if rl == rl and 0 < rl < cap else None)}
    if rg == rg and rl == rl and 0 < rl < rg:
        cands["reg share x GDW"] = (cap, cap * rl / rg)
        cands["reg gross & live"] = (rg, rl)
    for k, (c, live) in cands.items():
        if not live:
            continue
        e = siltmodel.estimate(float(a["year_dam"]), c, catch, g["year_survey"], live, key)
        r[k + " size"] = abs((c - live) / t0 - 1) * 100
        if e.get("dead_loss_mcm") is not None:
            r[k] = abs(e["dead_loss_mcm"] / dl - 1) * 100
    rows.append(r)
d = pd.DataFrame(rows); d.to_csv(ROOT / "data/benchmark/gap1_dead_share_source.csv", index=False)
ks = ["app (GDW - reg live)", "reg share x GDW", "reg gross & live"]
for grp, x in (("EXPLORE", d[d.part == "EXPLORE"]), ("CONFIRM", d[d.part == "CONFIRM"]), ("ALL", d)):
    x = x.dropna(subset=ks); print(f"\n{grp} (same dams, n={len(x)})")
    for k in ks:
        print(f"  {k:22s} size error {x[k + ' size'].median():5.1f}%  bottom silt error {x[k].median():6.1f}%  >3x off {np.mean(x[k] > 200):.0%}"
              + (f"  better {int((x[k] < x[ks[0]]).sum())}/{len(x)}" if k != ks[0] else ""))
