"""Bottom-part guard: the bottom part cannot hold more than a learned share of ALL silt. Share limits learned from
EXPLORE training lakes only (gap1_dead_split.csv). App inputs only; held-out fold models; survey = truth only.
Rule chosen on EXPLORE dams; CONFIRM (locked) dams reported once, separately.
  fill    : current model (bottom fill fraction x bottom size)
  cap90   : min(fill, total silt x 0.74)        [0.74 = 90th pct of bottom/total silt share, EXPLORE]
  band90  : min(fill, total silt x 90th pct for the dam's bottom-size band)
  share   : total silt x median share for the band (no fill model)
  geo     : geometric mean of fill and share
"""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, scene, siltmodel, store  # noqa: E402

S = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv"); E = S[S.part == "EXPLORE"]
share = (E.dead_loss / E.gross_loss).clip(0, 1); ds = E.dead0 / E.gross0
BANDS = [0, .1, .2, .35, 1.01]
P90 = [share[(ds >= a) & (ds < b)].quantile(.9) for a, b in zip(BANDS, BANDS[1:])]
P50 = [share[(ds >= a) & (ds < b)].median() for a, b in zip(BANDS, BANDS[1:])]
CAP = share.quantile(.9)
part = dict(zip(S.lake, S.part))
band = lambda x: min(np.searchsorted(BANDS, x, side="right") - 1, 3)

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
    cap = float(a["cap_mcm"]); live = scene._design_live(res)
    if not live or live >= cap:
        continue
    catch = float((store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"))
    key = scene.lake_key(res)
    e = siltmodel.estimate(float(a["year_dam"]), cap, catch, g["year_survey"], live, key)
    if e.get("dead_loss_mcm") is None:
        continue
    d0 = cap - live; tot = e["loss_mcm"]; b = band(d0 / cap); fill = e["dead_loss_mcm"]
    sh = min(tot * P50[b], d0)
    est = {"fill": fill, "cap90": min(fill, tot * CAP), "band90": min(fill, tot * P90[b]), "share": sh,
           "geo": np.sqrt(max(fill, 1e-6) * max(sh, 1e-6))}
    r = {"name": res.name, "part": part.get(key, "app-only")}
    r.update({k: abs(v / dl - 1) * 100 for k, v in est.items()}); rows.append(r)
d = pd.DataFrame(rows)
print(f"bottom-part silt, dams={len(d)}; bands 90th pct {np.round(P90, 2)}, overall {CAP:.2f}")
for grp, x in (("EXPLORE (choose here)", d[d.part == "EXPLORE"]), ("CONFIRM (locked)", d[d.part == "CONFIRM"]),
               ("not in training split", d[~d.part.isin(["EXPLORE", "CONFIRM"])]), ("ALL", d)):
    print(f"\n{grp}: n={len(x)}")
    for k in ("fill", "cap90", "band90", "share", "geo"):
        extra = ""
        if k != "fill" and len(x) >= 6:
            extra = f"  better {int((x[k] < x.fill).sum())}/{len(x)}, worse {int((x[k] > x.fill).sum())}"
        print(f"  {k:7s} median {x[k].median():6.1f}%  >3x off {np.mean(x[k] > 200):4.0%}{extra}")
d.to_csv(ROOT / "data/benchmark/gap1_dead_guard.csv", index=False)
