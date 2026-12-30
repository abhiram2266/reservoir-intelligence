"""Water extent from Landsat 5/7/8/9 + Sentinel-2, 1985 -> today.

Method (per image date):
  1. Mask clouds/shadows (Landsat QA_PIXEL; Sentinel-2 Cloud Score+ >= 0.6).
  2. MNDWI = (Green - SWIR1) / (Green + SWIR1); water where MNDWI > 0.
  3. Work only inside the "possible water zone" = JRC max water extent (1984-2021) connected to the
     reservoir outline, below the full level + 3 m (see geo_for). Stops nearby ponds/rivers leaking in.
  4. Gap-fill cloudy/missing pixels: a hidden pixel counts as water if its long-term JRC water
     occurrence is at least the 20th percentile of occurrence among the *visible* water pixels
     on that date (the GRSAD approach of Zhao & Gao 2018). If the visible water is in its usual
     shape, this reconstructs the hidden part consistently.
  5. Keep the date only if >= 60 % of the zone was visible ("usable").
  6. ... and only if the water that is (almost) always there looks like water on that date: at least
     MIN_PERM_DETECT of the visible pixels with JRC occurrence >= PERM_OCC must pass the MNDWI test.
     Sun-glint and haze can make a whole lake bright and flat in every band (MNDWI < 0) while the
     cloud mask calls it clear; seen on Sentinel-2 at Hirakud in May (area read 30-50 % low).
"""
from __future__ import annotations

import json
import math
import pathlib
from dataclasses import dataclass
from datetime import date, timedelta

import ee
import pandas as pd

from . import gee
from .catalog import Reservoir
from .config import (GAPFILL_OCC_PERCENTILE, MIN_CLEAR_FRACTION, MNDWI_THRESHOLD,
                     REGION_BUFFER_M, START_YEAR)

JRC = "JRC/GSW1_4/GlobalSurfaceWater"
PARTS = pathlib.Path(__file__).resolve().parents[1] / "data" / "raw" / "water_parts"
S2_SR = "COPERNICUS/S2_SR_HARMONIZED"
S2_CS = "GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED"

_L57 = {"blue": "SR_B1", "green": "SR_B2", "red": "SR_B3", "nir": "SR_B4", "swir1": "SR_B5"}
_L89 = {"blue": "SR_B2", "green": "SR_B3", "red": "SR_B4", "nir": "SR_B5", "swir1": "SR_B6"}
SENSORS = {
    "L5": ("LANDSAT/LT05/C02/T1_L2", _L57, 1984, 2012),
    "L7": ("LANDSAT/LE07/C02/T1_L2", _L57, 1999, 2023),
    "L8": ("LANDSAT/LC08/C02/T1_L2", _L89, 2013, 9999),
    "L9": ("LANDSAT/LC09/C02/T1_L2", _L89, 2021, 9999),
    "S2": (S2_SR, None, 2017, 9999),
}
PERM_OCC = 98            # JRC occurrence: water in >= 98 % of observations 1984-2021
DARK_NDWI = 0.2         # dark-water test: NDWI(green, NIR) above this ...
DARK_NIR = 0.03         # ... and NIR reflectance below this
MIN_PERM_DETECT = 0.8    # share of that always-water that must be seen as water for the date to count
SATELLITE_NAMES = {"L5": "Landsat 5", "L7": "Landsat 7", "L8": "Landsat 8", "L9": "Landsat 9", "S2": "Sentinel-2"}


@dataclass
class Geo:
    """Earth Engine geometry context for one reservoir."""
    region: ee.Geometry      # bounding box of the zone
    zone: ee.Image           # 1 where water is possible, masked elsewhere
    occ: ee.Image            # JRC occurrence 0..100 (0 where never water)
    scale: float
    region_km2: float


ZONE_REACH_M = 30_000      # follow connected water up to this far beyond the outline ...
ZONE_REACH_MAX_M = 240_000  # ... or further while water is still connected at the limit (gorge reservoirs)
ZONE_FRONTIER_M = 3_000    # "still connected at the limit" = water within this distance of the limit ...
ZONE_FRONTIER_KM2 = 0.5    # ... covering at least this area
ZONE_MARGIN_M = 3.0        # ... but only over ground at most this far above the full level
ZONE_BELOW_M = 10.0        # ... and not more than this far below the minimum level (blocks the river below the dam)
DEM_ID = "COPERNICUS/DEM/GLO30_2024_1"


