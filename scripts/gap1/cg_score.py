"""Chhattisgarh gauge levels (docs/paper/gap1_results.md, rules written first): app dams, the app's own code, gauge levels added in memory only."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, levels, satsilt, scene, store
SRC = Path("D:/ris-tools/cg_levels/levels.csv")
# first word in the report -> (gdw id, design usable storage in the national silt register). "Dhamtari" = Ravishankar Sagar (name is split over two lines)
DAMS = {"Kharang": 1825, "Maniyari": 1821, "Kodar": 1843, "Kharkhara": 1850, "Tandula": 1851, "Ravishankar": 1852, "Murumsilli": 1853, "Sikasar": 1854, "Sondur": 1858, "Gondli": 20845, "Minimata": 331}


def table():
    t = pd.read_csv(SRC, parse_dates=["date"]); t = t.dropna(subset=["date", "level", "live", "full"])
    t["dam"] = t.text.str.split().str[0].replace({"Dhamtari": "Ravishankar"}); return t


def gauge(t, dam):
    """Clean daily levels, full level, lowest usable level (the department's table at zero storage), its storage at full level."""
    x = t[(t.dam == dam) & t.date.between("2012-01-01", "2025-12-31")]; full, cap = x.full.median(), x.live_full.median()
    x = x[x.level.between(full - 60, full + 3) & x.live.between(0, cap * 1.1)].groupby("date", as_index=False)[["level", "live"]].median()
    from sklearn.isotonic import IsotonicRegression
    keep = np.ones(len(x), bool)
    for _ in range(3):                                     # the department's level -> storage table, read back from its own daily pairs
        iso = IsotonicRegression(out_of_bounds="clip").fit(x.level[keep], x.live[keep]); r = np.abs(iso.predict(x.level) - x.live) / cap; keep = (r < .03).values if hasattr(r, "values") else r < .03
    g = x[keep]; low = g[(g.live > .002 * cap) & (g.live < .12 * cap)]
    if len(low) >= 5 and low.level.max() - low.level.min() > .3:       # lake bottom: storage grows about with the square of depth, so its root is a line
        k, c = np.polyfit(low.level, np.sqrt(low.live), 1); lo = -c / k; how = "table near zero"
    else: lo, how = None, "never low enough"
    z = g[g.live <= .002 * cap].level
    if lo is not None and len(z): lo = max(lo, float(z.quantile(.9))) if z.quantile(.9) < low.level.min() + .5 else lo
    return g[["date", "level"]].rename(columns={"level": "level_m"}).assign(level_unc_m=.01, source="State gauge (CG WRD)"), full, lo, cap, how, len(x) - len(g), float(g.level.min()), float(g.live.min() / cap)

if __name__ == "__main__":
    t = table(); old_l, old_r = satsilt.levels, store.read_df; R = []
    for dam, g in DAMS.items():
        rid = f"gdw-{g}"
        if store.read_json(rid, "reservoir") is None: continue
        res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); a = res.attrs; s = scene.survey_record(res).get("gross") or {}; lv, full, lo, cap, how, slips, lmin, vmin = gauge(t, dam)
        sw = old_r(rid, "swot_levels", ["date"]); j = pd.merge_asof(sw.sort_values("date")[["date", "level_m"]].astype({"date": "datetime64[ns]"}), lv[["date", "level_m"]].rename(columns={"level_m": "g"}).astype({"date": "datetime64[ns]"}), on="date", direction="nearest", tolerance=pd.Timedelta(days=2)).dropna() if sw is not None and len(sw) else pd.DataFrame()
        e = j.level_m - j.g if len(j) else pd.Series(dtype=float); spread = float((e - e.median()).abs().median()) if len(e) else None
        cur = old_r(rid, "levels", ["date"]); parts = [lv] + [q.drop(columns="offset_m", errors="ignore") for _, q in cur.groupby("source")] if cur is not None and len(cur) else [lv]
        merged, notes = levels.align_sources(sorted([p for p in parts if not str(p.source.iloc[0]).startswith(("Terrain", "ICESat"))], key=lambda p: p is not lv)); pairs = levels.pair_with_areas(old_r(rid, "water", ["date"]), merged)
        catch = (store.read_json(rid, "catchment") or {}).get("area_km2") or a.get("catch_skm"); b, c = a["year_dam"], a["cap_mcm"]; live0 = scene._design_live(res); y = s.get("year_survey") or 2026.5; key = scene.lake_key(res) if s else None
        ok = (spread is None or spread < .5) and (live0 is None or abs(cap / live0 - 1) < .05)
        e0 = scene._estimate(res, b, c, catch, y, key); satsilt.levels = lambda r, _r=rid: ((full, lo) if lo is not None else old_l(r)) if r == _r else old_l(r); store.read_df = lambda r, n, d=None, _r=rid: pairs if (r, n) == (_r, "pairs") else old_r(r, n, d)
        e1 = scene._estimate(res, b, c, catch, y, key) if ok else e0; m = satsilt.measured(rid, live0); satsilt.levels, store.read_df = old_l, old_r
        R.append(dict(dam=dam, days=len(lv), slips=slips, pairs=len(pairs), before=len(old_r(rid, "pairs") if old_r(rid, "pairs") is not None else []), full=full, low=lo and round(lo, 2), oldlow=old_l(rid)[1], lowest=lmin, at=round(vmin, 3), how=how, swot=None if spread is None else round(spread, 2), nsw=len(e), live0=live0, table=cap, seen=m and round(m["seen_share"], 2), live_now=m and round(m["live_mcm"], 1), truth=s.get("loss_mcm"), model=e0.get("model_only_mcm", e0["loss_mcm"]), app=e0["loss_mcm"], new=e1["loss_mcm"], fixed0=bool(e0.get("corrected")), fixed=bool(e1.get("corrected"))))
    d = pd.DataFrame(R); 
    for k in ("model", "app", "new"): d["e_" + k] = ((d[k] / d.truth - 1) * 100).round(0)
    print(d.round(2).to_string()); l = lambda x, k: np.abs(np.log(x[k].astype(float) / x.truth))
    for lab, x in (("newly corrected", d[d.fixed & ~d.fixed0]), ("corrected with gauge", d[d.fixed]), ("all", d)):
        x = x[x.truth.notna()]; print(f"{lab} n={len(x)}: " + "  ".join(f"{k}: median {x['e_' + k].abs().median():.0f}% mean log {l(x, k).mean():.3f}" for k in ("model", "app", "new")) if len(x) else lab + " none")
