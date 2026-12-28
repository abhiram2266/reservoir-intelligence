"""Gap 1b round 11: HYBRID total silt = satellite-measured live-zone silt (band, scaled to the live zone; only dams that
pass the survey-free quality checks) + model dead-zone silt (hgb_mono_logf). Compared with the register model alone.
Every model is trained leave-one-lake-out (the scored dam's own survey never enters). Truth: CWC hydrographic gross
survey, moved to 2021.5 at its own average rate."""
from pathlib import Path
import sys, json
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(Path(__file__).parent)); sys.path.insert(0, str(ROOT))
from dead_select import features as dfeat, fit_predict as dfit
from total_explore2 import feats as tfeat, fit_pred as tfit
from ris import store
b = pd.read_csv(ROOT/"data/benchmark/gap1_ear_band.csv")
t = pd.read_csv(ROOT/"data/benchmark/gap1_truth.csv"); t["lake"] = (t.state.fillna("").str.lower()+"|"+t.name_river.fillna("").str.lower()).str.strip()
H = t[(t.method=="hydrographic") & t.gross0.gt(0) & t.gross_loss.gt(0) & t.year_survey.gt(t.year_built) & t.catchment_km2.gt(0)].copy()
H["age"] = H.year_survey-H.year_built; H["f"] = H.gross_loss/H.gross0
D = H[H.dead0.gt(0) & H.dead_loss.gt(0)].copy(); D["f"] = (D.dead_loss/D.dead0).clip(.005, 1)
rows = []
for _, r in b.iterrows():
    vs = (store.read_json(r.rid, "validation_survey") or {}).get("survey") or {}
    if not vs.get("name"): continue
    lake = (str(vs.get("state") or "").lower()+"|"+str(vs["name"]).lower()).strip()
    me = H[H.lake == lake]
    if not len(me): continue
    me = me.iloc[[0]].copy(); now = 2021.5
    me_now = me.copy(); me_now["age"] = now - me.year_built.values[0]
    # register model, total, at 2021.5
    tr = H[H.lake != lake]
    p_tot = float(tfit("hgb", tfeat(tr, "base"), tr.f.values, tfeat(me_now, "base"))[0]) * me.gross0.values[0]
    # dead model at 2021.5
    trd = D[D.lake != lake]
    dead0 = me.gross0.values[0] - me.live0.values[0] if me.live0.notna().all() else np.nan
    if not (dead0 > 0): continue
    me_d = me_now.assign(dead0=dead0)
    p_dead = float(np.clip(dfit("hgb_mono_logf", dfeat(trd), trd, dfeat(me_d)), .005, 1)[0]) * dead0
    live_cap = r.table_cap if r.table_cap == r.table_cap else me.live0.values[0]
    p_live_sat = max(r.band_silt_pct, 0)/100 * live_cap
    true_now = me.gross_loss.values[0] * (now - me.year_built.values[0]) / me.age.values[0]
    rows.append(dict(rid=r.rid, lake=lake, gross0=me.gross0.values[0], true=true_now, model=p_tot, hybrid=p_live_sat + p_dead,
                     dead_part=p_dead, live_sat=p_live_sat, cover=r.band_cover, clean=(not r.flag_impossible) and (not r.flag_table_revised)))
d = pd.DataFrame(rows); d.to_csv(ROOT/"data/benchmark/gap1_hybrid_eval.csv", index=False)
from scipy.stats import wilcoxon
for tag, q in (("all dams with a band", d), ("clean", d[d.clean]), ("clean, cover>=0.85", d[d.clean & (d.cover>=.85)]), ("clean, cover>=0.9", d[d.clean & (d.cover>=.9)])):
    if len(q) < 3: continue
    em = np.abs(q.model/q.true-1); eh = np.abs(q.hybrid/q.true-1)
    pm = 100*np.abs(q.model-q.true)/q.gross0; ph = 100*np.abs(q.hybrid-q.true)/q.gross0
    w = wilcoxon(eh, em).pvalue if len(q) >= 6 else np.nan
    print(f"{tag:22s} n={len(q):2d} | model median {100*em.median():5.1f}% ({pm.median():.2f} pp) | hybrid median {100*eh.median():5.1f}% ({ph.median():.2f} pp) | hybrid better on {(eh<em).sum()}/{len(q)} | Wilcoxon p {w:.3f}")
