"""Soil erosion in the catchment (RUSLE) and a rough expected storage loss from it.

A = R x K x LS x C x P   (tonnes per hectare per year)
  R  rainfall erosivity from mean annual rainfall (Renard & Freimund 1994), CHIRPS 1991-2020
  K  soil erodibility from SoilGrids-type sand/clay/organic carbon (OpenLandMap), EPIC formula (Williams 1995)
  LS slope length-steepness (Moore & Burch 1986) from MERIT DEM + MERIT Hydro flow accumulation
  C  cover factor from ESA WorldCover 2021 classes (literature values)
  P  support practice = 1 (unknown everywhere)
Then: sediment reaching the reservoir = gross erosion x delivery ratio (Vanoni 1975, area-based);
trapped share from the Brune curve; tonnes -> m³ with a dry bulk density range of 1.0-1.4 t/m³.
These are MODELLED, order-of-magnitude numbers; the satellite capacity loss is the better evidence.
"""
from __future__ import annotations

import math

import ee

from . import gee

CHIRPS_PENTAD = "UCSB-CHG/CHIRPS/PENTAD"
ERA5_MONTHLY = "ECMWF/ERA5_LAND/MONTHLY_AGGR"
SAND = "OpenLandMap/SOL/SOL_SAND-WFRACTION_USDA-3A1A1A_M/v02"
CLAY = "OpenLandMap/SOL/SOL_CLAY-WFRACTION_USDA-3A1A1A_M/v02"
ORGC = "OpenLandMap/SOL/SOL_ORGANIC-CARBON_USDA-6A1C_M/v02"
MERIT_DEM = "MERIT/DEM/v1_0_3"
MERIT_HYDRO = "MERIT/Hydro/v1_0_1"
WORLDCOVER = "ESA/WorldCover/v200"

# ESA WorldCover class -> RUSLE C factor (typical literature values)
C_FACTOR = {10: 0.01, 20: 0.05, 30: 0.05, 40: 0.25, 50: 0.01, 60: 0.35, 70: 0.0, 80: 0.0,
            90: 0.0, 95: 0.01, 100: 0.03}
BULK_DENSITY_T_M3 = (1.0, 1.2, 1.4)


def mean_annual_rain(geom: ee.Geometry, lat: float) -> ee.Image:
    if abs(lat) < 49:
        col = ee.ImageCollection(CHIRPS_PENTAD).filterDate("1991-01-01", "2021-01-01")
        return col.sum().divide(30).rename("P")
    col = ee.ImageCollection(ERA5_MONTHLY).filterDate("1991-01-01", "2021-01-01").select("total_precipitation_sum")
    return col.sum().divide(30).multiply(1000).rename("P")


def r_factor(P: ee.Image) -> ee.Image:
    low = P.pow(1.61).multiply(0.0483)
    high = P.pow(2).multiply(0.004105).subtract(P.multiply(1.219)).add(587.8)
    return low.where(P.gt(850), high).rename("R")


def k_factor() -> ee.Image:
    san = ee.Image(SAND).select("b0")
    cla = ee.Image(CLAY).select("b0")
    sil = ee.Image(100).subtract(san).subtract(cla).max(0)
    c = ee.Image(ORGC).select("b0").multiply(0.5)  # units of 5 g/kg -> percent = x*5/10
    sn1 = ee.Image(1).subtract(san.divide(100))
    f_csand = san.multiply(-0.256).multiply(ee.Image(1).subtract(sil.divide(100))).exp().multiply(0.3).add(0.2)
    f_clsi = sil.divide(cla.add(sil).max(1e-3)).pow(0.3)
    f_orgc = ee.Image(1).subtract(c.multiply(0.25).divide(c.add(c.multiply(-2.95).add(3.72).exp())))
    f_hisand = ee.Image(1).subtract(sn1.multiply(0.7).divide(sn1.add(sn1.multiply(22.9).subtract(5.51).exp())))
    return f_csand.multiply(f_clsi).multiply(f_orgc).multiply(f_hisand).multiply(0.1317).rename("K")


def ls_factor() -> ee.Image:
    dem = ee.Image(MERIT_DEM).select("dem")
    slope = ee.Terrain.slope(dem).multiply(math.pi / 180)
    upa = ee.Image(MERIT_HYDRO).select("upa")             # km²
    sca = upa.multiply(1e6).divide(90).min(300)          # specific catchment area, capped (hillslope only)
    return (sca.divide(22.13).pow(0.4).multiply(slope.sin().divide(0.0896).pow(1.3))).rename("LS")


