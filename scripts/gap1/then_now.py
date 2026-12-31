"""Usable volume then (up to 2007) and now (2017 on) between the same two levels, from lake areas and official gauge levels. No survey read."""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
from ris import store  # noqa: E402
from growl_feasible import daily, series  # noqa: E402
RNG = np.random.default_rng(0); OUT = Path("D:/ris-tools/growl")


def pairs(rid, i, step):
    d = series(i).set_index("date").Level_Raw; s = daily(d) if step > 20 else d
    if step > 20: s = s[(s.index.month >= 10) | (s.index.month <= 5)]
    w = store.read_df(rid, "water", ["date"]); w = w[w.usable.astype(bool)].assign(day=lambda x: x.date.dt.normalize())
    p = w.merge(s.rename("level").rename_axis("day").reset_index(), on="day"); return p[["day", "sensor", "area_km2", "level"]]


def curve(p, a, b, n=8):
    """Monotone area at bin middles between a and b: binned medians, gaps filled, never falling with level."""
    e = np.linspace(a, b, n + 1); m = (e[1:] + e[:-1]) / 2; k = np.clip(np.digitize(p.level, e) - 1, -1, n); v = []
    for q in range(n):
        x = p[(p.level >= e[q]) & (p.level <= e[q + 1])]
        if len(x) >= 3 and x.level.max() - x.level.min() > (b - a) / n * .3:
            c = np.polyfit(x.level, x.area_km2, 1); r = x.area_km2 - c[0] * x.level; v.append(np.median(r) + c[0] * m[q] if c[0] > 0 else x.area_km2.median())
        else: v.append(x.area_km2.median() if len(x) else np.nan)
    v = np.array(v); ok = ~np.isnan(v)
    return m, (np.maximum.accumulate(np.interp(m, m[ok], v[ok])) if ok.sum() >= 5 else None)


def vol(p, a, b):
    _, v = curve(p, a, b); return None if v is None else v.mean() * (b - a)


def ratio(x, y, a, b):
    u, v = vol(x, a, b), vol(y, a, b); return np.nan if not u or not v else v / u - 1


if __name__ == "__main__":
    m = pd.read_csv(OUT / "match.csv"); m = m[(m.old_pairs >= 12) & (m.gap.abs() < .3)].sort_values("km").drop_duplicates("rid"); R = []
    for r in m.itertuples():
        p = pairs(r.rid, r.id, r.step); y = p.day.dt.year; o, n = p[y <= 2007], p[y >= 2017]
        if len(o) < 12 or len(n) < 12: continue
        a, b = max(o.level.quantile(.03), n.level.quantile(.03)), min(o.level.quantile(.97), n.level.quantile(.97)); full = p.level.quantile(.99) - p.level.quantile(.01)
        if (b - a) < .4 * full: R.append(dict(rid=r.rid, name=r.name, n_old=len(o), n_new=len(n), share=(b - a) / full)); continue
        bs = [ratio(o.sample(frac=1, replace=True, random_state=int(RNG.integers(1e9))), n.sample(frac=1, replace=True, random_state=int(RNG.integers(1e9))), a, b) for _ in range(60)]
        q = p[(y >= 2013) & (y <= 2023)]; l7 = q[q.sensor.str.contains("7|5")]; l8 = q[~q.sensor.str.contains("7|5")]; sg = np.nan
        if len(l7) >= 10 and len(l8) >= 10:
            a2, b2 = max(l7.level.quantile(.03), l8.level.quantile(.03)), min(l7.level.quantile(.97), l8.level.quantile(.97)); sg = ratio(l7, l8, a2, b2) if b2 > a2 else np.nan
        yrs = n.day.dt.year.mean() - o.day.dt.year.mean()
        R.append(dict(rid=r.rid, name=r.name, n_old=len(o), n_new=len(n), share=(b - a) / full, years=yrs, change=ratio(o, n, a, b) * 100, noise=np.nanstd(bs) * 100, n_l7=len(l7), sensor=sg * 100, vol_old=vol(o, a, b)))
    d = pd.DataFrame(R); d["per_year"] = d.change / d.years; d.to_csv(OUT / "then_now.csv", index=False); print(d.round(2).to_string(index=False))
    g = d.dropna(subset=["change"]); print(len(g), "dams; median change", round(g.change.median(), 1), "% ; median noise", round(g.noise.median(), 1), "% ; lost volume at", (g.change < 0).sum(), "; loss over 2x noise at", (g.change < -2 * g.noise).sum(), "; sensor effect median", round(g.sensor.median(), 2), "% spread", round((g.sensor - g.sensor.median()).abs().median(), 2), "on", g.sensor.notna().sum())
    print(p.sensor.value_counts().to_dict())
