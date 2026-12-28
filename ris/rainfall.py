"""Daily catchment rainfall (CHIRPS within 50°N-50°S, else ERA5-Land) and heavy-rain event detection."""
from __future__ import annotations

from datetime import date

import ee
import numpy as np
import pandas as pd

from . import gee
from .config import HEAVY_RAIN_PERCENTILE

CHIRPS_DAILY = "UCSB-CHG/CHIRPS/DAILY"
ERA5_DAILY = "ECMWF/ERA5_LAND/DAILY_AGGR"
RAIN_START_YEAR = 1985


def _source(lat: float) -> tuple[str, str, float, float]:
    """(collection, band, multiplier to mm, scale m)"""
    if abs(lat) < 49:
        return CHIRPS_DAILY, "precipitation", 1.0, 5566
    return ERA5_DAILY, "total_precipitation_sum", 1000.0, 11132


def daily_series(catch: ee.Geometry, lat: float, start_year: int = RAIN_START_YEAR,
                 end: str | None = None) -> tuple[pd.DataFrame, str]:
    gee.init()
    cid, band, mult, scale = _source(lat)
    end = end or date.today().isoformat()
    geom = catch.simplify(2000)

    def year_fc(y: int):
        col = ee.ImageCollection(cid).filterDate(f"{y}-01-01", min(f"{y + 1}-01-01", end)).select(band)
        return col.map(lambda im: ee.Feature(None, im.reduceRegion(
            ee.Reducer.mean(), geom, scale, maxPixels=1e10, tileScale=2)).set(
            "date", im.date().format("YYYY-MM-dd")))
    years = range(start_year, int(end[:4]) + 1)
    rows = []
    for fc in gee.getinfo_parallel(year_fc, years, workers=6):
        rows += [{"date": f["properties"]["date"], "rain_mm": f["properties"].get(band)} for f in fc["features"]]
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["date", "rain_mm"]), cid
    df["date"] = pd.to_datetime(df["date"])
    df["rain_mm"] = pd.to_numeric(df.rain_mm, errors="coerce") * mult
    return df.dropna().sort_values("date").reset_index(drop=True), cid


def heavy_rain_events(daily: pd.DataFrame, pct: float = HEAVY_RAIN_PERCENTILE, min_gap_days: int = 7) -> pd.DataFrame:
    """3-day catchment rainfall totals above the `pct` percentile of all wet 3-day totals.
    Peaks closer than `min_gap_days` are merged (the largest is kept)."""
    if daily is None or daily.empty:
        return pd.DataFrame(columns=["date", "rain_3day_mm"])
    s = daily.set_index("date")["rain_mm"].asfreq("D").fillna(0).rolling(3).sum()
    wet = s[s > 1]
    if wet.empty:
        return pd.DataFrame(columns=["date", "rain_3day_mm"])
    thr = float(np.percentile(wet, pct))
    cand = s[s >= thr].sort_values(ascending=False)
    kept: list[pd.Timestamp] = []
    for d in cand.index:
        if all(abs((d - k).days) >= min_gap_days for k in kept):
            kept.append(d)
    ev = pd.DataFrame({"date": kept, "rain_3day_mm": [float(s[d]) for d in kept]}).sort_values("date")
    ev["threshold_mm"] = thr
    return ev.reset_index(drop=True)


def monthly_totals(daily: pd.DataFrame) -> pd.DataFrame:
    if daily is None or daily.empty:
        return pd.DataFrame(columns=["month", "rain_mm"])
    m = daily.set_index("date")["rain_mm"].resample("MS").sum()
    return m.rename("rain_mm").reset_index().rename(columns={"date": "month"})


def annual_totals(daily: pd.DataFrame) -> pd.DataFrame:
    if daily is None or daily.empty:
        return pd.DataFrame(columns=["year", "rain_mm", "complete"])
    d = daily.copy()
    d["year"] = d.date.dt.year
    g = d.groupby("year").agg(rain_mm=("rain_mm", "sum"), days=("rain_mm", "size")).reset_index()
    g["complete"] = g.days >= 360
    return g.drop(columns="days")
