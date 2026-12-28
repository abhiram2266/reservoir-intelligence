"""Gap 1 baseline = standard engineering practice for dead-zone silt:
 total silt = national median yield (CWC surveys, excluding the scored lake) x catchment x age
 dead share = Empirical Area-Reduction (Borland & Miller 1958; Strand & Pemberton 1982 curves): MDDL relative depth
              p = (dead0/gross0)^(1/M) for capacity ~ depth^M; share of silt below p from the type curve.
 Variants: M = 2.0 (type III hill), 3.0 (type II), and the best of the four types chosen on EXPLORE lakes.
 Also 'oracle total': the survey's own total x EAR share (an upper bound for EAR, not usable without a survey).
Compared with our dead model (gap1_dead_confirm.csv on CONFIRM; CV on EXPLORE). Nothing here is tuned on CONFIRM."""
from pathlib import Path
import sys
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT/"scripts/silt_research"))
from ear import band_share
d = pd.read_csv(ROOT/"data/benchmark/gap1_dead_split.csv")
t = pd.read_csv(ROOT/"data/benchmark/gap1_truth.csv")
g = t[(t.method=="hydrographic") & t.gross_loss.gt(0) & t.catchment_km2.gt(0) & t.year_survey.gt(t.year_built)].copy()
g["lake"] = (g.state.fillna("").str.lower()+"|"+g.name_river.fillna("").str.lower()).str.strip()
g["y"] = g.gross_loss/(g.year_survey-g.year_built)/g.catchment_km2
def share(s, M, typ): return band_share(typ, 0, float(s)**(1/M))
def err(p, h): return np.abs(np.clip(p, 1e-6, None)/h.dead_loss.values - 1)
rows = {}
for part in ("EXPLORE", "CONFIRM"):
    h = d[d.part==part].reset_index(drop=True)
    nat = np.array([g[g.lake!=l].y.median() for l in h.lake])
    total_nat = nat*h.catchment_km2*h.age; s = h.dead0/h.gross0
    for typ, M in (("III", 2.0), ("II", 3.0), ("I", 3.8), ("IV", 1.3)):
        sh = np.array([share(x, M, typ) for x in s])
        rows[(part, f"national x EAR type {typ}")] = err(np.minimum(total_nat*sh, h.dead0), h)
        rows[(part, f"ORACLE survey total x EAR type {typ}")] = err(np.minimum(h.gross_loss*sh, h.dead0), h)
for (part, k), e in rows.items():
    if part == "EXPLORE": print(f"EXPLORE {k:38s} median {100*np.median(e):5.1f}%")
best = min([k for p, k in rows if p=="EXPLORE" and k.startswith("national")], key=lambda k: np.median(rows[("EXPLORE", k)]))
best_o = min([k for p, k in rows if p=="EXPLORE" and k.startswith("ORACLE")], key=lambda k: np.median(rows[("EXPLORE", k)]))
c = pd.read_csv(ROOT/"data/benchmark/gap1_dead_confirm.csv")
print(f"\nCONFIRM (87 lakes): ours {100*c.err.median():.1f}% | standard practice ({best}) {100*np.median(rows[('CONFIRM', best)]):.1f}% | "
      f"EAR with the survey's OWN total ({best_o}) {100*np.median(rows[('CONFIRM', best_o)]):.1f}%")
from scipy.stats import wilcoxon
h = d[d.part=="CONFIRM"].reset_index(drop=True); assert np.allclose(h.dead_loss.values, c.true_mcm.values); ours = c.err
print("ours better than standard practice on", int((ours.values < rows[("CONFIRM", best)]).sum()), "of", len(h), "| Wilcoxon p", wilcoxon(ours.values, rows[("CONFIRM", best)]).pvalue)
b = rows[("CONFIRM", best)]; o = ours.values
for k, e in (("ours", o), ("standard practice", b)):
    print(f"{k:18s} within 25% {100*np.mean(e<=.25):4.1f}% | within 50% {100*np.mean(e<=.5):4.1f}% | 75th pct {100*np.quantile(e,.75):5.1f}% | 90th {100*np.quantile(e,.9):6.1f}%")
print("log-ratio test (signed size of miss): Wilcoxon on |log(pred/true)| p =",
      wilcoxon(np.abs(np.log1p(-np.clip(o,0,.999))*0+np.log(1+o)), np.abs(np.log(1+b))).pvalue)
