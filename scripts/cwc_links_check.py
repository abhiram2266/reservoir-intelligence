"""Survey-free check of hand links between CWC weekly bulletin names and app dams: does the gauge move with the satellite levels the dam already has?"""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from ris import store, cwcweekly
C = {341: "SRIRAMSAGAR", 1956: "PARAMBIKULAM", 39584: "LOWER MANAR", 1922: "SALAULIM DAM", 1798: "MAITHON", 345: "BHIMA", 339: "JAYAKWADI", 7666: "KANDALERU",
     1816: "KANGSABATI", 1852: "MAHANADI", 1838: "PENCH", 1822: "SANJAY SAROVAR", 1846: "UPPER TAPI", 1666: "GOBIND SAGAR"}
for g, n in C.items():
    rid = f"gdw-{g}"; cw = cwcweekly.series(n); lv = store.read_df(rid, "levels", ["date"]); pr = store.read_df(rid, "pairs", ["date"])
    res = store.read_json(rid, "reservoir"); a = res["attrs"]; out = []
    if lv is not None and len(lv):
        for s, x in lv.groupby("source"):
            m = pd.merge_asof(x.assign(date=x.date.astype("datetime64[ns]")).sort_values("date")[["date", "level_m"]], cw.assign(date=cw.date.astype("datetime64[ns]")).sort_values("date")[["date", "level_m"]].rename(columns={"level_m": "g"}),
                              on="date", direction="nearest", tolerance=pd.Timedelta(days=2)).dropna()
            d = m.level_m - m.g
            if len(d): out.append(f"{s[:22]} n{len(d)} shift {d.median():+.2f} spread {(d - d.median()).abs().median() * 1.48:.2f} r {m.level_m.corr(m.g, method='spearman'):.2f}")
    print(g, res["name"][:24], "=", n, f"| full {cw.frl_m.median()} usable {cw.live_cap_bcm.max() * 1000:.0f} of gross {a.get('cap_mcm')} | n{len(cw)} max {cw.level_m.max():.2f} min {cw.level_m.min():.2f} | pairs {0 if pr is None else len(pr)} |", "; ".join(out) or "no levels to compare")