def _top_level(res: Reservoir, poly) -> dict:
    """Full (top) water level used to bound the zone. Best: official full reservoir level; next: highest
    observed level; last: elevation of the maximum-extent shoreline in the Copernicus DEM (+5 m, since
    the DEM tends to read a few m low there). `final` is False for the DEM fallback."""
    from . import store
    try:
        from . import links, official
        link = links.get(res.id)
        name = link["cea"] if link else official.match(res.name, [res.attrs.get("alt_name"),
                                                                 res.attrs.get("dam_name")], res.country)
        if name:
            from .levels import datum_to_msl
            o = official.series(name)
            frl, mddl = o.frl_m.dropna(), o.mddl_m.dropna()
            if len(frl):
                dz = datum_to_msl(res, o)["offset_m"]       # gauge datum -> sea level (0 for most)
                return {"top_m": float(frl.iloc[-1]) + dz, "source": "official full reservoir level", "final": True,
                        "low_m": float(mddl.iloc[-1]) + dz if len(mddl) else None, "datum_offset_m": dz}
    except Exception:  # noqa: BLE001 - fall through to the other sources
        pass
    lv = store.read_df(res.id, "levels")
    if lv is not None and "source" in lv:
        lv = lv[lv.source != "Satellite shoreline"]
        if len(lv) >= 10:
            top, source = float(lv.level_m.quantile(0.995)), "highest observed level"
            wk = store.read_df(res.id, "cwc_weekly", ["date"])      # official full level of the weekly bulletin, when higher
            if wk is not None and "frl_m" in wk and wk.frl_m.notna().any():
                full = float(wk.frl_m.dropna().median()) + ((store.read_json(res.id, "datum") or {}).get("offset_m") or 0.0)
                if full > top:
                    top, source = full, "official full level (weekly bulletin)"
            return {"top_m": top, "source": source, "final": True, "low_m": float(lv.level_m.quantile(0.005))}
    mx = ee.Image(JRC).select("max_extent").unmask(0)
    edge = mx.eq(1).And(mx.focalMin(1.5, "square", "pixels").eq(0))
    dem = ee.ImageCollection(DEM_ID).select("DEM").mosaic()
    v = gee.getinfo_retry(dem.updateMask(edge).reduceRegion(ee.Reducer.percentile([90]), gee.to_ee(poly).buffer(1000, 30),
                                                            30, maxPixels=1e9))
    top = v.get("DEM") if v.get("DEM") is not None else v.get("DEM_p90")
    h = res.attrs.get("dam_hgt_m")
    low = float(top) + 5.0 - 0.8 * float(h) if (top is not None and h and h == h) else None
    return {"top_m": float(top) + 5.0 if top is not None else None,
            "source": "maximum-extent shoreline in Copernicus DEM (+5 m)", "final": False, "low_m": low}


def _zone_cost(outline: ee.Image, top_m: float, low_m: float | None, reach_m: float) -> ee.Image:
    """Distance (m) travelled through connected water from the outline, masked beyond reach_m."""
    mx = ee.Image(JRC).select("max_extent").unmask(0)
    dem = ee.ImageCollection(DEM_ID).select("DEM").mosaic()
    ok = mx.eq(1).And(dem.lte(top_m + ZONE_MARGIN_M))
    if low_m is not None:
        ok = ok.And(dem.gte(low_m - ZONE_BELOW_M))
    passable = ok.Or(outline.eq(1))
    return ee.Image(1).updateMask(passable).cumulativeCost(outline.selfMask(), reach_m)


def _zone_image(outline: ee.Image, top_m: float | None, low_m: float | None = None,
                reach_m: float = ZONE_REACH_M) -> ee.Image:
    """Water connected to the outline over ground between low_m - ZONE_BELOW_M and top_m + ZONE_MARGIN_M.
    The lower bound stops the zone leaking past the dam: the river below a dam lies far below the
    reservoir's minimum level (e.g. Gandhi Sagar would otherwise run down into Rana Pratap Sagar)."""
    if top_m is None:
        return ee.Image(JRC).select("max_extent").unmask(0).Or(outline)
    return _zone_cost(outline, top_m, low_m, reach_m).lt(reach_m).unmask(0).Or(outline)


def _slim(shp, min_part_km2: float = 0.05, max_hole_km2: float = 0.5, tol_deg: float = 0.0003):
    """Fewer vertices for a zone sent with every request: drop specks, fill small islands (the water mask
    still decides what is water there), simplify to ~30 m."""
    from shapely.geometry import MultiPolygon, Polygon
    deg2 = 1 / (111.32 ** 2)
    parts = []
    for p in getattr(shp, "geoms", [shp]):
        if p.area < min_part_km2 * deg2:
            continue
        holes = [h for h in p.interiors if Polygon(h).area > max_hole_km2 * deg2]
        parts.append(Polygon(p.exterior, holes))
    out = MultiPolygon(parts).buffer(0) if parts else shp
    return out.simplify(tol_deg, preserve_topology=True)


CUT_RULE = "other-dams-v1"
CUT_RADIUS_DEG = 0.004        # ~400 m: wide enough to sever a barrage pond from the lake
CUT_MIN_KM2 = 2.0              # smaller severed pieces are check-dam pockets: not worth changing the zone
OWN_DAM_KEEP_KM = 3.0          # dams this close to our own are saddle dams or duplicates, never cut


