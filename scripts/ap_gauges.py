"""Daily state gauge readings (Andhra Pradesh public dashboard, scripts/ap_levels.py) for app dams with a thin level record.
A station is used only if it agrees with the levels the app already has (SWOT, CWC, DAHITI) after one constant shift: spread
(median absolute) below 0.5 m over 5+ common days, AND if it follows the measured lake area at least as well as they do (rank match no more
than 0.01 lower, since 2020): several state gauges are worse than the satellites (Kanigiri 0.37 against 0.81). Terrain-only dams have nothing to check against and are left alone.
Readings only, no capacity figures. usage: ap_gauges.py [write]"""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ris import levels, store  # noqa: E402
A = "D:/ris-tools/ap_levels/"
DAMS = {7663: "MYLAVARAM(PENNAR) RESERVOIR", 26113: "CUM BUM TANK", 1918: "GAJULADINNE PROJECT", 1905: "YERRAKALVA RESERVOIR", 1909: "BUGGAVAGU", 1928: "Somasila Reservoir", 21959: "YELERU RESERVOIR",
        26037: "CHITRAVATI BALANCING RESERVOIR", 26557: "MADDUVALASA PROJECT", 7657: "Donkarayi Reservoir", 7660: "VELOGODU BALANCING RESERVOIR", 7664: "KANIGIRI RESERVOIR", 7665: "BHAIRAVANITHIPPA PROJECT",
        7666: "KANDALERU RESERVOIR", 7667: "SARVEPALLI RESERVOIR", 10346: "NELLORE TANK"}


def clean(q, frl):
    q = q[q.level_m.between(frl - 60, frl + 2)].sort_values("date")[["date", "level_m"]]
    for _ in range(2): q = q[(q.level_m - q.level_m.rolling(9, center=True, min_periods=3).median()).abs().fillna(0) < 1.5]      # typing slips
    run = q.level_m.ne(q.level_m.shift()).cumsum(); n = run.map(run.value_counts()); first = ~run.duplicated()
    return q[(n < 45) | first]                      # a figure repeated for 45+ days is a gauge nobody read


if __name__ == "__main__":
    r = pd.read_csv(A + "reservoirs.csv").set_index("name"); lv = pd.read_csv(A + "levels.csv", parse_dates=["date"])
    for g, n in DAMS.items():
        rid = f"gdw-{g}"; q = clean(lv[lv.uuid == r.uuid[n]], float(r.frl[n])); own = store.read_df(rid, "levels", ["date"]); own = own[~own.source.str.startswith(("Terrain", "ICESat", "State gauge"))]
        j = q.merge(own.groupby("date", as_index=False).level_m.median(), on="date", suffixes=("", "_own")); d = j.level_m_own - j.level_m; mad = (d - d.median()).abs().median() if len(d) else None
        w = store.read_df(rid, "water", ["date"]); p0, p1 = [levels.pair_with_areas(w, x[x.date >= "2020-04-01"]) for x in (own, q.assign(level_unc_m=.01, source="gauge"))]
        m0, m1 = [x.level_m.corr(x.area_km2, method="spearman") if len(x) > 5 else float("nan") for x in (p0, p1)]; ok = len(j) >= 5 and mad < .5 and m1 >= m0 - .01
        print(f"{rid:10} {n[:28]:28} {len(q):5d} readings {q.date.min():%Y-%m} to {q.date.max():%Y-%m}  level {q.level_m.min():.2f}-{q.level_m.max():.2f} (full {r.frl[n]})  common {len(j)}  shift {d.median() if len(d) else float('nan'):.2f}  spread {mad if mad is not None else float('nan'):.2f}  area match {m0:.2f} -> {m1:.2f}  {'USE' if ok else 'leave out'}")
        if ok and "write" in sys.argv: store.write_df(rid, "levels_uploaded", q.assign(level_unc_m=.01, source="State gauge (Andhra Pradesh)"))
