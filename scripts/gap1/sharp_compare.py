"""Does a sharper shoreline explain the satellite's miss on usable space? For each dam: area by each method / app area on the same image,
averaged over levels (weights = level spacing), then usable space today rescaled by that ratio and compared with the sonar survey."""
import json, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); from ris import satsilt
s = pd.DataFrame([json.loads(l) for l in open(ROOT / "data/benchmark/sharp_area.jsonl")]); print(len(s), "images; failed", int(s.error.notna().sum()) if "error" in s else 0, "; seconds each", s.sec.median())
if "error" in s: s = s[s.error.isna()]
M = ["a30", "a10", "f10", "n10", "wide"]; s = s[s.hid < .05].sort_values("level")
d = pd.read_csv(ROOT / "data/benchmark/sat_bayes.csv").set_index("rid"); R = []
for rid, g in s.groupby("rid"):
    if len(g) < 4: continue
    v = lambda c: np.trapezoid(g[c], g.level); r = d.loc[rid]; R.append(dict(rid=rid, name=r["name"][:18], n=len(g), now=r.slive / r.tlive, **{m: r.slive / r.tlive * v(m) / v("app") for m in M}))
x = pd.DataFrame(R); print(x.round(3).sort_values("now").to_string()); sh = lambda r: (r.A - r.dead) / (r.live - r.slive)
for m in ["now"] + M:
    k = x[x.now.notna()]; z = (k[m] - 1) * 100; e = []; l = []
    for i in x.index:
        r = d.loc[x.rid[i]]; q = r.slive * (x[m][i] / x.now[i] if x.now[i] == x.now[i] else 1); n = satsilt.fuse(r.model, (r.live - q) * sh(r) + r.dead, r.cap)[0]; e.append(abs(n / r.truth - 1) * 100); l.append(abs(np.log(n / r.truth)))
    print(f"{m:5s} usable space vs sonar: median miss {z.abs().median():.1f}%  mean miss {z.abs().mean():.1f}%  bias {z.median():+.1f}%  | silt error median {np.median(e):.1f}%  mean log {np.mean(l):.3f}")