def cut_at_other_dams(zone_shape, res: Reservoir):
    """Remove water held behind other dams (e.g. a barrage pond upstream that the connected-water search ran
    into): sever the zone at every other catalogued dam inside it and keep the part holding this lake.
    Those ponds stay near their own full level all year, so they would add area at low levels here.
    Returns (shape, list of cut dam names)."""
    from shapely.geometry import Point
    from shapely.ops import unary_union
    from . import catalog
    cat = catalog.load_catalog()
    own = Point(res.lon, res.lat)
    x0, y0, x1, y1 = zone_shape.bounds
    near = cat[(cat.lon.between(x0, x1)) & (cat.lat.between(y0, y1))]
    gid = int(str(res.id).split("-")[-1]) if str(res.id).startswith("gdw-") else None
    cuts, names = [], []
    for r in near.itertuples():
        if gid is not None and int(r.gdw_id) == gid:
            continue
        p = Point(r.lon, r.lat)
        if p.distance(own) * 111.0 < OWN_DAM_KEEP_KM or zone_shape.distance(p) > 0.002:
            continue
        cuts.append(p.buffer(CUT_RADIUS_DEG)); names.append(str(r.display_name).split(" - ")[0])
    extra = pathlib.Path(__file__).resolve().parents[1] / "data" / "official" / "missing_dams.csv"      # dams too new for the catalogue
    for r in (pd.read_csv(extra).itertuples() if extra.exists() else ()):
        p = Point(r.lon, r.lat)
        if p.distance(own) * 111.0 >= OWN_DAM_KEEP_KM and zone_shape.distance(p) <= 0.002:
            cuts.append(p.buffer(CUT_RADIUS_DEG)); names.append(r.name)
    if not cuts:
        return zone_shape, []
    cut = zone_shape.difference(unary_union(cuts))
    parts = list(getattr(cut, "geoms", [cut]))
    ref = res.polygon if res.polygon is not None else own.buffer(0.01)
    keep = max(parts, key=lambda q: (q.intersection(ref).area, -q.distance(own)))
    # put back the bits of the cut disks that touch the kept part (the dam face itself)
    out = unary_union([keep] + [c.intersection(zone_shape) for c in cuts if c.intersects(keep)])
    out = max(getattr(out, "geoms", [out]), key=lambda q: q.intersection(ref).area) if out.geom_type != "Polygon" else out
    dropped = zone_shape.area - out.area
    if dropped < CUT_MIN_KM2 / 111.0 ** 2:      # only small check-dam pockets: keep the zone as it was
        return zone_shape, []
    return out, names


def zone_info(res: Reservoir, poly) -> dict:  # noqa: C901
    """Top level, bounding box and area of the possible-water zone; cached in data/results/<id>/zone.json
    (the DEM fallback is recomputed once observed levels exist)."""
    from . import store
    gee.init()
    cached = store.read_json(res.id, "zone")
    dz_now = (store.read_json(res.id, "datum") or {}).get("offset_m", 0.0)
    current = (cached and cached.get("geojson") and cached.get("below_m") == ZONE_BELOW_M
               and cached.get("reach_rule") == "adaptive"
               # a newly measured gauge datum moves the full level on the DEM: rebuild the zone
               and abs(cached.get("datum_offset_m", 0.0) - dz_now) < 0.5)
    if current and cached.get("final", True):
        return _apply_cut(res, cached)
    info = _top_level(res, poly)
    if current and not info["final"]:
        return _apply_cut(res, cached)
    from shapely.geometry import shape
    from shapely.ops import unary_union
    # Grow in ZONE_REACH_M steps: each step follows connected water up to ZONE_REACH_M from the zone so far.
    # Most reservoirs stop after one step; long gorge reservoirs (Sardar Sarovar backs up >150 km) take
    # several. One long cumulativeCost is too big for Earth Engine, so the steps are chained via polygons.
    seed, steps, frontier = poly, 0, 0.0
    while True:
        steps += 1
        outline_ee = gee.to_ee(seed)
        outline = ee.Image(0).paint(outline_ee, 1)
        big = outline_ee.buffer(ZONE_REACH_M if info["top_m"] is not None else REGION_BUFFER_M, maxError=30)
        z = _zone_image(outline, info["top_m"], info.get("low_m")).clip(big).selfMask()
        ll = ee.Image.pixelLonLat().updateMask(z)
        bands = [ll, ee.Image.pixelArea().divide(1e6).updateMask(z).rename("km2")]
        if info["top_m"] is not None:
            cost = _zone_cost(outline, info["top_m"], info.get("low_m"), ZONE_REACH_M)
            edge = cost.gte(ZONE_REACH_M - ZONE_FRONTIER_M).And(cost.lt(ZONE_REACH_M))
            bands.append(ee.Image.pixelArea().divide(1e6).updateMask(edge).rename("frontier_km2"))
        st = gee.getinfo_retry(ee.Image.cat(bands).reduceRegion(
            ee.Reducer.minMax().combine(ee.Reducer.sum(), sharedInputs=True), big, 60, maxPixels=1e10,
            tileScale=4))
        frontier = st.get("frontier_km2_sum") or 0.0
        pad = 0.01
        bbox = [st["longitude_min"] - pad, st["latitude_min"] - pad, st["longitude_max"] + pad,
                st["latitude_max"] + pad]
        # Save the zone as polygons: rebuilding it (cumulativeCost) inside every image request is slow
        # enough to hit Earth Engine's capacity limits.
        vec = z.toByte().reduceToVectors(geometry=ee.Geometry.Rectangle(bbox), scale=30, maxPixels=1e10,
                                         geometryType="polygon", eightConnected=True, tileScale=4)
        zone_shape = _slim(unary_union([shape(f["geometry"]) for f in gee.getinfo_retry(vec)["features"]])
                           .buffer(0))
        if frontier < ZONE_FRONTIER_KM2 or steps * ZONE_REACH_M >= ZONE_REACH_MAX_M:
            break
        seed = zone_shape
    info.update(bbox=bbox, zone_km2=round(st["km2_sum"], 1), margin_m=ZONE_MARGIN_M,
                reach_m=steps * ZONE_REACH_M, reach_rule="adaptive", frontier_km2=round(frontier, 2),
                below_m=ZONE_BELOW_M, datum_offset_m=dz_now)
    info["geojson"] = zone_shape.__geo_interface__
    store.write_json(res.id, "zone", info)
    return add_extra(res, _apply_cut(res, info))


