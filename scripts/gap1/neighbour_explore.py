"""Gap 1b round 3 (EXPLORE only): neighbour correction. Base model -> out-of-fold residual (log) for training lakes
(inner CV) -> a test lake gets the distance-weighted mean residual of its k nearest training lakes (within R km),
shrunk by n/(n+s). Truth for the test lake never enters. Also tries basin-name average residual."""
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.model_selection import GroupKFold
import sys; sys.path.insert(0, str(Path(__file__).parent))
from total_explore2 import feats, fit_pred
ROOT = Path(__file__).resolve().parents[2]
t = pd.read_csv(ROOT/"data/benchmark/gap1_total_split.csv")
loc = pd.read_csv(ROOT/"data/benchmark/gap1_locations.csv").set_index("lake")
t = t.drop(columns=[c for c in ("lat","lon") if c in t]).join(loc[["lat","lon"]], on="lake")
E = t[t.part=="EXPLORE"].reset_index(drop=True)

def oof(D, name, X):
    r = np.zeros(len(D))
    for tr, te in GroupKFold(5).split(X, groups=D.lake): r[te] = np.log(D.f.values[te]) - np.log(fit_pred(name, X.iloc[tr], D.f.values[tr], X.iloc[te]))
    return r

def km(a, b):
    return 111*np.hypot(a.lat.values[:,None]-b.lat.values[None], (a.lon.values[:,None]-b.lon.values[None])*np.cos(np.radians(22)))

def run(name, k, R, s, reps=3):
    P0 = np.zeros((reps, len(E))); P1 = np.zeros((reps, len(E)))
    X = feats(E, "base")
    for rep in range(reps):
        g = E.lake.map({l:i for i,l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
        for tr, te in GroupKFold(5).split(X, groups=g):
            Tr, Te = E.iloc[tr].reset_index(drop=True), E.iloc[te]
            p = fit_pred(name, X.iloc[tr], Tr.f.values, X.iloc[te]); P0[rep, te] = p
            res = oof(Tr, name, X.iloc[tr].reset_index(drop=True))
            corr = np.zeros(len(te))
            ok_t = Tr.lat.notna().values; okq = Te.lat.notna().values
            if ok_t.any() and okq.any():
                D = km(Te[okq], Tr[ok_t]); rr = res[ok_t]
                for j, row in zip(np.where(okq)[0], D):
                    idx = np.argsort(row)[:k]; idx = idx[row[idx] <= R]
                    if len(idx):
                        w = 1/(row[idx]+10); corr[j] = (w*rr[idx]).sum()/w.sum() * len(idx)/(len(idx)+s)
            P1[rep, te] = p*np.exp(corr)
    e0 = np.abs(P0.mean(0)/E.f.values-1); e1 = np.abs(np.exp(np.log(P1).mean(0))/E.f.values-1)
    has = E.lat.notna().values
    return np.median(e0), np.median(e1), np.median(e0[has]), np.median(e1[has])

if __name__ == "__main__":
    print("EXPLORE", len(E), "located", E.lat.notna().sum())
    for name in ("ridge","hgb"):
        for k, R, s in [(5,100,2),(5,200,2),(10,200,3),(3,75,1),(8,150,5)]:
            a,b,c,d = run(name,k,R,s)
            print(f"{name:5s} k={k:2d} R={R:3d}km s={s}: all {100*a:.1f}% -> {100*b:.1f}% | located {100*c:.1f}% -> {100*d:.1f}%", flush=True)
