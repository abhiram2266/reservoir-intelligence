"""Evaluate the survey-free silt test on every finished waterline run.

For each <rid>_waterline_full.csv:
  1. level accuracy of each shoreline statistic against the dam gauge (gauge used only to check);
  2. silt lost between the first and the last 10-year era, from shoreline levels + lake areas (era_silt.compare),
     for each level statistic;
  3. every consecutive pair of eras (rate stability);
  4. the CWC survey's long-term rate beside it (validation only).
Writes silt_eval.json and prints a plain table.
"""
import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SP = Path(r"D:\ris-tools\silt_research")
ROOT = Path(r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence")
sys.path.insert(0, str(SP))
import era_silt as E  # noqa: E402

MAX_LOW = 0.05                  # max share of shoreline points on SRTM's Feb-2000 water surface
STRICT = True                   # use only days re-measured with the flat-water check
AREA_SOURCE = "quick"     # "quick" (waterline's own NDWI) or "water.csv"
ZCOLS = ["z_nf_b10", "z_nf_b20", "z_nf_med", "z_steep_b10", "z_steep_med", "z_b10", "z_b20", "z_p10", "z_med"]


def gauge_accuracy(d):
    q = d.dropna(subset=["level_m"])
    out = {}
    for k in ZCOLS:
        if k not in q or q[k].notna().sum() < 8:
            continue
        qq = q.dropna(subset=[k])
        qq = qq[qq[k] > qq[k].round().value_counts().index[0] + 1]   # above SRTM's Feb-2000 flat water surface
        if len(qq) < 8:
            continue
        e = qq[k] - qq.level_m
        off = e.median()
        out[k] = {"n": int(len(qq)), "offset_m": round(float(off), 2),
                  "median_abs_err_m": round(float(np.median(abs(e - off))), 2),
                  "p90_abs_err_m": round(float(np.percentile(abs(e - off), 90)), 2),
                  "r": round(float(qq[k].corr(qq.level_m)), 3)}
    return out


def era_pairs(d, zcol):
    dd = d.rename(columns={zcol: "z"})[["date", "z", "area_km2"]].dropna().copy()
    dd["date"] = pd.to_datetime(dd.date)
    first_last, flat = E.compare(dd)
    eras = E.eras(dd[dd.z > flat + 0.5] if flat is not None else dd)
    keys = sorted(eras)
    steps = []
    for k0, k1 in zip(keys, keys[1:]):
        sub = pd.concat([eras[k0], eras[k1]])
        r, _ = E.compare(sub)
        if r:
            steps.append({k: r[k] for k in ("era_old", "era_new", "band_m", "lost_mcm", "lost_lo_mcm", "lost_hi_mcm", "rate_mcm_yr")})
    return first_last, steps, flat


def survey(rid):
    try:
        s = json.load(open(ROOT / "data" / "results" / rid / "sediment.json"))
        return {"rate_mcm_yr": s.get("rate_mcm_yr"), "source": s.get("source")}
    except Exception:  # noqa: BLE001
        return None


def load(rid_or_path):
    """All rows measured for a dam: final CSV + checkpoint files; drop broken lines and striped Landsat-7."""
    import os
    p = Path(rid_or_path)
    rid = p.name.split("_waterline")[0].split("_preview")[0]
    fs = [SP / f"{rid}_waterline_full.csv"] + sorted(SP.glob(f"{rid}_waterline_*part.csv"))
    fs = [f for f in fs if f.exists()] or [p]
    def _read(f):
        # old save files can mix row widths (code changed mid-run): keep rows matching the header, say how many not
        import csv as _csv
        rows = list(_csv.reader(open(f, encoding="utf-8", errors="ignore")))
        if not rows:
            return pd.DataFrame()
        good = [r for r in rows[1:] if len(r) == len(rows[0])]
        if len(good) < len(rows) - 1:
            print(f"   note: {Path(f).name}: skipped {len(rows) - 1 - len(good)} odd-width rows (re-measured elsewhere)")
        x = pd.DataFrame(good, columns=rows[0]).replace("", np.nan)
        for c in x.columns:
            if c not in ("date", "sat", "id", "skipped_id"):
                x[c] = pd.to_numeric(x[c], errors="coerce")
        return x
    d = pd.concat([_read(f) for f in fs], ignore_index=True)
    d = d[d.date.astype(str).str.match(r"\d{4}-\d\d-\d\d")].copy()
    d = d[~((d.sat == "landsat-7") & (d.date.astype(str).str[:10] > "2003-05-31"))]
    for c in d.columns:
        if c not in ("date", "sat", "id", "skipped_id"):
            d[c] = pd.to_numeric(d[c], errors="coerce")
    # one row per day, the flat-water-checked version when there is one; THEN drop days whose shoreline lay on
    # SRTM's 2000 water (fixed 2026-12-16: filtering first let the unchecked copy of a rejected day back in)
    if "frac_low" in d:
        d = d.sort_values("frac_low", na_position="first")
    d = d.drop_duplicates("date", keep="last").sort_values("date")
    if "frac_low" in d and MAX_LOW is not None:
        n0 = len(d)
        if STRICT:
            d = d[d.frac_low.notna()]                  # only days measured with the flat-water check
        d = d[~(d.frac_low > MAX_LOW)]
        print(f"   {rid}: {len(d)} of {n0} days kept (flat-water check{', strict' if STRICT else ''})")
    if AREA_SOURCE == "water.csv":            # the project's careful water areas (gap-filled, outliers flagged)
        w = ROOT / "data" / "results" / rid / "water.csv"
        if w.exists():
            wa = pd.read_csv(w, parse_dates=["date"])
            wa = wa[wa.usable & ~wa.outlier][["date", "area_km2"]].rename(columns={"area_km2": "area_w"})
            d["date"] = pd.to_datetime(d.date)
            d = d.merge(wa, on="date", how="inner")
            d["area_quick"] = d.area_km2
            d["area_km2"] = d.area_w
    if "level_m" not in d or d.level_m.isna().all():   # gauge, for checking only
        off = None
        for name in ("official_daily", "cwc_weekly"):
            f = ROOT / "data" / "results" / rid / f"{name}.csv"
            if f.exists():
                off = pd.read_csv(f, parse_dates=["date"]); break
        if off is not None:
            d["date"] = pd.to_datetime(d.date)
            d = pd.merge_asof(d.drop(columns=["level_m"], errors="ignore"), off[["date", "level_m"]].dropna().sort_values("date"),
                              on="date", direction="nearest", tolerance=pd.Timedelta(days=3))
    return rid, d


def pick_level(d):
    """Gauge-free choice of the shoreline statistic: the one that rises most steadily with lake area
    (Spearman, scenes above the SRTM flat level). A true level must rise with area."""
    best, rho_best = None, -1
    for k in ZCOLS:
        if k not in d:
            continue
        x = d.dropna(subset=[k, "area_km2"])
        if len(x) < 30:
            continue
        flat = x[k].round().value_counts().index[0]
        x = x[x[k] > flat + 1]
        rho = x[k].corr(x.area_km2, method="spearman")
        if rho > rho_best:
            best, rho_best = k, rho
    return best, round(float(rho_best), 3)


def total_estimate(rid, d, z, fl):
    """Whole-reservoir silt rate from the band loss, by inverting the area-reduction method (ear.py)."""
    import ear
    sys.path.insert(0, str(ROOT))
    from ris import catalog
    if not fl or not z:
        return None
    res = catalog.get_reservoir(int(rid[4:]))
    h, cap = res.attrs.get("dam_hgt_m"), res.attrs.get("cap_mcm")
    full = float(d[z].quantile(0.97))           # full level: highest shoreline level the satellite saw
    if not h:
        return None
    floor = full + 3 - float(h)
    # full area: median area on the days with the highest levels (the largest areas include photos where the lake
    # mask merged with flooded land or nearby water)
    top = d[d[z] >= d[z].quantile(0.9)]
    a_full = float(top.area_km2.median())
    M = ear.shape_from_design(a_full, full - floor, cap)
    out = ear.total_from_band(fl["lost_mcm"], fl["band_m"][0], fl["band_m"][1], floor, full, M)
    if out and out["total"] is not None and fl.get("years"):
        out["rate_mcm_yr"] = round(out["total"] / fl["years"], 2)
        out["rate_lo"] = round(fl["lost_lo_mcm"] / out["band_share"] / fl["years"], 2)
        out["rate_hi"] = round(fl["lost_hi_mcm"] / out["band_share"] / fl["years"], 2)
    return out


def trend(d, z, boot=300, seed=2, drop_flat=True):
    """All scenes at once: area = f(level) + b * year + sensor offset (f isotonic, fitted by back-fitting).
    b (km2 per year at a fixed level) times the band height = storage change per year in the band (MCM/yr);
    a shrinking area at the same level (b < 0) is space filled by silt. Sensor offsets keep a Landsat-5 vs 8
    edge difference from posing as change, where sensors overlap in time."""
    from sklearn.isotonic import IsotonicRegression
    x = d.dropna(subset=[z, "area_km2"]).copy()
    if drop_flat:
        flat = x[z].round().value_counts().index[0]
        x = x[x[z] > flat + 1]
    if len(x) < 40:
        return None
    lo, hi = x[z].quantile(0.1), x[z].quantile(0.9)
    x = x[(x[z] >= lo) & (x[z] <= hi)]
    x["t"] = pd.to_datetime(x.date).dt.year + pd.to_datetime(x.date).dt.dayofyear / 365.25
    sens = sorted(x.sat.unique())

    def fit(xx):
        X = np.column_stack([xx.t - xx.t.mean()] + [(xx.sat == s_).astype(float) for s_ in sens[1:]])
        beta = np.zeros(X.shape[1])
        for _ in range(15):
            iso = IsotonicRegression(out_of_bounds="clip").fit(xx[z], xx.area_km2 - X @ beta)
            r = xx.area_km2 - iso.predict(xx[z])
            beta = np.linalg.lstsq(X, r, rcond=None)[0]
        return beta[0]
    b = fit(x)
    rng = np.random.default_rng(seed)
    bs = [fit(x.sample(len(x), replace=True, random_state=rng.integers(1e9))) for _ in range(boot)]
    h = hi - lo
    return {"band_m": [round(lo, 2), round(hi, 2)], "years": [int(x.t.min()), int(x.t.max())], "n": int(len(x)),
            "sensors": sens, "km2_per_yr": round(float(b), 4),
            "band_loss_mcm_yr": round(float(-b * h), 2),
            "lo": round(float(-np.percentile(bs, 95) * h), 2), "hi": round(float(-np.percentile(bs, 5) * h), 2)}


def main(paths):
    res = {}
    for p in paths:
        rid, d = load(p)
        if not len(d):
            continue
        chosen, rho = pick_level(d)
        r = {"scenes": int(len(d)), "years": [str(d.date.min())[:10], str(d.date.max())[:10]],
             "chosen_level": chosen, "chosen_rho_area": rho,
             "gauge": gauge_accuracy(d), "survey": survey(rid), "silt": {}}
        for z in ZCOLS:
            if z in d and d[z].notna().sum() >= 2 * E.MIN_SCENES:
                fl, steps, flat = era_pairs(d, z)
                r["silt"][z] = {"first_vs_last": fl, "steps": steps, "srtm_flat_level": flat}
        r["trend"] = trend(d, chosen) if chosen else None
        r["total"] = total_estimate(rid, d, chosen, r["silt"].get(chosen, {}).get("first_vs_last"))
        res[rid] = r
        print(f"\n== {rid}: {r['scenes']} scenes {r['years']}; level picked without gauge: {chosen} (rho {rho}); survey: {r['survey']}")
        for k, g in r["gauge"].items():
            print(f"   level {k:12s} vs gauge: n={g['n']:4d} median|err| {g['median_abs_err_m']:.2f} m  r={g['r']}")
        if r.get("trend"):
            t = r["trend"]
            print(f"   TREND (all photos, sensor offsets {t['sensors']}): band {t['band_m']} {t['years']} n={t['n']}: "
                  f"band loss {t['band_loss_mcm_yr']} MCM/yr [{t['lo']}, {t['hi']}]")
        if r.get("total"):
            t = r["total"]
            print(f"   WHOLE-LAKE silt (type {t['type']}, M {t['M']}, band holds {100*t['band_share']:.1f}% of silt): "
                  f"{t.get('rate_mcm_yr')} MCM/yr [{t.get('rate_lo')}, {t.get('rate_hi')}]  vs survey {(r['survey'] or {}).get('rate_mcm_yr')}")
        for z, s in r["silt"].items():
            fl = s["first_vs_last"]
            if fl:
                print(f"   silt  {z:12s} {fl['era_old']} -> {fl['era_new']} band {fl['band_m']}: lost {fl['lost_mcm']} MCM "
                      f"[{fl['lost_lo_mcm']}, {fl['lost_hi_mcm']}] = {fl['rate_mcm_yr']} MCM/yr")
            else:
                print(f"   silt  {z:12s} not enough eras/overlap (SRTM flat {s['srtm_flat_level']})")
    json.dump(res, open(SP / "silt_eval.json", "w"), indent=1, default=str)
    return res


if __name__ == "__main__":
    if "--water-csv" in sys.argv:
        AREA_SOURCE = "water.csv"; sys.argv.remove("--water-csv")
    main(sys.argv[1:] or sorted(glob.glob(str(SP / "*_waterline_full.csv"))))
