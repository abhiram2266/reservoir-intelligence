"""Usable space today at dams with newly found official levels (official_levels_found.csv); heights that are not from the dam's gauge are lowered by the
national gap (0.47 m). No survey, no silt figure. Prints it next to the official usable capacity and our starting capacity."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import storage, store  # noqa: E402
GAP = .47; R = []
for r in pd.read_csv(ROOT / "data/benchmark/official_levels_found.csv").itertuples():
    p = store.read_df(r.rid, "pairs", ["date"]); p = p[p.date.dt.year >= p.date.dt.year.max() - 9].copy(); space = not any(k in r.sources for k in ("weekly", "gauge"))
    if space: p["level_m"] -= GAP
    top = p.level_m.quantile(.99) - r.full; c = storage.live_capacity(p, r.low, r.full, n_boot=20); near = p[p.level_m >= r.full - .1 * (r.full - r.low)].area_km2; a = near.median() if len(near) else p.area_km2.max()
    R.append(dict(rid=r.rid, name=r.name, heights="space" if space else "gauge", n=len(p), top=top, safe=-3 <= top <= .7, our_cap=r.cap, official_gross=r.gross, official_live=r.live, measured=c and c["live_mcm"], lo=c and c["live_p05_mcm"], hi=c and c["live_p95_mcm"], seen=c and c["measured_share"], area_top=a, box=a * (r.full - r.low)))
d = pd.DataFrame(R); d["meas_vs_off"] = d.measured.astype(float) / d.official_live; print(d.round(2).to_string(index=False)); d.to_csv("D:/ris-tools/new_levels_measure.csv", index=False)
