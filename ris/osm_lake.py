"""Turn an OpenStreetMap dam or weir (a point with no outline or capacity) into an analysable reservoir.

The lake is taken from the JRC Global Surface Water record (1984-2021): every pixel that was water in at
least OCC_MIN % of observations, grouped into connected water bodies, and the body touching the dam.
A dam is only treated as a reservoir if that body is a real impoundment, not a bare river channel:
  - area at least MIN_KM2, and
  - mean width (2 x area / perimeter) at least MIN_WIDTH_KM.
Anything smaller is reported as "no measurable reservoir" instead of producing numbers that could not be
checked. Nothing here invents capacity: storage comes later from measured levels and areas, and the trust
grade says how well each result is supported."""
from __future__ import annotations

import math
from typing import Any

import ee
from shapely.geometry import Point, shape

from ris import gee, store
from ris.catalog import Reservoir

JRC = "JRC/GSW1_4/GlobalSurfaceWater"
OCC_MIN = 10            # % of observations; keeps seasonal reservoirs, drops one-off floods
MIN_KM2 = 0.10
MIN_WIDTH_KM = 0.12
SEARCH_M = 25000
TOUCH_M = 400
RULE = "osm-lake-v2"


def _km2(g, lat: float) -> float:
    return g.area * 111.32 * 110.57 * math.cos(math.radians(lat))


def _km(g, lat: float) -> float:
    return g.length * 111.0 * (0.5 + 0.5 * math.cos(math.radians(lat)))


def open_dam(osm_id: str, lon: float, lat: float, name: str, kind: str = "dam") -> dict[str, Any]:
    """Find the lake behind an OSM dam; save reservoir.json when it is a real reservoir."""
    rid = f"osm-{osm_id}"
    old = store.read_json(rid, "osm_lake")
    if old and old.get("rule") == RULE:
        return old
    gee.init()
    pt = ee.Geometry.Point([lon, lat])
    region = pt.buffer(SEARCH_M).bounds()
    water = ee.Image(JRC).select("occurrence").gte(OCC_MIN).selfMask()
    vec = water.reduceToVectors(geometry=region, scale=30, geometryType="polygon", eightConnected=True,
                                maxPixels=1e10, bestEffort=True)
    near = vec.filterBounds(pt.buffer(TOUCH_M))
    fc = gee.getinfo_retry(near)
    polys = [shape(f["geometry"]) for f in (fc or {}).get("features", [])]
    out: dict[str, Any] = {"rid": rid, "osm_id": osm_id, "name": name, "kind": kind, "lon": lon, "lat": lat,
                           "rule": RULE, "occurrence_min_pct": OCC_MIN}
    if not polys:
        out.update(ok=False, reason="No water body touches this dam in 38 years of satellite records, "
                                    "so there is no reservoir to measure.")
        store.write_json(rid, "osm_lake", out)
        return out
    lake = max((p.buffer(0) for p in polys), key=lambda p: p.area)
    a, per = _km2(lake, lat), _km(lake.exterior if lake.geom_type == "Polygon" else lake.boundary, lat)
    width = 2 * a / per if per else 0
    out.update(area_km2=round(a, 3), mean_width_km=round(width, 3))
    if a < MIN_KM2 or width < MIN_WIDTH_KM:
        out.update(ok=False, reason=(f"The water here is a river channel or a small pond ({a * 100:.1f} hectares, about "
                                     f"{width * 1000:.0f} m wide), not a reservoir whose storage can be measured "
                                     f"reliably from space."))
        store.write_json(rid, "osm_lake", out)
        return out
    dlat, dlon = SEARCH_M / 110570, SEARCH_M / (111320 * math.cos(math.radians(lat)))
    x0, y0, x1, y1 = lake.bounds
    edge = min(x0 - (lon - dlon), (lon + dlon) - x1, y0 - (lat - dlat), (lat + dlat) - y1)
    if edge < 0.003:
        out.update(ok=False, reason=("The water here runs on past 25 km as a continuous river channel; a weir or "
                                     "barrage on a river has no lake whose storage can be measured from space."))
        store.write_json(rid, "osm_lake", out)
        return out
    if a > 2000:
        out.update(ok=False, reason="The water body is larger than the search area; it is likely part of a big "
                                    "catalogued reservoir. Open that reservoir instead.")
        store.write_json(rid, "osm_lake", out)
        return out
    lake = lake.simplify(0.0002, preserve_topology=True)
    res = Reservoir(id=rid, name=name or f"Unnamed {kind}", lon=lon, lat=lat, polygon=lake, country="India",
                    source="OpenStreetMap (ODbL) dam point; lake outline from JRC Global Surface Water",
                    attrs={"osm_id": osm_id, "kind": kind, "area_skm": round(a, 3), "cap_mcm": None,
                           "outline_rule": RULE})
    store.write_json(rid, "reservoir", res.to_dict())
    out.update(ok=True)
    store.write_json(rid, "osm_lake", out)
    return out