def add_extra(res: Reservoir, info: dict) -> dict:
    """Join lake water seen by Sentinel-2 beyond the JRC 1984-2021 maximum (zone_extra.json, scripts/extend_zone.py): some
    lakes filled higher after 2021 than ever before (Vani Vilasa Sagar: a third of the full lake was outside)."""
    from . import store
    extra = store.read_json(res.id, "zone_extra")
    if not extra or not extra.get("geojson") or not info.get("geojson"):
        return info
    from shapely.geometry import shape
    from shapely.ops import unary_union
    g = shape(info["geojson"]).buffer(0)
    out = unary_union([g, shape(extra["geojson"]).buffer(0.0003)]).buffer(0)      # ~30 m overlap closes the seam
    out = out.simplify(3 / 111320, preserve_topology=True)        # drops the rounded pixel corners (3 m, area < 0.15 %): 50,000 points made every request crawl
    info["zone_km2"] = round(info["zone_km2"] * out.area / g.area, 1)
    info["geojson"], info["extra_km2"] = out.__geo_interface__, extra.get("km2")
    b = out.bounds
    info["bbox"] = [b[0] - 0.01, b[1] - 0.01, b[2] + 0.01, b[3] + 0.01]
    store.write_json(res.id, "zone", info)
    return info


def _apply_cut(res: Reservoir, info: dict) -> dict:
    """Cut a saved zone at other dams once (no Earth Engine needed); records what was cut."""
    if info.get("cut_rule") == CUT_RULE or not info.get("geojson"):
        return info
    from shapely.geometry import shape
    from . import store
    g = shape(info["geojson"])
    out, names = cut_at_other_dams(g, res)
    if names:
        info["zone_km2_uncut"] = info.get("zone_km2")
        info["zone_km2"] = round(info["zone_km2"] * out.area / g.area, 1)
        info["geojson"] = out.__geo_interface__
        b = out.bounds
        info["bbox"] = [b[0] - 0.01, b[1] - 0.01, b[2] + 0.01, b[3] + 0.01]
    info["cut_dams"], info["cut_rule"] = names, CUT_RULE
    store.write_json(res.id, "zone", info)
    return info


def geo_for(res: Reservoir) -> Geo:
    """Possible-water zone: JRC maximum water extent *connected* to the outline (up to ZONE_REACH_M away),
    over ground no higher than the full level + ZONE_MARGIN_M, plus the outline itself. Catalogue outlines
    are often drawn at a lower level (e.g. Hirakud: 499 km2 outline, ~700 km2 at full level), so a fixed
    1 km buffer misses upstream arms; the level cap stops the zone running up river channels and the
    connection rule keeps neighbouring ponds out."""
    gee.init()
    from shapely.geometry import Point, box
    poly = res.polygon if res.polygon is not None else Point(res.lon, res.lat).buffer(0.02)
    info = zone_info(res, poly)
    area = box(*info["bbox"]).union(poly.buffer(0.005))
    region = gee.to_ee(area.envelope)
    from shapely.geometry import shape
    zpoly = shape(info["geojson"]).union(poly)
    zone = ee.Image(0).paint(gee.to_ee(zpoly), 1).clip(region).selfMask().rename("zone")
    # JRC stores each pixel's occurrence inside its *mask* (fractional mask). Left alone, every sum that
    # touches it is silently down-weighted, so force a plain 0/1 mask.
    occ = ee.Image(JRC).select("occurrence").unmask(0).mask(ee.Image(1)).rename("occurrence")
    region_km2 = max(gee.area_km2(poly) * 1.3 + 5, float(info.get("zone_km2") or 0) * 1.1)
    return Geo(region=region, zone=zone, occ=occ, scale=gee.analysis_scale(region_km2), region_km2=region_km2)


