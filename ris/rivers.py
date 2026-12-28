"""The rivers that feed a reservoir: name and line from OpenStreetMap, one per river inlet.

For each inlet (where a river enters the lake, ris.catchment.inlets) the named river within INLET_RADIUS_M is
looked up, then that river's line inside the catchment is fetched, clipped to the catchment and simplified.
Cached in data/results/<rid>/rivers.json. No key; one or two small Overpass requests per inlet.
"""
from __future__ import annotations

import time
from collections import Counter

import requests

from . import store
from .config import USER_AGENT

OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]       # public mirrors, tried in turn
INLET_RADIUS_M = 3000
MAX_REACH_DEG = 1.5          # draw at most ~150 km of river upstream of the lake
SIMPLIFY_DEG = 0.002


def _q(query: str, tries: int = 6) -> dict:
    for k in range(tries):
        url = OVERPASS[k % len(OVERPASS)]
        try:
            r = requests.post(url, data={"data": query}, headers={"User-Agent": USER_AGENT}, timeout=180)
            if r.status_code == 200:
                return r.json()
        except (requests.RequestException, ValueError):
            pass
        time.sleep(5 * (k + 1))
    raise RuntimeError("Overpass: no answer from any mirror")


def _name(tags: dict) -> str | None:
    return tags.get("name:en") or tags.get("name")


def river_at(lon: float, lat: float, expect: str | None = None) -> str | None:
    """Name of the river (or failing that, stream) passing within INLET_RADIUS_M of the point. When the dam's
    catalogue names its river (expect) and a river of that name runs within 4x the radius, that one wins:
    the main inlet often sits where a side stream also joins."""
    if isinstance(expect, str) and expect.strip():
        key = expect.split("(")[0].strip().split()[0].lower()
        j = _q(f'[out:json][timeout:60];way["waterway"="river"]["name"](around:{INLET_RADIUS_M * 4},{lat},{lon});out tags;')
        hit = Counter(_name(e.get("tags", {})) for e in j.get("elements", [])
                      if key and key[:5] in (_name(e.get("tags", {})) or "").lower())
        if hit:
            return hit.most_common(1)[0][0]
    j = _q(f'[out:json][timeout:60];way["waterway"~"^(river|stream)$"]["name"](around:{INLET_RADIUS_M},{lat},{lon});out tags;')
    names = Counter()
    for e in j.get("elements", []):
        n = _name(e.get("tags", {}))
        if n:
            names[n] += 3 if e["tags"].get("waterway") == "river" else 1
    return names.most_common(1)[0][0] if names else None


def _below_dam(dam: tuple[float, float], lake_centre: tuple[float, float], reach_deg: float = 0.3):
    """Area past the dam on the side away from the lake (within reach_deg): where the river leaves."""
    from shapely.geometry import Point, Polygon
    vx, vy = dam[0] - lake_centre[0], dam[1] - lake_centre[1]
    n = (vx * vx + vy * vy) ** 0.5 or 1.0
    vx, vy = vx / n, vy / n
    px, py = -vy, vx                                     # across the valley
    R = reach_deg
    half = Polygon([(dam[0] + px * R, dam[1] + py * R), (dam[0] + px * R + vx * R, dam[1] + py * R + vy * R),
                    (dam[0] - px * R + vx * R, dam[1] - py * R + vy * R), (dam[0] - px * R, dam[1] - py * R)])
    return half.intersection(Point(dam).buffer(R))


