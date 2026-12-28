"""Does the laser add information beyond the national-yield estimate?
Leave-one-out: for each lake, fit a correction on the OTHER lakes only, predict this one, score vs its survey.
A: log(survey/base) = a + b * bed_rise (m/yr, from the laser)        [uses every measurable lake]
B: log(pred) = log(base) + k * (log(laser_whole) - log(base))          [only lakes with a positive laser whole-lake]
Lakes built after 1999 excluded (no pre-fill 2000 map). Survey never used for its own lake (base also LOO)."""
import sys, json
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import blend_eval as be
from ris import store

g = be.national_table()
rows = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
t = pd.DataFrame(rows).drop_duplicates("rid", keep="last")
keep = []
for _, r in t.iterrows():
    sed = store.read_json(r.rid, "sediment") or {}
    if sed.get("kind") != "observed" or not (r.survey_rate > 0): continue
    if (sed.get("year_built") or 0) > 1999: continue
    if isinstance(r.get("skipped"), str) or pd.isna(r.get("deposit_m")): continue
    c = be.catchment(r.rid)
    if not c: continue
    gg = g.drop(be.own_rows(g, r.rid), errors="ignore")
    base = float(np.exp(np.log(gg.y).median()) * c)
    keep.append(dict(rid=r.rid, survey=r.survey_rate, base=base, rise=r.deposit_m / r.years,
                     whole=r.get("whole_rate"), det=bool(r.get("detected"))))
d = pd.DataFrame(keep)
d["ly"] = np.log(d.survey / d.base)
print("lakes:", len(d))
def sc(pred, obs):
    r = pred / obs
    return f"within 2x {((r>0.5)&(r<2)).mean()*100:5.1f}%  typical factor {np.exp(np.median(np.abs(np.log(r)))):.2f}  n={len(r)}"
print("baseline           ", sc(d.base, d.survey))
from scipy.stats import spearmanr
print("rank(rise, survey/base):", spearmanr(d.rise, d.ly))
predA = []
for i in range(len(d)):
    o = d.drop(d.index[i]); b, a = np.polyfit(o.rise, o.ly, 1)
    predA.append(d.base.iloc[i] * np.exp(a + b * d.rise.iloc[i]))
print("A: bed-rise adjust ", sc(np.array(predA), d.survey.values))
# intercept-only check (is any gain just a global bias fix?)
pred0 = [d.base.iloc[i] * np.exp(d.drop(d.index[i]).ly.mean()) for i in range(len(d))]
print("   bias-only check  ", sc(np.array(pred0), d.survey.values))
e = d[d.whole.notna() & (d.whole > 0)].copy()
e["lx"] = np.log(e.whole / e.base)
predB = []
for i in range(len(e)):
    o = e.drop(e.index[i]); k = float(np.clip((o.lx * o.ly).sum() / (o.lx ** 2).sum(), 0, 1))
    predB.append(e.base.iloc[i] * np.exp(k * e.lx.iloc[i]))
print("B: shrunk laser    ", sc(np.array(predB), e.survey.values), "| baseline same lakes", sc(e.base, e.survey))
# ---- robustness ----
from scipy.stats import wilcoxon
eb = np.abs(np.log(e.base / e.survey)).values; ek = np.abs(np.log(np.array(predB) / e.survey.values))
print("B vs base, paired |log error| Wilcoxon:", wilcoxon(ek, eb, alternative="less"))
print("B better on", int((ek < eb).sum()), "of", len(ek), "lakes")
ks = []
for i in range(len(e)):
    o = e.drop(e.index[i]); ks.append(float(np.clip((o.lx * o.ly).sum() / (o.lx ** 2).sum(), 0, 1)))
print("k range across folds: %.2f-%.2f" % (min(ks), max(ks)))
# whole method on all 45: B where laser positive, baseline otherwise
allp = d.base.copy(); allp.loc[e.index] = predB
print("COMBINED all lakes ", sc(allp.values, d.survey.values), "| baseline", sc(d.base, d.survey))
rng = np.random.default_rng(0); gains = []
inb = lambda p, s: ((p/s > 0.5) & (p/s < 2)).mean()
P, B0, Y = allp.values, d.base.values, d.survey.values
for _ in range(5000):
    ix = rng.integers(0, len(Y), len(Y)); gains.append(inb(P[ix], Y[ix]) - inb(B0[ix], Y[ix]))
print("gain in within-2x (pct points), bootstrap 90%%: %.1f [%.1f, %.1f]" % (100*np.mean(gains), 100*np.percentile(gains,5), 100*np.percentile(gains,95)))