# ------------------------------------------------------------------------------- image prep
def _prep_landsat(img: ee.Image, bands: dict[str, str]) -> ee.Image:
    qa = img.select("QA_PIXEL")
    bad = (qa.bitwiseAnd(1 << 1).neq(0)          # dilated cloud
           .Or(qa.bitwiseAnd(1 << 2).neq(0))     # cirrus (L8/9)
           .Or(qa.bitwiseAnd(1 << 3).neq(0))     # cloud
           .Or(qa.bitwiseAnd(1 << 4).neq(0))     # cloud shadow
           .Or(qa.bitwiseAnd(1 << 5).neq(0))     # snow
           .Or(img.select("QA_RADSAT").neq(0)))  # saturated
    sr = img.select(list(bands.values()), list(bands.keys())).multiply(0.0000275).add(-0.2)
    has_data = qa.bitwiseAnd(1).eq(0)
    return (sr.addBands(bad.Not().rename("clear")).updateMask(has_data)
            .copyProperties(img, ["system:time_start"]))


def _prep_s2(img: ee.Image) -> ee.Image:
    sr = img.select(["B2", "B3", "B4", "B8", "B11"], ["blue", "green", "red", "nir", "swir1"]).divide(10000)
    clear = img.select("cs_cdf").gte(0.6).rename("clear")
    return sr.addBands(clear).copyProperties(img, ["system:time_start"])


def collection(sensor: str, geo: Geo, start: str, end: str) -> ee.ImageCollection:
    cid, bands, _, _ = SENSORS[sensor]
    if sensor == "S2":
        col = (ee.ImageCollection(S2_SR).filterBounds(geo.region).filterDate(start, end)
               .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 90))
               .linkCollection(ee.ImageCollection(S2_CS), ["cs_cdf"]))
        return col.map(_prep_s2)
    col = (ee.ImageCollection(cid).filterBounds(geo.region).filterDate(start, end)
           .filter(ee.Filter.lt("CLOUD_COVER", 90)))
    return col.map(lambda im: _prep_landsat(im, bands))


def daily_mosaics(col: ee.ImageCollection) -> ee.ImageCollection:
    """One image per calendar day (scenes from the same pass are stitched together)."""
    days = col.aggregate_array("system:time_start").map(lambda t: ee.Date(t).format("YYYY-MM-dd")).distinct()

    def mk(d):
        d0 = ee.Date.parse("YYYY-MM-dd", d)
        return (col.filterDate(d0, d0.advance(1, "day")).mosaic()
                .set("system:time_start", d0.millis(), "date", d))
    return ee.ImageCollection(days.map(mk))


# Water test. Scored against the dam gauges on 28 reservoirs by scripts/water_benchmark.py (area must
# rise with the gauge level; scatter around that curve is detection error). Choices:
#   "current"     MNDWI > 0, or near-black clear water (NDWI > 0.2 and NIR < 0.03)
#   "either0"     MNDWI > 0 or NDWI > 0
#   "otsu_m_dark" MNDWI above the image's own Otsu threshold, or near-black clear water
WATER_TEST = "otsu_m_dark"
OTSU_RING_M = 1000           # Otsu histogram over the possible-water zone plus this much land around it
OTSU_LIMIT = 0.3             # the image's own threshold is kept within +-0.3 of zero


def otsu_threshold(hist: ee.Dictionary) -> ee.Number:
    """Threshold that best splits a two-class histogram (Otsu 1979): max between-class variance."""
    counts = ee.Array(ee.Dictionary(hist).get("histogram"))
    means = ee.Array(ee.Dictionary(hist).get("bucketMeans"))
    size = means.length().get([0])
    total = counts.reduce(ee.Reducer.sum(), [0]).get([0])
    mean = counts.multiply(means).reduce(ee.Reducer.sum(), [0]).get([0]).divide(total)

    def bss(i):
        a = counts.slice(0, 0, i)
        an = a.reduce(ee.Reducer.sum(), [0]).get([0])
        am = a.multiply(means.slice(0, 0, i)).reduce(ee.Reducer.sum(), [0]).get([0]).divide(an.max(1e-9))
        bn = total.subtract(an)
        bm = total.multiply(mean).subtract(an.multiply(am)).divide(bn.max(1e-9))
        return ee.Algorithms.If(an.gt(0).And(bn.gt(0)),
                                an.multiply(am.subtract(mean).pow(2)).add(bn.multiply(bm.subtract(mean).pow(2))), 0)
    v = ee.List.sequence(1, size).map(bss)
    return ee.Number(means.toList().get(v.indexOf(v.reduce(ee.Reducer.max()))))


