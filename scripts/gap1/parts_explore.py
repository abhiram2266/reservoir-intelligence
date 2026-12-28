"""Gap 1b round 7 (EXPLORE only): total silt = predicted dead-zone silt + predicted live-zone silt, each from its own
model (dead: winner hgb_mono_logf on fill fraction; live: HGB on log live-loss fraction), vs predicting the total directly.
Lakes with gross+live+dead truth (hydrographic). Grouped CV by lake, 5 folds x 5 repeats."""
from pathlib import Path
import sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(Path(__file__).parent))
from dead_select import features as dfeat, fit_predict as dfit
d = pd.read_csv(ROOT/"data/benchmark/gap1_dead_split.csv")
d = d[d.live0.gt(0) & d.live_loss.gt(0)].reset_index(drop=True)
E = d[d.part=="EXPLORE"].reset_index(drop=True)
E["f_gross"] = E.gross_loss/E.gross0; E["f_live"] = E.live_loss/E.live0
def X(h):
    x = dfeat(h).copy(); return x
def hgb(Xt, y, Xs, mono):
    m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, monotonic_cst=mono, random_state=0)
    return np.exp(m.fit(Xt, np.log(y)).predict(Xs))
mono = [1,0,0,0,0,0,0]
reps = 5; Pd = np.zeros((reps,len(E))); Pl = np.zeros((reps,len(E))); Pg = np.zeros((reps,len(E)))
XX = X(E)
for rep in range(reps):
    g = E.lake.map({l:i for i,l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
    for tr, te in GroupKFold(5).split(XX, groups=g):
        Pd[rep,te] = np.clip(dfit("hgb_mono_logf", XX.iloc[tr], E.iloc[tr], XX.iloc[te]), .005, 1)
        Pl[rep,te] = hgb(XX.iloc[tr], E.f_live.values[tr], XX.iloc[te], mono)
        Pg[rep,te] = hgb(XX.iloc[tr], E.f_gross.values[tr], XX.iloc[te], mono)
dead = Pd.mean(0)*E.dead0; live = Pl.mean(0)*E.live0; direct = Pg.mean(0)*E.gross0
true = E.gross_loss
for k, p in (("direct total", direct), ("dead+live parts", dead+live), ("avg of both", (direct+dead+live)/2)):
    e = np.abs(p/true-1); print(f"{k:16s} n={len(E)} median {100*np.median(e):5.1f}% | <=25% {100*np.mean(e<=.25):4.1f}% | <=50% {100*np.mean(e<=.5):4.1f}% | |err| in % capacity {100*np.median(np.abs(p-true)/E.gross0):.2f}")
for k, p, tt in (("dead part", dead, E.dead_loss), ("live part", live, E.live_loss)):
    e = np.abs(p/tt-1); print(f"{k:16s} median {100*np.median(e):5.1f}%")
