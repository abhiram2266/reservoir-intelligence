"""DIAGNOSIS ONLY (never an app input): on dams with a bottom-part survey, swap one app input at a time for the
survey book value, to see which input causes the bottom-part silt error. Held-out fold models."""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, siltmodel, store  # noqa: E402
rows = []
for p in glob.glob(str(ROOT / "data/results/*/sediment.json")):
    if not json.load(open(p)).get("survey_check"):
        continue
    rid = Path(p).parent.name; res = catalog.get_reservoir(int(rid.split("-")[1])); a = res.attrs
    s = scene.survey_record(res); g = s["gross"]; lv = s.get("live") or {}
    if not (lv.get("initial_mcm") and lv.get("loss_mcm") is not None and lv.get("year_survey") == g["year_survey"]):
        continue
    dl = g["loss_mcm"] - lv["loss_mcm"]
    if g["initial_mcm"] - lv["initial_mcm"] <= 0 or dl <= 0:
        continue
    app = dict(yb=float(a["year_dam"]), cap=float(a["cap_mcm"]), live=scene._design_live(res),
               catch=float((store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm")))
    book = dict(yb=float(g["year_built"]), cap=g["initial_mcm"], live=lv["initial_mcm"], catch=app["catch"])
    if not app["live"]:
        continue
    r = {"part": None, "key": scene.lake_key(res), "name": res.name, "cap_ratio": app["cap"] / book["cap"], "live_ratio": app["live"] / book["live"], "yb_diff": app["yb"] - book["yb"]}
    for lab, sw in (("app", ()), ("book cap", ("cap",)), ("book live", ("live",)), ("book year", ("yb",)),
                    ("book cap+live", ("cap", "live")), ("book all", ("cap", "live", "yb"))):
        x = {k: (book[k] if k in sw else app[k]) for k in app}
        if x["live"] >= x["cap"]:
            r[lab] = np.nan; continue
        e = siltmodel.estimate(x["yb"], x["cap"], x["catch"], g["year_survey"], x["live"], scene.lake_key(res))
        r[lab] = abs(e["dead_loss_mcm"] / dl - 1) * 100 if e.get("dead_loss_mcm") is not None else np.nan
    rows.append(r)
d = pd.DataFrame(rows); S = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv"); pm = dict(zip(S.lake, S.part))
print(f"n={len(d)}")
for c in ("app", "book cap", "book live", "book year", "book cap+live", "book all"):
    print(f"  {c:14s} bottom-silt median error {d[c].median():5.1f}%")
d["dead_ratio_app"] = np.nan
print(d.sort_values("app", ascending=False).head(10)[["name", "app", "book cap+live", "cap_ratio", "live_ratio", "yb_diff"]].round(2).to_string(index=False))
d["part"] = d.key.map(pm)
for grp in ("EXPLORE", "CONFIRM"):
    x = d[d.part == grp]
    print(f"{grp} n={len(x)}: app {x.app.median():.1f}%  book cap+live {x['book cap+live'].median():.1f}%  book all {x['book all'].median():.1f}%")
pd.set_option("display.width", 200)
print(d.sort_values("app", ascending=False)[["part", "name", "app", "book cap+live", "cap_ratio", "live_ratio"]].round(2).to_string(index=False))
