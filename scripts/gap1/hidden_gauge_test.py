"""Usable capacity with the gauge hidden: SWOT heights minus the national gap. Rule: docs/paper/gap1_results.md. No survey used."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import levels, satsilt, storage, store  # noqa: E402
z = pd.read_csv("D:/ris-tools/zero_gap.csv"); z = z[z.gap.abs() < 6].reset_index(drop=True); R = []; skip = {}
def no(w): skip[w] = skip.get(w, 0) + 1
for i, r in z.iterrows():
    full, low = satsilt.levels(r.rid); p = store.read_df(r.rid, "pairs", ["date"]); w = store.read_df(r.rid, "water", ["date"]); s = store.read_df(r.rid, "swot_levels", ["date"])
    if not full or low is None or not low < full: no("no official levels"); continue
    t = storage.live_capacity(p[p.date.dt.year >= p.date.dt.year.max() - 9], low, full, n_boot=2)
    if not t: no("not measurable with gauge"); continue
    gap = np.median(np.delete(z.gap.values, i)); s = s[["date", "level_m"]].dropna().sort_values("date").assign(source="SWOT"); s["level_m"] -= gap
    q = levels.pair_with_areas(w, s); h = storage.live_capacity(q, low, full, n_boot=2) if q is not None and len(q) else None
    if not h: no("SWOT covers too little of the range"); continue
    top = s.level_m.quantile(.99) - full
    R.append(dict(rid=r.rid, name=r["name"], n=len(q), H=full - low, gauge=t["live_mcm"], swot=h["live_mcm"], share=h["measured_share"], top=top, safe=-3 <= top <= .7, gap_left=r.gap - gap, miss=(h["live_mcm"] / t["live_mcm"] - 1) * 100))
d = pd.DataFrame(R); d.to_csv("D:/ris-tools/hidden_gauge.csv", index=False); print("left out:", skip)
for n, g in (("all", d), ("with check", d[d.safe])): a = g.miss.abs(); print(n, len(g), "median miss", round(a.median(), 1), "90th", round(a.quantile(.9), 1), "bias", round(g.miss.median(), 1))
print(d.sort_values("miss", key=abs, ascending=False).head(14).round(2).to_string(index=False))