def water_test(img: ee.Image, geo: Geo, test: str | None = None) -> ee.Image:
    """0/1 water (unmasked) by the chosen test, before the visibility mask."""
    test = test or WATER_TEST
    mndwi = img.normalizedDifference(["green", "swir1"]).rename("m")
    ndwi = img.normalizedDifference(["green", "nir"]).rename("n")
    # Clear, deep water in a narrow arm is near-black in NIR, but Sentinel-2's 20 m SWIR mixes in the bright
    # banks and pulls MNDWI just below zero (Nagarjuna Sagar, 8 Dec 2026: NIR 0.005, NDWI 0.3-1, MNDWI -0.1).
    # Shadows and dark soil are not this black in NIR with green above it.
    dark = ndwi.gt(DARK_NDWI).And(img.select("nir").lt(DARK_NIR)).unmask(0)
    if test == "either0":
        return mndwi.gt(0).unmask(0).Or(ndwi.gt(0).unmask(0))
    if test == "otsu_m_dark":
        ring = geo.zone.unmask(0).focal_max(OTSU_RING_M, "circle", "meters")
        h = mndwi.updateMask(ring).reduceRegion(ee.Reducer.histogram(255, 0.01), geo.region, geo.scale * 2,
                                                maxPixels=1e10, tileScale=4).get("m")
        t = ee.Number(ee.Algorithms.If(h, otsu_threshold(h), MNDWI_THRESHOLD)).max(-OTSU_LIMIT).min(OTSU_LIMIT)
        return mndwi.gt(t).unmask(0).Or(dark)
    return mndwi.gt(MNDWI_THRESHOLD).unmask(0).Or(dark)


def water_bands(img: ee.Image, geo: Geo) -> ee.Image:
    """Bands: water (0/1, unfilled), valid (0/1 visible), filled (0/1 gap-filled water), zone."""
    z = geo.zone.unmask(0)
    valid = img.select("clear").unmask(0).eq(1).And(z)
    water = water_test(img, geo).And(valid)
    thr = (geo.occ.updateMask(water)
           .reduceRegion(ee.Reducer.percentile([GAPFILL_OCC_PERCENTILE]), geo.region, geo.scale,
                         maxPixels=1e10, tileScale=2).get("occurrence"))
    thr = ee.Number(ee.Algorithms.If(thr, thr, 101))
    filled = water.Or(valid.Not().And(z).And(geo.occ.gte(thr).And(geo.occ.gt(0))))
    perm = valid.And(geo.occ.gte(PERM_OCC))
    return (ee.Image.cat([water, valid, filled, z, perm, perm.And(water)])
            .rename(["water", "valid", "filled", "zone", "perm", "perm_water"])
            .set("threshold_occ", thr))


def _stats(img: ee.Image, geo: Geo, sensor: str) -> ee.Feature:
    wb = water_bands(img, geo)
    sums = (wb.multiply(ee.Image.pixelArea().divide(1e6))
            .reduceRegion(ee.Reducer.sum(), geo.region, geo.scale, maxPixels=1e10, tileScale=2))
    return ee.Feature(None, sums).set({"date": img.get("date"), "sensor": sensor,
                                       "threshold_occ": wb.get("threshold_occ")})


def _period(sensor: str, geo: Geo, start: str, end: str) -> ee.FeatureCollection:
    return daily_mosaics(collection(sensor, geo, start, end)).map(lambda im: _stats(im, geo, sensor))


def _year_chunk(args: tuple[str, int, Geo]) -> ee.FeatureCollection:
    sensor, year, geo = args
    return _period(sensor, geo, f"{year}-01-01", f"{year + 1}-01-01")


