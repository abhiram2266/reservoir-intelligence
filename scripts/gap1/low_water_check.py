"""Near-empty dates whose lake area is far too large for the level (wet ground read as water). Survey-free. For every dam with
levels: dates in the lowest 30 % of the level range whose area beats the median area of the dates 0-10 % of the range HIGHER
by 25 %+ and by 5 %+ of the full lake; then usable capacity with and without them. usage: low_water_check.py <out.csv>"""
import glob, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import satsilt, storage, store  # noqa: E402
rows = []
for f in glob.glob(str(ROOT / "data/results/gdw-*/pairs.csv")):
    rid = Path(f).parent.name; p = store.read_df(rid, "pairs", ["date"])
    if p is None or len(p) < 15: continue
    lo, hi = p.level_m.quantile(.005), p.level_m.quantile(.995); H = hi - lo; big = p.area_km2.quantile(.98)
    if H < 1 or big <= 0: continue
    bad = []
    for i, r in p[p.level_m < lo + .3 * H].iterrows():
        q = p[(p.level_m >= r.level_m) & (p.level_m <= r.level_m + .1 * H) & (p.index != i)].area_km2
        if len(q) >= 5 and r.area_km2 > 1.25 * q.median() and r.area_km2 - q.median() > .05 * big: bad.append(i)
    if not bad: continue
    full, low = satsilt.levels(rid); a = b = None
    if full and low is not None and low < full:
        y = p.date.dt.year >= p.date.dt.year.max() - 9
        a, b = (storage.live_capacity(x, low, full, n_boot=2) for x in (p[y], p[y].drop([i for i in bad if y[i]])))
    rows.append(dict(rid=rid, n=len(p), bad=len(bad), sensors=dict(p.loc[bad, "sensor"].value_counts()) if "sensor" in p else "", live=a and a["live_mcm"], live_clean=b and b["live_mcm"]))
d = pd.DataFrame(rows); d["change_pct"] = (d.live_clean.astype(float) / d.live.astype(float) - 1) * 100; d.to_csv(sys.argv[1], index=False)
print(len(d), "dams,", d.bad.sum(), "dates; usable capacity change median |%|", d.change_pct.abs().median().round(3), "measurable", d.change_pct.notna().sum())
print(d.sort_values("change_pct", key=abs, ascending=False).head(12).round(2).to_string(index=False)); print(d.sort_values("bad", ascending=False).head(8).to_string(index=False))
