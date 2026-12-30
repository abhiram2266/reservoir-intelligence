"""Levels from space on surveyed lakes outside the app. Rule: docs/paper/gap1_results.md. Survey = check only."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from space_levels import load
from space_levels_locked import answer, cols
from ris import catalog, satsilt, siltmodel, storage, store
ROOT = satsilt.ROOT; SIG = float(np.hypot(.07, .062 / .816)); D = load(0); f, l, hi, lo, H, _, _ = cols(D); kh = float(np.nanmedian((f - l) / H)); ks = float(np.median((f - l) / np.maximum(hi - lo, .5)))
sp = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake"); c = pd.read_csv(ROOT / "data/benchmark/fresh_candidates_raw.csv").drop_duplicates("g"); app = set(store.processed_ids()); R = []; why = {}
for r in c[c.cap >= 10].itertuples():
    def no(w): why[w] = why.get(w, 0) + 1
    fp = ROOT / f"data/benchmark/fresh/pairs_{int(r.g)}.csv"
    if f"gdw-{int(r.g)}" in app: no("in the app"); continue
    if r.why == "too large": no("capacity too large"); continue
    if not fp.exists(): no("no images or heights"); continue
    p = pd.read_csv(fp, parse_dates=["date"]); p = p[p.seen >= .9].copy(); p["level_m"] -= satsilt.SWOT_GAP_M; a = catalog.get_reservoir(int(r.g)).attrs; s = sp.loc[r.lake]; yb, catch, h = a.get("year_dam"), a.get("catch_skm"), a.get("dam_hgt_m")
    if len(p) < 12: no("under 12 pairs"); continue
    if not (yb and catch and h and yb < s.year_survey and r.ls == r.ls): no("no year, catchment, height or usable share"); continue
    d = dict(q=p, hi=p.level_m.quantile(.99), lo=p.level_m.quantile(.01), dam_h=float(h), a_hi=p.area_km2.quantile(.98)); V, ok = answer(d, kh, ks)
    if not ok: no("not trusted"); continue
    dep = np.sqrt(kh * h * ks * max(d["hi"] - d["lo"], .5)); F, L = float(d["hi"]), float(min(d["hi"] - dep, d["lo"])); live0 = r.cap * r.ls; x = storage.live_capacity(p, L, F, n_boot=2); top = p[p.level_m >= F - .1 * (F - L)].area_km2
    if not x or len(top) < 3 or live0 / (F - L) > top.median() or (x["measured_share"] or 0) < satsilt.MIN_COVER: no("app's checks"); continue
    e = siltmodel.estimate(yb, r.cap, catch, s.year_survey, live0, r.lake); z = siltmodel.estimate(yb, r.cap, catch, (p.date.dt.year.min() + p.date.dt.year.max()) / 2, live0, r.lake)
    assert e["held_out"]; meas = (live0 - x["live_mcm"]) * e["loss_mcm"] / z["loss_mcm"] + e["dead_loss_mcm"]; o = dict(name=r.lake.split("|")[1][:22], cap=r.cap, truth=s.gross_loss, model=e["loss_mcm"], meas=meas)
    for k, g in (("new", SIG), ("s07", .07)): satsilt.SIGMA = g; o[k] = satsilt.fuse(e["loss_mcm"], meas, r.cap)[0]
    R.append(o)
m = pd.DataFrame(R); print("sigma", round(SIG, 3), "| left out:", why)
for k in ("model", "new", "s07"): e = (m[k] / m.truth - 1).abs() * 100; g = np.log(m[k] / m.truth).abs(); print(f"{k:6s} n {len(m)} median {e.median():.1f} mean {e.mean():.1f} log {g.mean():.3f} better {(g < np.log(m.model / m.truth).abs()).sum()} within 25 % {(e <= 25).sum()} capacity miss {((m[k] - m.truth).abs() / m.cap * 100).median():.1f}")
for k in ("model", "new"): m[k + "%"] = (m[k] / m.truth - 1) * 100
print(m.round(1).to_string(index=False))