def split_fetch(fetch, start: date, end: date, limit: dict) -> list[dict]:
    """Rows for [start, end). Earth Engine stops any request after ~5 minutes; asking again for the same period can never
    work on a very large lake (Sardar Sarovar: ~20 s per image), so a period that times out is halved and the shorter
    length is remembered in `limit` for the periods that follow. Same images, same measurement, same rows."""
    days = (end - start).days
    if days > limit["days"]:
        mid = start + timedelta(days=days // 2)
        return split_fetch(fetch, start, mid, limit) + split_fetch(fetch, mid, end, limit)
    try:
        return fetch(start, end)
    except (ee.EEException, TimeoutError) as e:
        if days <= 2 or "timed out" not in str(e).lower():
            raise
        limit["days"] = min(limit["days"], (days + 1) // 2)
    return split_fetch(fetch, start, end, limit)


def area_timeseries(res: Reservoir, start_year: int = START_YEAR, end_year: int | None = None,
                    progress=None) -> pd.DataFrame:
    """Water area for every image date. Columns: date, sensor, area_km2 (gap-filled),
    area_visible_km2, clear_frac, usable. Finished periods are kept on disk until the whole series is done, so a run
    that is cut off (network, power) carries on where it stopped."""
    import hashlib
    import shutil
    from concurrent.futures import ThreadPoolExecutor
    from . import store
    geo = geo_for(res)
    today = date.today()
    end_year = end_year or today.year
    jobs = [(s, y) for s, (_, _, y0, y1) in SENSORS.items()
            for y in range(max(start_year, y0), min(end_year, y1) + 1)]
    zone = json.dumps((store.read_json(res.id, "zone") or {}).get("geojson"), sort_keys=True)
    parts = PARTS / f"{res.id}-{hashlib.md5((zone + WATER_TEST + str(geo.scale)).encode()).hexdigest()[:10]}"
    parts.mkdir(parents=True, exist_ok=True)
    limit, done = {"days": 366}, [0]

    def one(job: tuple[str, int]) -> list[dict]:
        sensor, year = job

        def fetch(a: date, b: date) -> list[dict]:
            f = parts / f"{sensor}_{a}_{b}.json"
            if f.exists():
                return json.loads(f.read_text(encoding="utf8"))
            fc = gee.getinfo_retry(_period(sensor, geo, a.isoformat(), b.isoformat()), split_timeouts=True)
            got = [x["properties"] for x in fc["features"]]
            if b <= today - timedelta(days=30):           # newer periods can still gain images
                tmp = f.with_suffix(".tmp")
                tmp.write_text(json.dumps(got), encoding="utf8")
                tmp.replace(f)
            return got
        old = sorted((int((date.fromisoformat(p.stem.split("_")[-1]) - date.fromisoformat(p.stem.split("_")[-2])).days)
                      for p in parts.glob("*.json")), reverse=True)
        if old and limit["days"] == 366:
            limit["days"] = max(old[0], 2)                 # start from the longest period that worked before
        rows = split_fetch(fetch, date(year, 1, 1), date(year + 1, 1, 1), limit)
        done[0] += 1
        if progress:
            progress(done[0] / len(jobs), f"satellite images: {done[0]}/{len(jobs)} sensor-years")
        return rows
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = [r for chunk in pool.map(one, jobs) for r in chunk]
    shutil.rmtree(parts, ignore_errors=True)
    return _frame(rows)


def area_since(res: Reservoir, start: str, end: str | None = None) -> pd.DataFrame:
    """Water area for every image from ``start`` (YYYY-MM-DD) on: the cheap update for new images."""
    geo = geo_for(res)
    end = end or (date.today() + timedelta(days=1)).isoformat()
    y0 = int(start[:4])
    sensors = [s for s, (_, _, a, b) in SENSORS.items() if a <= date.today().year and b >= y0]

    def one(sensor: str) -> ee.FeatureCollection:
        return daily_mosaics(collection(sensor, geo, start, end)).map(lambda im: _stats(im, geo, sensor))
    rows: list[dict] = []
    for fc in gee.getinfo_parallel(one, sensors, workers=3):
        rows += [f["properties"] for f in fc["features"]]
    return _frame(rows)


def image_dates(res: Reservoir, start: str, end: str | None = None) -> list[tuple[str, str]]:
    """(day, sensor) of every scene over the reservoir from ``start`` on. Metadata only: no pixels read."""
    geo = geo_for(res)
    end = end or (date.today() + timedelta(days=1)).isoformat()
    out: dict = {}
    for s, (cid, _, a, b) in SENSORS.items():
        if b < date.today().year:
            continue
        col = ee.ImageCollection(S2_SR if s == "S2" else cid).filterBounds(geo.region).filterDate(start, end)
        col = col.filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE" if s == "S2" else "CLOUD_COVER", 90))
        out[s] = col.aggregate_array("system:time_start").map(lambda t: ee.Date(t).format("YYYY-MM-dd")).distinct()
    got = ee.Dictionary(out).getInfo()
    return sorted({(d, s) for s, days in got.items() for d in days})


def _frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "sensor": pd.Series(dtype="object"),
                             "area_km2": pd.Series(dtype="float64"), "area_visible_km2": pd.Series(dtype="float64"),
                             "clear_frac": pd.Series(dtype="float64"), "usable": pd.Series(dtype="bool")})
    df["date"] = pd.to_datetime(df["date"])
    df["clear_frac"] = (df["valid"] / df["zone"]).clip(0, 1)
    out = pd.DataFrame({
        "date": df["date"], "sensor": df["sensor"],
        "area_km2": df["filled"].round(3), "area_visible_km2": df["water"].round(3),
        "clear_frac": df["clear_frac"].round(3), "zone_km2": df["zone"].round(3),
        "threshold_occ": df["threshold_occ"],
        "perm_detect": (df["perm_water"] / df["perm"].where(df["perm"] > 0.5)).round(3),
    })
    out["usable"] = (out.clear_frac >= MIN_CLEAR_FRACTION) & ~(out.perm_detect < MIN_PERM_DETECT)
    return out.sort_values(["date", "sensor"]).reset_index(drop=True)


def clean_series(ts: pd.DataFrame) -> pd.DataFrame:
    """Usable dates only; one value per day (prefer Sentinel-2/Landsat 8-9, then highest clear fraction);
    drop extreme outliers (>4 robust SDs from a 90-day rolling median)."""
    d = ts[ts.usable].copy()
    if d.empty:
        return d
    d["date"] = pd.to_datetime(d["date"])
    pref = {"S2": 0, "L9": 1, "L8": 1, "L5": 2, "L7": 3}
    d["pref"] = d.sensor.map(pref)
    d = d.sort_values(["date", "pref", "clear_frac"], ascending=[True, True, False]).drop_duplicates("date")
    s = d.set_index("date")["area_km2"]
    med = s.rolling("90D", center=True, min_periods=3).median()
    mad = (s - med).abs().rolling("90D", center=True, min_periods=3).median()
    spread = (1.4826 * mad).clip(lower=0.01 * med.abs())   # floor: 1 % of area, so steady series still work
    z = (s - med).abs() / spread
    d["outlier"] = (z > 4).fillna(False).to_numpy()
    return d[~d.outlier].drop(columns=["pref"]).reset_index(drop=True)


