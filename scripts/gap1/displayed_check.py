"""What the app shows (saved sediment.json, with the satellite bound) against each dam's sonar survey, now vs an older
git version. usage: displayed_check.py [git-ref]"""
import json, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import scene, store  # noqa: E402
ref = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
def old(rid):
    q = subprocess.run(["git", "show", f"{ref}:data/results/{rid}/sediment.json"], capture_output=True, cwd=ROOT)
    return json.loads(q.stdout) if q.returncode == 0 else None
def row(rid):
    s = (store.read_json(rid, "validation_survey") or {}).get("survey") or {}; g = s.get("gross") or {}
    if not g.get("initial_mcm") or not (g.get("loss_mcm") or 0) > 0: return None
    o = {"rid": rid, "name": s["name"], "survey_silt": g["loss_mcm"], "survey_start": g["initial_mcm"]}
    for t, m in (("old", old(rid)), ("new", store.read_json(rid, "sediment"))):
        if not m or g["year_survey"] <= m["year_built"]: continue
        L = scene.loss_at(m, g["year_survey"]); now = g["initial_mcm"] - g["loss_mcm"]
        o.update({t + "_start": m["original_mcm"], t + "_silt": L, t + "_silt_err": abs(L / g["loss_mcm"] - 1) * 100,
                  t + "_cap_err": abs((m["original_mcm"] - L) / now - 1) * 100, t + "_bound": bool(m.get("loss_capped")), t + "_is_survey": bool(m.get("anchor")) or m.get("kind") == "observed"})
    return o
d = pd.DataFrame([x for x in ThreadPoolExecutor(12).map(row, store.processed_ids()) if x])
print("showed the dam's own survey as our answer: old", int(d.old_is_survey.eq(True).sum()), "new", int(d.new_is_survey.eq(True).sum()))
b = d.dropna(subset=["old_silt", "new_silt"]); b = b[~b.old_is_survey.astype(bool)]; print(len(d), "surveyed;", len(b), "answered in both;", d.new_silt.notna().sum(), "answered now")
for k, t in (("cap_err", "capacity"), ("silt_err", "silt")):
    print(f"  {t:9s} median {b['old_' + k].median():.1f} -> {b['new_' + k].median():.1f}   mean {b['old_' + k].mean():.1f} -> {b['new_' + k].mean():.1f}   90th {b['old_' + k].quantile(.9):.1f} -> {b['new_' + k].quantile(.9):.1f}   better/worse {(b['new_' + k] < b['old_' + k] - .1).sum()}/{(b['new_' + k] > b['old_' + k] + .1).sum()}")
if "-v" in sys.argv: print(b[(b.new_silt - b.old_silt).abs() > .5].round(0).to_string()); print(b[b.new_bound].round(0).to_string())