def river_line(name: str, lon: float, lat: float, catch_geojson: dict, below=None) -> dict | None:
    """GeoJSON (Multi)LineString of the named river inside the catchment, near the inlet."""
    from shapely.geometry import LineString, box, mapping, shape
    from shapely.ops import linemerge, unary_union
    poly = shape(catch_geojson).buffer(0)
    x0, y0, x1, y1 = poly.bounds
    x0, y0 = max(x0, lon - MAX_REACH_DEG), max(y0, lat - MAX_REACH_DEG)
    x1, y1 = min(x1, lon + MAX_REACH_DEG), min(y1, lat + MAX_REACH_DEG)
    esc = name.replace('"', '\\"')
    j = _q(f'[out:json][timeout:120];(way["waterway"~"^(river|stream)$"]["name"="{esc}"]({y0},{x0},{y1},{x1});'
           f'way["waterway"~"^(river|stream)$"]["name:en"="{esc}"]({y0},{x0},{y1},{x1}););out geom;')
    lines = [LineString([(p["lon"], p["lat"]) for p in e["geometry"]]) for e in j.get("elements", [])
             if len(e.get("geometry") or []) >= 2]
    if not lines:
        return None
    u = unary_union(lines)
    if u.geom_type == "MultiLineString":
        u = linemerge(u)
    g = u.intersection(poly.intersection(box(x0, y0, x1, y1)))
    if below is not None:
        g = g.difference(below)
    if g.is_empty:
        return None
    return mapping(g.simplify(SIMPLIFY_DEG))


def build(rid: str, refresh: bool = False) -> list[dict] | None:
    """[{name, share, upstream_km2, inlet [lon, lat], cell [lon, lat], geometry}] for the reservoir's rivers."""
    if not refresh and store.exists(rid, "rivers"):
        return store.read_json(rid, "rivers")
    info = store.read_json(rid, "inflow") or {}
    catch = (store.read_json(rid, "catchment") or {}).get("geojson")
    cells = info.get("cells") or []
    if not cells:       # no river-flow model cells: use the river inlets found on the lake edge
        cells = [{"lon": i["lon"], "lat": i["lat"], "upstream_km2": i.get("upstream_km2"),
                  "share": i.get("share_of_dam_catchment")} for i in (store.read_json(rid, "inlets") or [])]
    if not cells or not catch:
        return None
    from . import catalog
    try:
        main_river = catalog.get_reservoir(int(rid.split("-")[1])).river if rid.startswith("gdw-") else None
    except Exception:  # noqa: BLE001
        main_river = None
    below = None
    try:
        from shapely.geometry import shape
        res = catalog.get_reservoir(int(rid.split("-")[1]))
        lake = (store.read_json(rid, "water_now") or {}).get("geojson") or (res.polygon and res.polygon.__geo_interface__)
        if lake:
            cen = shape(lake).centroid
            below = _below_dam((res.lon, res.lat), (cen.x, cen.y))
    except Exception:  # noqa: BLE001
        below = None
    out = []
    for k, c in enumerate(cells, 1):
        lon, lat = c.get("inlet_lon", c["lon"]), c.get("inlet_lat", c["lat"])
        name = river_at(lon, lat, main_river if k == 1 else None)
        geom = river_line(name, lon, lat, catch, below) if name else None
        out.append({"index": k, "name": name, "share": c.get("share"), "upstream_km2": c.get("upstream_km2"),
                    "inlet": [lon, lat], "cell": [c["lon"], c["lat"]], "geometry": geom})
        time.sleep(1)
    store.write_json(rid, "rivers", out)
    return out


def labels(rv: list[dict]) -> list[str]:
    """Plain display names: a river seen at two inlets keeps its name on the bigger one and the other reads
    "Bandi (second inlet)"; an inlet with no name on the map reads "Small stream, no name on the map"."""
    order = ["second", "third", "fourth", "fifth"]
    seen: dict[str, int] = {}
    out = []
    for r in sorted(rv, key=lambda x: -(x.get("share") or 0)):
        n = r.get("name")
        if not n:
            out.append((r.get("index"), "Stream with no name on the map"))
            continue
        k = seen.get(n, 0)
        seen[n] = k + 1
        out.append((r.get("index"), n if k == 0 else f"{n} ({order[min(k, 4) - 1]} inlet)"))
    by = dict(out)
    return [by[r.get("index")] for r in rv]


def unique_names(rv: list[dict]) -> list[str]:
    """Each named river once, biggest first."""
    names = []
    for r in sorted(rv, key=lambda x: -(x.get("share") or 0)):
        if r.get("name") and r["name"] not in names:
            names.append(r["name"])
    return names
