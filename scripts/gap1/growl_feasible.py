"""How usable are GROWL's (CC-BY 4.0, figshare 31225405) monthly-mean CWC levels for a then / now comparison? No survey, no silt figure.
Day level from monthly means: piecewise line through month middles, corrected so each month's mean is kept. Checked on daily gauges."""
import sys, zipfile, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import store  # noqa: E402
G = Path("D:/ris-tools/growl"); Z = zipfile.ZipFile(G / "ts.zip")
M = pd.read_csv(G / "GROWL_Metadata.csv", low_memory=False); M = M[(M.Source == "CWC")]


def series(i):
    d = pd.read_csv(Z.open(f"{i}.csv"), encoding="utf-8-sig"); d["date"] = pd.to_datetime(d.Date); return d[(d.Flag_Level == 0) & d.Level_Raw.notna()]


def daily(m):
    """m: monthly means indexed by month start -> daily series that keeps each mean; gaps over 1 month stay empty."""
    m = m[~m.index.duplicated()].asfreq("MS"); k = m.copy(); days = pd.date_range(m.index[0], m.index[-1] + pd.offsets.MonthEnd(0))
    for _ in range(6):
        s = pd.Series(np.interp(days, k.index + pd.Timedelta(days=14.5), k.interpolate().values), days)
        k = k + (m - s.groupby(s.index.to_period("M").to_timestamp()).mean())
    ok = m.notna(); ok = ok & ok.shift(1, fill_value=False) & ok.shift(-1, fill_value=False)
    return s[ok.reindex(days.to_period("M").to_timestamp()).values]


if __name__ == "__main__":
    E, R = [], []
    for rid in store.processed_ids():
        if not rid.startswith("gdw-"): continue
        lv = store.read_df(rid, "levels", ["date"])
        j = store.read_json(rid, "reservoir"); km = np.hypot((M.Latitude - j["lat"]) * 111, (M.Longitude - j["lon"]) * 105)
        q = M.loc[km[km < 12].sort_values().index]
        if lv is not None and len(lv):
            g = lv[~lv.source.astype(str).str.contains("SWOT|DAHITI|Terrain|laser", case=False)].copy(); g["date"] = g.date.dt.normalize(); g = g.groupby("date").level_m.mean()
        else: g = pd.Series(dtype=float)
        if len(g) > 700:                                                  # the interpolation error, on our own daily gauges
            mm = g.groupby(g.index.to_period("M").to_timestamp()).agg(["mean", "size"]); mm = mm[mm["size"] >= 25]["mean"]
            if len(mm) > 12:
                s = daily(mm); e = (s - g).dropna(); mon = e.index.month
                E.append(dict(rid=rid, dry=e[(mon >= 10) | (mon <= 5)].abs().median(), dry90=e[(mon >= 10) | (mon <= 5)].abs().quantile(.9), wet=e[(mon > 5) & (mon < 10)].abs().median(), rng=g.quantile(.98) - g.quantile(.02)))
        w = store.read_df(rid, "water", ["date"])
        for _, r in q.iterrows():
            try: d = series(r.RES_ID)
            except KeyError: continue
            if len(d) < 24: continue
            step = d.date.diff().dt.days.median(); s = daily(d.set_index("date").Level_Raw) if step > 20 else d.set_index("date").Level_Raw
            o = pd.concat([s.rename("a"), g.rename("b")], axis=1).dropna(); a = w[w.usable.astype(bool)] if w is not None else None
            n = [0, 0] if a is None else [int(a.date.dt.normalize().isin(s.index[(s.index.year >= y0) & (s.index.year <= y1)]).sum()) for y0, y1 in ((1980, 2007), (2017, 2026))]
            R.append(dict(rid=rid, name=j["name"][:20], station=str(r.Name)[:24], id=r.RES_ID, km=round(km[r.name], 1), first=d.date.min().year, step=step, n_common=len(o), gap=(o.a - o.b).median(), spread=(o.a - o.b).sub((o.a - o.b).median()).abs().median(), old_pairs=n[0], new_pairs=n[1], surveyed=bool(((store.read_json(rid, "validation_survey") or {}).get("survey") or {}).get("gross"))))
    e, r = pd.DataFrame(E), pd.DataFrame(R); e.to_csv("D:/ris-tools/growl/interp.csv", index=False); r.to_csv("D:/ris-tools/growl/match.csv", index=False)
    print(len(e), "daily gauges; day level from monthly means, median miss m: dry season", round(e.dry.median(), 2), "(90th", round(e.dry90.median(), 2), ") monsoon", round(e.wet.median(), 2), "; as share of range, dry", round((e.dry / e.rng).median() * 100, 2), "%")
    b = r[(r.old_pairs >= 12)]; print(r.rid.nunique(), "dams with a station;", b.rid.nunique(), "with 12+ usable areas up to 2007")
    print(b.sort_values("old_pairs", ascending=False).round(2).to_string(index=False))
