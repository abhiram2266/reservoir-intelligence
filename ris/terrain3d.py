"""3D model of a reservoir basin, served as map tiles straight from Earth Engine (nothing downloaded).

Surface
* Drawdown zone (sometimes wet, sometimes dry): bed elevation measured from satellite images and water
  levels (bedmap.era_bed: a pixel wet in f % of images lies at the level exceeded f % of the time).
* Always-wet part: NOT measured. Drawn flat at the lowest level seen, and coloured grey.
* Outside the reservoir: Copernicus GLO-30 DEM (TanDEM-X, 2011-2015).

Tiles
* Elevation is packed into RGB ("terrain-RGB": h = -10000 + (R*65536 + G*256 + B) * 0.1) so that a
  deck.gl TerrainLayer can turn it into a 3D mesh in the browser.
* Texture: a cloud-free Sentinel-2 picture for land, bed coloured by elevation inside the reservoir.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import ee
import pandas as pd

from . import gee
from .bedmap import F_MAX, F_MIN, era_bed_unmasked
from .catalog import Reservoir
from .water import S2_CS, S2_SR, geo_for

DEM = "COPERNICUS/DEM/GLO30_2024_1"
VIEW_BUFFER_M = 3000
# Sequential bed ramp (low = dark, high = light) and the "not measured" grey
BED_PALETTE = ["0b3d5c", "185f7a", "2f8291", "5ea3a0", "9cc3a8", "d8dcb0"]
UNMEASURED = "b4b4b4"


@dataclass
class Model3D:
    elevation_url: str
    texture_url: str
    bounds: tuple[float, float, float, float]   # lon/lat box of the view
    z_low: float                                  # lowest level seen (bottom of measured bed)
    z_high: float                                 # highest level seen
    measured: bool                                # False = no levels, DEM only


def _encode_terrain_rgb(h: ee.Image) -> ee.Image:
    v = h.add(10000).multiply(10).round()
    r = v.divide(65536).floor()
    g = v.divide(256).floor().mod(256)
    b = v.mod(256)
    return ee.Image.cat([r, g, b]).rename(["r", "g", "b"]).visualize(bands=["r", "g", "b"], min=0, max=255)


def _sentinel_rgb(region: ee.Geometry) -> ee.Image:
    end = date.today()
    col = (ee.ImageCollection(S2_SR).filterBounds(region).filterDate(str(end - timedelta(days=365)), str(end))
           .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 60))
           .linkCollection(ee.ImageCollection(S2_CS), ["cs_cdf"])
           .map(lambda im: im.updateMask(im.select("cs_cdf").gte(0.6))))
    return col.select(["B4", "B3", "B2"]).median().visualize(min=0, max=2800, gamma=1.15)


def build(res: Reservoir, pairs: pd.DataFrame | None) -> Model3D:
    gee.init()
    geo = geo_for(res)
    poly = res.polygon
    minx, miny, maxx, maxy = poly.bounds if poly is not None else (res.lon - .05, res.lat - .05, res.lon + .05, res.lat + .05)
    dx, dy = VIEW_BUFFER_M / 111_320, VIEW_BUFFER_M / 110_540
    bounds = (minx - dx, miny - dy, maxx + dx, maxy + dy)
    view = ee.Geometry.Rectangle(list(bounds))
    dem = ee.ImageCollection(DEM).select("DEM").mosaic().unmask(0)   # whole DEM: no gaps at tile edges
    land = _sentinel_rgb(view)
    zone = geo.zone.unmask(0).eq(1)

    if pairs is None or len(pairs) < 12:
        elev = dem
        tex = land
        z_low = z_high = float("nan")
        measured = False
    else:
        # robust range: single noisy level readings must not set the floor of the model
        z_low, z_high = (float(v) for v in pairs.level_m.quantile([0.02, 0.98]))
        bed = era_bed_unmasked(geo, pairs)
        f = bed.select("f").unmask(1)
        z = bed.select("z").focalMedian(1.5, "circle", "pixels")
        deep = zone.And(f.gte(F_MAX))
        draw = zone.And(f.gt(F_MIN)).And(f.lt(F_MAX))
        elev = dem.where(draw, z.max(z_low)).where(deep, ee.Image(z_low))
        bed_vis = z.updateMask(draw).visualize(min=z_low, max=z_high, palette=BED_PALETTE)
        deep_vis = ee.Image(1).updateMask(deep).visualize(palette=[UNMEASURED])
        tex = land.blend(bed_vis).blend(deep_vis).clip(view)
        measured = True

    # elevation is not clipped (a clipped edge would read as -10 km cliffs); the view limits the extent
    # PNG is essential: Earth Engine sends opaque tiles as JPEG by default, and JPEG noise in the
    # packed RGB turns into kilometre-high spikes.
    png = ee.data.getMapId({"image": _encode_terrain_rgb(elev), "format": "png"})
    return Model3D(elevation_url=png["tile_fetcher"].url_format,
                   texture_url=gee.tile_url(tex, {}), bounds=bounds, z_low=z_low, z_high=z_high,
                   measured=measured)
