"""Gap 1b round 4: fuse the register model with the satellite live-zone measurement.
Target: live-zone silt rate (% of original live capacity per year), CWC hydrographic live surveys.
Model: HGB on register facts, trained on all hydrographic live surveys EXCEPT the dam being scored (leave-one-out
for the 55 satellite dams; their own survey never enters). Fusion: inverse-variance weights, the two variances
estimated leave-one-out from the other satellite dams. Reports median |error| (pp/yr) and % error."""
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
ROOT = Path(__file__).resolve().parents[2]
t = pd.read_csv(ROOT/"data/benchmark/gap1_truth.csv")
L = t[(t.method=="hydrographic") & t.live0.gt(0) & t.live_loss.gt(0) & t.year_survey.gt(t.year_built) & t.catchment_km2.gt(0)].copy()
L["age"] = L.year_survey-L.year_built; L["rate"] = 100*L.live_loss/L.live0/L.age
X = lambda h: pd.DataFrame({"log_age":np.log(h.age),"log_live":np.log(h.live0),"log_gross":np.log(h.gross0),"log_catch":np.log(h.catchment_km2),
                            "c_over_catch":np.log(h.gross0/h.catchment_km2),"dead_share":(h.gross0-h.live0)/h.gross0,"year_built":h.year_built}, index=h.index)
s = pd.read_csv(ROOT/"data/benchmark/gap1_live_test_wide.csv")
s = s.merge(L[["name_river","rate","live0"]].rename(columns={"live0":"live0_t"}), left_on="name", right_on="name_river", how="inner")
s = s[np.isclose(s.live0, s.live0_t, rtol=.02)].drop_duplicates("rid").reset_index(drop=True)
print("satellite dams matched to a hydrographic live survey:", len(s))
mp = []
for _, r in s.iterrows():
    tr = L[L.name_river != r.name_river]
    m = HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, random_state=0)
    m.fit(X(tr), np.log(tr.rate)); mp.append(float(np.exp(m.predict(X(L[L.name_river==r.name_river].iloc[[0]]))[0])))
s["model"] = mp; s["sat"] = s.sat_rate; s["truth"] = s.rate
fused = []
for i in range(len(s)):
    o = s.drop(i)
    vm = np.median(np.abs(o.model-o.truth))**2; vs = np.median(np.abs(o.sat-o.truth))**2      # robust variances
    w = (1/vs)/(1/vs+1/vm); fused.append(w*s.sat[i]+(1-w)*s.model[i])
s["fused"] = np.clip(fused, 0.001, None)
s["avg_all"] = [np.median(L[L.name_river != n].rate) for n in s.name_river]
for k in ("avg_all","model","sat","fused"):
    e = np.abs(s[k]-s.truth); pe = np.abs(s[k].clip(1e-3)/s.truth-1)
    print(f"{k:7s} median |err| {e.median():.3f} pp/yr | median % err {100*pe.median():5.1f}% | within 25% {100*(pe<=.25).mean():4.1f}% | within 50% {100*(pe<=.5).mean():4.1f}%")
print("sat weight (median over folds) ~", round(float(np.median([(1/np.median(np.abs(s.drop(i).sat-s.drop(i).truth))**2)/((1/np.median(np.abs(s.drop(i).sat-s.drop(i).truth))**2)+(1/np.median(np.abs(s.drop(i).model-s.drop(i).truth))**2)) for i in range(len(s))])),2))
s.to_csv(ROOT/"data/benchmark/gap1_fusion_live.csv", index=False)
