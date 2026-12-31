"""Upper part of the depth maps: as now, A (dry-land bug fixed), B (every cell follows the measured area-level curve).
Judge 1: ICESat-2 dry-ground heights. Judge 2: surveyed capacity. Rule: docs/paper/gap1_results.md. Saved files only."""
import re, sys, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, depthmap, scene, store, validate  # noqa: E402


def dry_laser(res, g):
    """(row, col, height) of laser points on ground that was dry that day, on the gauge datum."""
    rid = res.id; p = validate.DATA / f"{rid}.parquet"; lv = store.read_df(rid, "levels", ["date"])
    if not p.exists() or lv is None or not len(lv) or validate.laser_built(rid): return None
    t = pd.read_parquet(p); t = t[t.h_te_uncertainty < validate.MAX_H_UNC]
    if not len(t): return None
    dz = ((store.read_json(rid, "validation_icesat2_curve") or {}).get("datum") or {}).get("offset_m", (store.read_json(rid, "datum") or {}).get("offset_m", 0.0))
    h = np.asarray(validate._gauge_heights(res, t)) - dz; day = pd.to_datetime(t.time).dt.tz_localize(None).dt.normalize()
    wl = np.asarray(validate._level_on(validate._daily_levels(lv), day), float)
    r = ((g["bbox"][3] - t.lat.to_numpy()) / g["step"]).astype(int); c = ((t.lon.to_numpy() - g["bbox"][0]) / g["step"]).astype(int)
    ok = np.isfinite(wl) & (h > wl + validate.DRY_MARGIN) & (h < g["full_level_m"] + .5) & (r >= 0) & (c >= 0) & (r < g["depth"].shape[0]) & (c < g["depth"].shape[1])
    return r[ok], c[ok], h[ok]


def one(rid):
    try:
        res = catalog.get_reservoir(int(rid[4:])); info = store.read_json(rid, "depth_info"); pr = store.read_df(rid, "pairs", ["date"])
        if not info or pr is None or not (store.folder(rid) / "depth_raw.npz").exists(): return None
        s = scene.survey_record(res).get("gross") or {}; out = dict(rid=rid, name=res.name[:20], cap=res.attrs.get("cap_mcm"))
        if (s.get("loss_mcm") or 0) > 0: out["truth"] = s["initial_mcm"] - s["loss_mcm"]
        las = None
        for how in ("now", "A", "B"):
            g = depthmap.build(res, pr, info["full_level_m"], upper=how)
            if g is None: return None
            if las is None: las = dry_laser(res, g) or ()
            out["vol_" + how] = g["volume_mcm"]; out["goal"] = g.get("capacity_goal_mcm")
            if len(las):
                z = g["full_level_m"] - g["depth"][las[0], las[1]]; k = np.isfinite(z) if how == "now" else k
                out["n"] = int(k.sum()); out["gap_" + how] = float(np.nanmedian(np.abs(las[2] - z)[k])) if k.any() else np.nan
        return out
    except Exception as e:  # noqa: BLE001
        return dict(rid=rid, err=f"{type(e).__name__}: {str(e)[:120]}")


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: R = [x for x in ex.map(one, [r for r in store.processed_ids() if r.startswith("gdw-")]) if x]
    d = pd.DataFrame(R); d.to_csv("D:/ris-tools/map_upper_test.csv", index=False)
    if "err" in d: print("errors", d.err.notna().sum(), d.err.dropna().unique()[:5])
    L = d[d.n >= 30]; T = d[d.truth.notna() & d.goal.notna()]; G = d[d.goal.notna()]
    print("laser dams", len(L), "surveyed", len(T), "maps with goal", len(G))
    for k in ("now", "A", "B"):
        e = T["vol_" + k] / T.truth; q = L["gap_" + k]; b = q - L.gap_now
        print(f"{k:4} laser miss {q.median():.2f} m, better {(b < -.05).sum()} worse {(b > .05).sum()} | survey: median {(e - 1).abs().median() * 100:.1f} %, mean log {np.log(e).abs().mean():.3f}, >25 % {((e - 1).abs() > .25).sum()}, <=10 % {((e - 1).abs() <= .1).sum()} | within 5 % of goal {((G['vol_' + k] / G.goal - 1).abs() <= .05).sum()} of {len(G)}")
