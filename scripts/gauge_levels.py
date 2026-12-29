"""Real gauge levels from India's National Water Data Portal (nwdp.nwic.gov.in, open licence) for dams that had none.

    python scripts/gauge_levels.py <folder with the portal's CSV files>

Writes data/results/<rid>/levels_uploaded.csv, which ris.levels.collect() already reads. Readings only: the capacity columns
in the Karnataka file are NOT used (they may come from sonar surveys). Units are mixed in the Karnataka file (feet, then metres
from 2024), so each reading is taken as feet only where the metre reading would be impossible for that dam."""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ris import store  # noqa: E402

KA = "karnataka_man_reservoir_data.csv"
JH = "reservior_water_level_manual_daily_west_bengal-surface_water_bengal-sw_jh_1970_2025.csv"
# rid: (file, station, lowest and highest possible level in metres)
DAMS = {"gdw-1925": (KA, "Kadra Dam", 20, 36), "gdw-1798": (JH, "Maithon Dam", 125, 153)}


def read(folder: Path, file: str, station: str, lo: float, hi: float) -> pd.DataFrame:
    d = pd.read_csv(folder / file, low_memory=False)
    d.columns = [" ".join(c.split()) for c in d.columns]
    if file == KA:
        d = d[d["Reservoir Name"] == station]; when, v = d["Monitoring Date"], d["Reservoir Level (ft)"]
    else:
        d = d[d["Station"] == station]; when, v = d["Data Acquisition Time"], d["Manual Daily Reservoir water level (m)"]
    v = pd.to_numeric(v.astype(str).str.replace(",", ""), errors="coerce")
    m = v.where(v.between(lo, hi), (v * .3048).where((v * .3048).between(lo, hi)))
    o = pd.DataFrame({"date": pd.to_datetime(when, dayfirst=True, errors="coerce").dt.normalize(), "level_m": m.round(3)}).dropna()
    o = o.groupby("date", as_index=False).level_m.median()
    o = o[(o.level_m - o.level_m.rolling(7, center=True, min_periods=3).median()).abs().fillna(0) < 3]      # typing slips
    return o.assign(level_unc_m=0.01, source="Government gauge (NWDP)")


if __name__ == "__main__":
    for rid, (f, st, lo, hi) in DAMS.items():
        o = read(Path(sys.argv[1]), f, st, lo, hi); store.write_df(rid, "levels_uploaded", o)
        print(rid, st, len(o), "readings", o.date.min().date(), "to", o.date.max().date(), "levels", o.level_m.min(), "-", o.level_m.max())