OUTLINE_MIN_CLEAR = 0.97     # an image used for a shoreline map must be almost cloud-free ...
OUTLINE_MIN_SEEN = 0.97      # ... with almost all of its water seen directly (not filled in under cloud/haze)
OUTLINE_JUMP = 0.03          # ... and agree with its neighbouring images within 3 % (+0.3 % per day apart)
OUTLINE_JUMP_PER_DAY = 0.003


def outline_ok(clean: pd.DataFrame) -> pd.Series:
    """Images good enough to draw a shoreline from. Thin haze is not always caught by the cloud mask, but it
    hides water from the water test: the area then drops suddenly (a lake cannot lose 10 % in 3 days) and
    much of it is gap-filled. Such images stay in the area record but are not used for outline maps."""
    if clean.empty:
        return pd.Series(dtype=bool)
    d = clean.sort_values("date")
    a, t = d.area_km2.to_numpy(float), d.date.to_numpy()
    seen = (d.get("area_visible_km2", d.area_km2) / d.area_km2.where(d.area_km2 > 0)).fillna(0).to_numpy()
    ok = (d.clear_frac.to_numpy() >= OUTLINE_MIN_CLEAR) & (seen >= OUTLINE_MIN_SEEN)
    for i in range(len(d)):
        nb = [j for j in list(range(max(0, i - 3), i)) + list(range(i + 1, min(len(d), i + 4)))]
        if len(nb) < 2:
            continue
        m = float(pd.Series(a[nb]).median())
        days = float(pd.Series([abs((t[j] - t[i]) / pd.Timedelta(days=1)) for j in nb]).median())
        if m > 0 and abs(a[i] - m) / m > OUTLINE_JUMP + OUTLINE_JUMP_PER_DAY * days:
            ok[i] = False
    return pd.Series(ok, index=d.index).reindex(clean.index)


def yearly_lowest(clean: pd.DataFrame) -> pd.DataFrame:
    """Lowest-water date of each year = best day to see the exposed reservoir bed."""
    if clean.empty:
        return clean
    idx = clean.groupby(clean.date.dt.year)["area_km2"].idxmin()
    out = clean.loc[idx, ["date", "sensor", "area_km2", "clear_frac"]].copy()
    out.insert(0, "year", out.date.dt.year)
    return out.reset_index(drop=True)


# ------------------------------------------------------------------------------- map layers
def image_for_date(res: Reservoir, sensor: str, day: str) -> ee.Image:
    geo = geo_for(res)
    d0 = ee.Date(day)
    return daily_mosaics(collection(sensor, geo, day, d0.advance(1, "day").format("YYYY-MM-dd"))).first()


def layers_for_date(res: Reservoir, sensor: str, day: str) -> dict[str, str]:
    """Tile URLs: true-colour image and detected water (gap-filled) for one date."""
    geo = geo_for(res)
    img = image_for_date(res, sensor, day)
    rgb = gee.tile_url(img.clip(geo.region.buffer(3000)),
                       {"bands": ["red", "green", "blue"], "min": 0, "max": 0.25, "gamma": 1.2})
    wb = water_bands(img, geo)
    water = gee.tile_url(wb.select("filled").selfMask().clip(geo.region), {"palette": ["1f78ff"]})
    return {"rgb": rgb, "water": water}


PHOTO_MAX_PX = 2048


def day_photo(res: Reservoir, sensor: str, day: str) -> dict:
    """True-colour photo of one day saved as one PNG (data/results/<rid>/photos/<day>_<sensor>.png), read
    from Planetary Computer (ris.pc). One image made once: live map tiles can fail one by one and leave dark
    squares on the map. Pixels the satellite did not record stay transparent. Returns {"corners", ...}."""
    from . import pc, store
    from .scene import _zone_shape
    folder = store.folder(res.id) / "photos"
    folder.mkdir(exist_ok=True)
    png, meta = folder / f"{day}_{sensor}.png", folder / f"{day}_{sensor}.json"
    if png.exists() and meta.exists():
        return {**json.loads(meta.read_text()), "path": str(png)}
    z = _zone_shape(res).buffer(0.03)
    info = pc.photo_png(sensor, list(z.bounds), day, png)
    info.update(date=day, sensor=sensor)
    meta.write_text(json.dumps(info))
    return {**info, "path": str(png)}


def occurrence_layer(res: Reservoir) -> str:
    geo = geo_for(res)
    return gee.tile_url(geo.occ.updateMask(geo.occ.gt(0)).clip(geo.region),
                        {"min": 0, "max": 100, "palette": ["fff5eb", "fdae6b", "6baed6", "2171b5", "08306b"]})
