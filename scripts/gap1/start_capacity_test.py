"""Which starting (design) capacity should the app use: GDW's cap_mcm or the Indian register's (NRLD) gross storage?
EXPLORE lakes only (CONFIRM stays locked). Our silt model (held-out fold) is rerun with each starting capacity, and
today's capacity is scored against the lake's latest CWC survey. The survey is truth only, never an input."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, siltmodel  # noqa: E402

PART = sys.argv[1] if len(sys.argv) > 1 else "EXPLORE"
t = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv")
sh = pd.read_csv(ROOT / "data/benchmark/gap1_dam_shape.csv").drop_duplicates("lake")[["lake", "GDW_ID"]]
ex = pd.read_csv(ROOT / "data/benchmark/gap1_lake_gdw_extra.csv")[["lake", "GDW_ID"]]
gmap = pd.concat([sh.dropna(), ex]).drop_duplicates("lake").set_index("lake").GDW_ID
reg = pd.read_csv(catalog.REGISTER_MATCH_PATH).drop_duplicates("gdw_id").set_index("gdw_id")
T = t[(t.part == PART) & t.lake.isin(gmap.index)].sort_values("year_survey").drop_duplicates("lake", keep="last")
rows = []
for r in T.itertuples():
    gid = int(gmap[r.lake])
    try:
        a = catalog.get_reservoir(gid).attrs
    except Exception:
        continue
    cap, yb, catch = a.get("cap_mcm"), a.get("year_dam"), a.get("catch_skm")
    if not (cap and yb and catch) or any(v != v for v in (cap, yb, catch)) or r.year_survey <= yb:
        continue
    rg = reg.gross_storage_mcm.get(gid, np.nan); conf = reg.confidence.get(gid, None)
    if rg == rg and 0 < rg * 1000 / float(cap) < 3 and rg * 1000 / float(cap) > 1 / 3:     # register entry in BCM, not MCM
        rg = rg * 1000
    o = {"lake": r.lake, "truth": r.gross0 - r.gross_loss, "gdw": float(cap), "reg": rg, "conf": conf}
    for k, c in (("gdw", float(cap)), ("reg", rg)):
        if c == c and c > 0:
            o[f"today_{k}"] = c - siltmodel.estimate(float(yb), c, float(catch), r.year_survey, None, r.lake)["loss_mcm"]
    rows.append(o)
d = pd.DataFrame(rows)
e = lambda c: (np.abs(d[c] / d.truth - 1) * 100)
d["e_gdw"] = e("today_gdw"); d["e_reg"] = e("today_reg")
d["e_rule"] = d.e_reg.where(d.today_reg.notna(), d.e_gdw)                     # register when there is one
d["e_min"] = np.where(d.today_reg.notna() & (d.reg < d.gdw), d.e_reg, d.e_gdw)  # the smaller of the two
rat = d.reg / d.gdw
d["e_agree"] = np.where(d.today_reg.notna() & ((rat - 1).abs() > .10) & (rat < 1), d.e_reg, d.e_gdw)
hi = d.conf.isin(["high", "name", "location_storage", "location"])
print(f"{PART}: {len(d)} lakes, {d.today_reg.notna().sum()} with a register match")
for lab, s in (("GDW (now)", d.e_gdw), ("register if matched", d.e_rule), ("smaller of the two", d.e_min), ("register if >10% smaller", d.e_agree)):
    print(f"  {lab:22s} median {s.median():5.1f}%  within 10% {np.mean(s <= 10):.0%}  90th {s.quantile(.9):6.1f}%")
both = d.dropna(subset=["e_reg"])
print(f"  same {len(both)} lakes: GDW {both.e_gdw.median():.1f}% vs register {both.e_reg.median():.1f}%, register better {(both.e_reg < both.e_gdw).sum()}, worse {(both.e_reg > both.e_gdw).sum()}")
print(both.groupby("conf").apply(lambda x: pd.Series({"n": len(x), "gdw": x.e_gdw.median(), "reg": x.e_reg.median()})).round(1))
if "--debug" in sys.argv:
    tt = T.set_index("lake")
    d["gross0"] = d.lake.map(tt.gross0); d["loss_true"] = d.lake.map(tt.gross_loss)
    d["frac_true"] = d.loss_true / d.gross0; d["frac_reg"] = (d.reg - d.today_reg) / d.reg; d["frac_gdw"] = (d.gdw - d.today_gdw) / d.gdw
    d["reg_vs_g0"] = (d.reg / d.gross0 - 1) * 100
    x = d.dropna(subset=["reg"])
    print("register vs survey original: |err| median", x.reg_vs_g0.abs().median().round(2), " within 1%:", (x.reg_vs_g0.abs() < 1).mean().round(2))
    print("silt fraction median: true", x.frac_true.median().round(3), " model(reg)", x.frac_reg.median().round(3), " model(gdw)", x.frac_gdw.median().round(3))
    print("no-silt error with register:", (np.abs(x.reg / x.truth - 1) * 100).median().round(1))
    print(x.sort_values("e_reg", ascending=False)[["lake", "gdw", "reg", "gross0", "truth", "frac_true", "frac_reg", "e_gdw", "e_reg"]].head(15).round(3).to_string(index=False))
