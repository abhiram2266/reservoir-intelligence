"""Usable space with the river water taken out (river_water.py), scored against sonar. usage: river_score.py EXPLORE|CONFIRM|both"""
import glob, json, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); from ris import satsilt
part = sys.argv[1]; W = {}
for f in glob.glob(str(ROOT / "data/benchmark/river_water.json")): W.update(json.load(open(f)))
d = pd.read_csv(ROOT / "data/benchmark/sat_bayes.csv").merge(pd.read_csv(ROOT / "data/benchmark/sat_quality.csv")[["rid", "impl", "cover"]], on="rid"); d = d[(d.src != "too large") & (d.impl <= 1) & (d.cover >= .8) & d.A.notna()]
if part != "both": d = d[d.part == part]
d["river"] = [np.trapezoid(W[r]["river_km2"], W[r]["level"]) if isinstance(W.get(r), dict) else 0. for r in d.rid]; sh = (d.A - d.dead) / (d.live - d.slive)
for m, q in (("now", d.slive), ("river removed", d.slive - d.river)):
    meas = (d.live - q) * sh + d.dead; n = np.array([satsilt.fuse(a, b, c)[0] for a, b, c in zip(d.model, meas, d.cap)]); e = abs(n / d.truth - 1) * 100; l = abs(np.log(n / d.truth)); z = ((q / d.tlive - 1) * 100).dropna(); c = abs((d.cap - n) / (d.start - d.truth) - 1) * 100
    print(f"{part:8s} {m:14s} n={len(d)} usable space miss median {z.abs().median():.2f}% mean {z.abs().mean():.2f}% | silt median {e.median():.1f}% mean {e.mean():.1f}% mean log {l.mean():.4f} within25 {np.mean(e<25):.0%} | capacity {c.median():.2f}%"); d["e_" + m[:3]] = e
x = d.assign(share=d.river / d.slive * 100); print(x[x.share > 1][["name", "share", "e_now", "e_riv"]].round(1).to_string())