def c_factor() -> ee.Image:
    lc = ee.ImageCollection(WORLDCOVER).first().select("Map")
    return lc.remap(list(C_FACTOR), list(C_FACTOR.values()), 0.1).rename("C")


def rusle(geom: ee.Geometry, lat: float) -> ee.Image:
    P = mean_annual_rain(geom, lat)
    A = r_factor(P).multiply(k_factor()).multiply(ls_factor()).multiply(c_factor())
    water = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("max_extent").unmask(0)
    return A.updateMask(water.Not()).clip(geom).rename("A")


def delivery_ratio(area_km2: float) -> float:
    """Vanoni (1975): SDR = 0.42 * A^-0.125 with A in square miles."""
    return min(1.0, 0.42 * (area_km2 / 2.58999) ** -0.125)


def brune_trap_efficiency(capacity_mcm: float | None, inflow_mcm_per_year: float | None) -> float | None:
    """Brune median curve (Dendy 1974 fit): TE% = 100 * 0.97^(0.19^log10(C/I))."""
    if not capacity_mcm or not inflow_mcm_per_year:
        return None
    ci = capacity_mcm / inflow_mcm_per_year
    return 0.97 ** (0.19 ** math.log10(ci))


def compute(catch: ee.Geometry, lat: float, catch_km2: float, subs: ee.FeatureCollection,
            capacity_mcm: float | None, mean_flow_ls: float | None) -> tuple[dict, list[dict]]:
    scale = 100 if catch_km2 < 15000 else (250 if catch_km2 < 150000 else 500)
    A = rusle(catch, lat)
    tonnes = A.multiply(ee.Image.pixelArea().divide(1e4)).rename("t")   # t/ha/yr x ha = t/yr
    kw = dict(maxPixels=1e12, tileScale=8, bestEffort=True)
    gross_t = tonnes.reduceRegion(ee.Reducer.sum(), catch, scale, **kw).getInfo().get("t") or 0.0
    mean_a = A.reduceRegion(ee.Reducer.mean(), catch, scale, **kw).getInfo().get("A")
    sub_tot = tonnes.reduceRegions(subs, ee.Reducer.sum(), scale, tileScale=8).getInfo()
    sub_mean = A.reduceRegions(subs, ee.Reducer.mean(), scale, tileScale=8).getInfo()
    mean_by_id = {f["properties"]["HYBAS_ID"]: f["properties"].get("mean") for f in sub_mean["features"]}
    sub_rows = []
    for f in sub_tot["features"]:
        p = f["properties"]
        sub_rows.append({"hybas_id": int(p["HYBAS_ID"]), "area_km2": p.get("SUB_AREA"),
                         "mean_t_ha_yr": mean_by_id.get(p["HYBAS_ID"]), "total_t_yr": p.get("sum"),
                         "geometry": f["geometry"]})
    sub_rows.sort(key=lambda r: r["total_t_yr"] or 0, reverse=True)
    for i, r in enumerate(sub_rows, 1):
        r["rank"] = i
        r["share_pct"] = 100 * (r["total_t_yr"] or 0) / gross_t if gross_t else None
    sdr = delivery_ratio(catch_km2)
    inflow = mean_flow_ls * 1e-3 * 31_557_600 / 1e6 if mean_flow_ls else None
    te = brune_trap_efficiency(capacity_mcm, inflow)
    yield_t = gross_t * sdr
    trapped = yield_t * (te if te is not None else 0.95)
    summary = {
        "mean_soil_loss_t_ha_yr": mean_a, "gross_erosion_t_yr": gross_t,
        "delivery_ratio": sdr, "sediment_yield_t_yr": yield_t,
        "mean_inflow_mcm_yr": inflow, "trap_efficiency": te,
        "trapped_t_yr": trapped,
        "storage_loss_mcm_yr": {"low": trapped / BULK_DENSITY_T_M3[2] / 1e6,
                                "mid": trapped / BULK_DENSITY_T_M3[1] / 1e6,
                                "high": trapped / BULK_DENSITY_T_M3[0] / 1e6},
        "scale_m": scale,
        "note": "Ignores sediment trapped by upstream dams, so it is an upper-bound style estimate.",
    }
    return summary, sub_rows


def layer(catch: ee.Geometry, lat: float) -> str:
    return gee.tile_url(rusle(catch, lat), {"min": 0, "max": 40,
                                            "palette": ["1a9850", "91cf60", "d9ef8b", "fee08b", "fc8d59", "d73027"]})
