"""Gap 1b round 6: MEASURED band silt + Empirical Area-Reduction (Borland & Miller 1958; Strand & Pemberton 1982
type curves) -> silt of the whole lake, the live zone and the dead zone. No parameter is fitted to surveys.

Per dam (needs satellite water photos + gauge levels + the CWC weekly level-storage table):
  band [L1,L2]  = levels both the satellite (2-98 % of gauge-read photo levels, last 10 yrs) and the table cover
  band silt     = table volume - satellite volume in the band (MCM)
  floor         = riverbed (our depth model's bottom level; else FRL - dam height)
  MDDL          = level where the table's live storage is zero (isotonic fit); else CEA MDDL
  type          = EAR type from M = A_full * H / gross capacity (register)
  total silt    = band silt / EAR share(band);  live silt = total * EAR share(MDDL..FRL);  dead = total - live
Quality flags (no survey used): 'impossible' band silt < -5 % of band volume (datum/table mismatch);
  'table_revised' table live capacity differs from the register's design live storage by > 5 %.
Truth (report only): CWC hydrographic survey, moved to 2021.5 at its own average rate."""
import sys, json, glob
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.isotonic import IsotonicRegression
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT/"scripts/silt_research"))
from ris import store
from ear import type_of, band_share, shape_from_design
GAUGE = ("CEA official", "CWC weekly bulletin", "DAHITI", "India-WRIS", "Gauge")
nr = pd.read_parquet(ROOT/"data/official/nrld.parquet").set_index("nrld_id")
mt = pd.read_csv(ROOT/"data/official/nrld_gdw_match.csv"); mt = mt[mt.confidence.isin(["high", "medium"])].drop_duplicates("gdw_id").set_index("gdw_id")

def one(rid, years=10):
    p = store.read_df(rid, "pairs", ["date"]); w = store.read_df(rid, "cwc_weekly", ["date"])
    if p is None or w is None or "live_bcm" not in w: return None
    w = w.dropna(subset=["level_m", "live_bcm"])
    p = p[(p.date.dt.year >= p.date.dt.year.max() - years + 1) & (p.clear_frac >= 0.9) & p.level_source.isin(GAUGE)]
    if len(w) < 30 or len(p) < 25: return None
    res = store.read_json(rid, "reservoir") or {}; at = res.get("attrs", {})
    cea = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}
    frl = cea.get("frl_m") or float(w.frl_m.median())
    v = IsotonicRegression(out_of_bounds="clip").fit(w.level_m, 1000 * w.live_bcm)
    cap = float(1000 * w.live_cap_bcm.median())
    # FRL sanity: the table must reach (nearly) full capacity at FRL; otherwise use the level where it does
    if v.predict([frl])[0] < 0.9 * cap and w.level_m.max() > frl: frl = float(w.level_m[w.live_bcm * 1000 >= 0.98 * cap].min())
    zero = w.level_m[w.live_bcm <= 0.002].max() if (w.live_bcm <= 0.002).any() else np.nan
    mddl = zero if zero == zero else cea.get("mddl_m")
    lo, hi = np.quantile(p.level_m, [.02, .98])
    L1, L2 = max(lo, w.level_m.min()), min(hi, w.level_m.max(), frl)
    if L2 - L1 < 1: return None
    a = IsotonicRegression(out_of_bounds="clip").fit(p.level_m, p.area_km2)
    z = np.linspace(L1, L2, 400); sat = float(np.trapezoid(a.predict(z), z)); tab = float(v.predict([L2])[0] - v.predict([L1])[0])
    if tab <= 0: return None
    deep = ((store.read_json(rid, "validation_survey") or {}).get("deep") or {})
    floor = deep.get("bottom_level_m") or (frl - at["dam_hgt_m"] if at.get("dam_hgt_m") else None)
    gross = at.get("cap_mcm")
    gid = int(rid.split("-")[1]); reg_live = np.nan
    if gid in mt.index and mt.loc[gid, "nrld_id"] in nr.index:
        reg_live = nr.loc[mt.loc[gid, "nrld_id"], "live_storage_mcm"]; gross = nr.loc[mt.loc[gid, "nrld_id"], "gross_storage_mcm"] or gross
    out = dict(rid=rid, frl=frl, mddl=mddl, floor=floor, L1=L1, L2=L2, sat_band=sat, table_band=tab, table_cap=cap, band_cover=tab / cap,
               band_silt=tab - sat, band_silt_pct=100 * (tab - sat) / tab, reg_live=reg_live, gross_reg=gross,
               flag_impossible=(tab - sat) / tab < -0.05, flag_table_revised=bool(reg_live == reg_live and abs(cap / reg_live - 1) > 0.05))
    if floor is None or not gross or not (floor < L1): return out
    H = frl - floor; M = shape_from_design(float(a.predict([frl])[0]), H, gross)
    if not M: return out
    t = type_of(M); share = lambda z0, z1: band_share(t, max((z0 - floor) / H, 0), min((z1 - floor) / H, 1))
    F = share(L1, L2); total = (tab - sat) / F if F > 1e-3 else np.nan
    Fl = share(mddl, frl) if mddl == mddl and mddl is not None else np.nan
    out.update(M=M, type=t, F_band=F, total_silt=total, live_silt=total * Fl if Fl == Fl else np.nan)
    out["dead_silt"] = out["total_silt"] - out["live_silt"] if out["live_silt"] == out["live_silt"] else np.nan
    return out

if __name__ == "__main__":
    rows = []
    for f in sorted(glob.glob(str(ROOT/"data/results/gdw-*/pairs.csv"))):
        rid = Path(f).parent.name
        try: r = one(rid)
        except Exception as e: r = None; print("ERR", rid, e)
        if not r: continue
        vs = (store.read_json(rid, "validation_survey") or {}).get("survey") or {}
        for k in ("gross", "live"):
            s = vs.get(k)
            if s and s.get("loss_mcm") and s["year_survey"] > s["year_built"]:
                f_now = (2021.5 - s["year_built"]) / (s["year_survey"] - s["year_built"])
                r[f"{k}0"] = s["initial_mcm"]; r[f"{k}_true_now"] = s["loss_mcm"] * f_now; r[f"{k}_survey_year"] = s["year_survey"]
        rows.append(r)
    d = pd.DataFrame(rows); d.to_csv(ROOT/"data/benchmark/gap1_ear_band.csv", index=False)
    print("dams measured:", len(d), "| flagged impossible:", int(d.flag_impossible.sum()), "| table revised:", int(d.flag_table_revised.sum()),
          "| with EAR total:", int(d.total_silt.notna().sum()))
    for k, est in (("gross", "total_silt"), ("live", "live_silt")):
        m = d.dropna(subset=[f"{k}_true_now", est]).copy()
        m["err_pp"] = 100 * (m[est] - m[f"{k}_true_now"]) / m[f"{k}0"]; m["err_rel"] = m[est] / m[f"{k}_true_now"] - 1
        for tag, q in (("all", m), ("clean (no flags)", m[~m.flag_impossible & ~m.flag_table_revised])):
            print(f"{k:5s} {tag:17s} n={len(q):2d} | median error {q.err_pp.median():+.2f} pp, median |error| {q.err_pp.abs().median():.2f} pp of capacity | "
                  f"median |% error| {100*q.err_rel.abs().median():.0f}% | within 25%: {100*(q.err_rel.abs()<=.25).mean():.0f}% | within 50%: {100*(q.err_rel.abs()<=.5).mean():.0f}% | true silt median {100*(q[f'{k}_true_now']/q[f'{k}0']).median():.1f}%")
