import json, glob, os, sys
import numpy as np
from scipy.stats import spearmanr
src = sys.argv[1]
obs = {}
for f in glob.glob("data/results/*/sediment.json"):
    try: d = json.load(open(f))
    except Exception: continue
    if d.get("kind") == "observed": obs[os.path.basename(os.path.dirname(f))] = d
rows = [json.loads(l) for l in open(src) if l.strip()]
real = [r for r in rows if r["rid"] in obs]
def built(rid):
    y = obs[rid].get("year_built")
    if y is None:
        try: y = json.load(open(f"data/results/{rid}/reservoir.json"))["attrs"].get("year_dam")
        except Exception: y = None
    return y
MAXY = int(os.environ.get("MAX_BUILT", "9999"))
young = [(r["rid"], built(r["rid"])) for r in real if (built(r["rid"]) or 0) > MAXY]
print("built after", MAXY, ":", young)
meas = [r for r in real if "skipped" not in r and r.get("rate_mcm_yr") is not None and (built(r["rid"]) or 0) <= MAXY]
print("observed in RIS", len(obs), "| in laser file", len(real), "| measurable", len(meas))
x = np.array([r["rate_mcm_yr"] for r in meas]); y = np.array([r["survey_rate"] for r in meas])
print("spearman zone rate vs survey", spearmanr(x, y))
w = [r for r in meas if r.get("whole_rate") is not None]
ratio = np.array([r["whole_rate"]/r["survey_rate"] for r in w if r["survey_rate"]>0])
print("whole n", len(ratio), "within2x", int(((ratio>=0.5)&(ratio<=2)).sum()), "median ratio", np.median(ratio).round(2))
print("spearman whole vs survey", spearmanr([r["whole_rate"] for r in w],[r["survey_rate"] for r in w]))
names = {}
for r in w:
    try: names[r["rid"]] = json.load(open(f"data/results/{r['rid']}/meta.json")).get("name")
    except Exception: names[r["rid"]] = None
out = [dict(rid=r["rid"], name=names[r["rid"]], laser=r["whole_rate"], lo=r["whole_ci90"][0], hi=r["whole_ci90"][1], survey=round(r["survey_rate"],2), detected=r["detected"]) for r in w]
json.dump(out, open(sys.argv[2],"w"), indent=0)
for o in sorted(out, key=lambda o:o["survey"]): print(o)
