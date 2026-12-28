"""Gap 1 CONFIRM run (once): the pre-registered model vs baselines on the locked lakes. See night_log.md."""
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
from sklearn.model_selection import KFold
from dead_select import features, fit_predict, errors
ROOT = Path(__file__).resolve().parents[2]
d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
E, C = d[d.part == "EXPLORE"], d[d.part == "CONFIRM"]
XE, XC = features(E), features(C)
NAME = "hgb_mono_logf"
# out-of-fold residuals on EXPLORE -> error range
oof = np.zeros((5, len(E)))
for rep in range(5):
    for tr, te in KFold(5, shuffle=True, random_state=rep).split(XE):
        oof[rep, te] = fit_predict(NAME, XE.iloc[tr], E.iloc[tr], XE.iloc[te])
pe = np.clip(oof.mean(0), .005, 1) * E.dead0.values
lr = np.log(pe / E.dead_loss.values)
q05, q95 = np.quantile(lr, [.05, .95])
# final model on all EXPLORE -> CONFIRM
pc = np.clip(fit_predict(NAME, XE, E, XC), .005, 1)
e_m = errors(pc, C)
e_a = errors(np.full(len(C), np.median(E.f)), C)
pred = pc * C.dead0.values
lo, hi = pred / np.exp(q95), pred / np.exp(q05)
inside = np.mean((C.dead_loss.values >= lo) & (C.dead_loss.values <= hi))
s = wilcoxon(e_m, e_a, alternative="less")
def line(t, e): print(f"{t:40s} median err {100*np.median(e):5.1f}% | <=25% {100*np.mean(e<=.25):4.1f}% | <=50% {100*np.mean(e<=.5):4.1f}%")
print(f"CONFIRM lakes: {len(C)}")
line("A. same fraction for every dam", e_a)
line("OURS (pre-registered)", e_m)
print(f"ours better on {int((e_m < e_a).sum())} of {len(C)}; Wilcoxon p = {s.pvalue:.2g}")
print(f"90% range holds the true value for {100*inside:.0f}% of lakes (range typically x{np.exp(-q95):.2f} to x{np.exp(-q05):.2f})")
tot_t, tot_p = C.dead_loss.sum(), pred.sum()
print(f"total dead silt over all CONFIRM lakes: true {tot_t:.0f} MCM, ours {tot_p:.0f} MCM ({100*(tot_p/tot_t-1):+.0f}%)")
pd.DataFrame({"lake": C.lake, "true_mcm": C.dead_loss, "pred_mcm": pred, "lo": lo, "hi": hi, "err": e_m}).to_csv(
    ROOT / "data/benchmark/gap1_dead_confirm.csv", index=False)
