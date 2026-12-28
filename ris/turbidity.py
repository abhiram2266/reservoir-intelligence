"""Muddy-water indicator: NDTI = (Red - Green) / (Red + Green) over visible water.

NDTI rises with suspended sediment, but it is NOT a calibrated sediment concentration (algae, depth,
haze and the sensor all affect it). Shown as an indicator only, mainly to see whether heavy rain is
followed by muddier water at the river inlets.
"""
from __future__ import annotations

from datetime import date

import ee
import numpy as np
import pandas as pd

from . import gee
from .catalog import Reservoir
from .water import collection, daily_mosaics, geo_for, water_bands

TURB_SENSORS = {"L8": 2013, "L9": 2021, "S2": 2017}
INLET_RADIUS_M = 3000
MIN_PIXELS = 20


def _zones(res: Reservoir, inlets: list[dict]) -> ee.FeatureCollection:
    geo = geo_for(res)
    feats = [ee.Feature(geo.region, {"zone": "whole reservoir"})]
    for i, inl in enumerate(inlets, 1):
        g = ee.Geometry.Point(inl["lon"], inl["lat"]).buffer(INLET_RADIUS_M + 2500).intersection(geo.region, 30)
        feats.append(ee.Feature(g, {"zone": f"inlet {i}"}))
    return ee.FeatureCollection(feats)


def ndti_series(res: Reservoir, inlets: list[dict], start_year: int = 2013) -> pd.DataFrame:
    gee.init()
    geo = geo_for(res)
    zones = _zones(res, inlets)
    end_year = date.today().year

    def chunk(args):
        sensor, year = args
        col = daily_mosaics(collection(sensor, geo, f"{year}-01-01", f"{year + 1}-01-01"))

        def per_img(im):
            wb = water_bands(im, geo)
            ndti = im.normalizedDifference(["red", "green"]).rename("ndti").updateMask(wb.select("water"))
            red = ndti.reduceRegions(zones, ee.Reducer.median().combine(ee.Reducer.count(), "", True), geo.scale)
            return red.map(lambda f: f.set("date", im.get("date"), "sensor", sensor).setGeometry(None))
        return col.map(per_img).flatten()

    jobs = [(s, y) for s, y0 in TURB_SENSORS.items() for y in range(max(start_year, y0), end_year + 1)]
    rows = []
    for fc in gee.getinfo_parallel(chunk, jobs, workers=3):
        rows += [f["properties"] for f in fc["features"]]
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["date", "sensor", "zone", "ndti", "pixels"])
    df = df.rename(columns={"median": "ndti", "count": "pixels"})
    df = df[df.pixels >= MIN_PIXELS].dropna(subset=["ndti"])
    df["date"] = pd.to_datetime(df["date"])
    return df[["date", "sensor", "zone", "ndti", "pixels"]].sort_values(["zone", "date"]).reset_index(drop=True)


def pair_events(ndti: pd.DataFrame, events: pd.DataFrame, zone: str,
                after_days: int = 20, before_days: int = 60) -> pd.DataFrame:
    """For each heavy-rain event: muddiness before (median of 60 days) vs. highest within 20 days after."""
    z = ndti[ndti.zone == zone].set_index("date").sort_index()
    rows = []
    for _, ev in events.iterrows():
        d = ev.date
        before = z.loc[d - pd.Timedelta(days=before_days): d - pd.Timedelta(days=1), "ndti"]
        after = z.loc[d: d + pd.Timedelta(days=after_days), "ndti"]
        if len(before) < 2 or len(after) < 1:
            continue
        rows.append({"event_date": d, "rain_3day_mm": ev.rain_3day_mm, "ndti_before": float(before.median()),
                     "ndti_after_max": float(after.max()), "first_obs_after_days": int((after.index[0] - d).days),
                     "rise": float(after.max() - before.median())})
    return pd.DataFrame(rows)


def event_summary(pairs: pd.DataFrame, ndti: pd.DataFrame, zone: str) -> dict:
    if pairs.empty:
        return {"events_with_images": 0}
    z = ndti[ndti.zone == zone].ndti
    typical_swing = float(np.median(np.abs(np.diff(z.to_numpy())))) if len(z) > 3 else None
    return {"events_with_images": int(len(pairs)), "median_rise": float(pairs.rise.median()),
            "share_with_rise": float((pairs.rise > 0).mean()), "typical_change_between_images": typical_swing}


def ndti_layer(res: Reservoir, sensor: str, day: str) -> str:
    geo = geo_for(res)
    d0 = ee.Date(day)
    im = daily_mosaics(collection(sensor, geo, day, d0.advance(1, "day").format("YYYY-MM-dd"))).first()
    wb = water_bands(im, geo)
    nd = im.normalizedDifference(["red", "green"]).updateMask(wb.select("water")).clip(geo.region)
    return gee.tile_url(nd, {"min": -0.3, "max": 0.2, "palette": ["08306b", "2171b5", "6baed6", "c7a26b", "8c510a"]})
