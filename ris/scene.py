"""Data for the 3D scenes: reservoir overview, sediment hotspots, and the bed through time.

Overview layers (cached as JSON in the results folder):
  * dam wall      - OpenStreetMap lines tagged waterway=dam / man_made=dam near the dam point (Overpass API);
  * water now     - the water spread on the most recent clear satellite image, as a polygon;
  * catchment, river inlets and upstream dams come from the pipeline's catchment step (ris.catchment).

Sediment model (Modelled - drawn from measured totals, not a survey of the bed):
  * HOW MUCH: storage lost since the dam was built, from the CWC survey (loss / years since built, the
    long-term average rate); without a survey, the catchment area x the median sediment yield of all CWC
    surveys in India (about 5.7 ha-m per 100 km2 a year);
  * WHERE: our survey-free placement (ris/siltplace.py). Up and down: the share of silt below the lowest usable
    level comes from the CWC survey (gross minus live loss) or the Gap 1 dead-zone model. Across the lake: a model
    trained on 71 lakes' laser-measured bed rise (ICESat-2 minus SRTM 2000) using water occurrence, depth and the
    distances to the river inlets and the dam. The thickness grid is scaled so its volume equals the storage loss;
  * WHEN: linear in time at the survey rate (the common planning assumption; trap efficiency is taken
    as constant). Bed of any year = today's bed + (thickness then - thickness now).
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

from . import store
from .catalog import Reservoir

OVERPASS = "https://overpass-api.de/api/interpreter"
DAM_SEARCH_M = 5000
USER_AGENT = "reservoir-intelligence/0.1 (research tool)"

# Area-reduction design curves: relative sediment area a = C p^m1 (1-p)^m2, p = relative height above the
# original deepest point (0 = bottom, 1 = full level). USBR Erosion and Sedimentation Manual, table 9.4.
EAR_TYPES = {"I": (5.074, 1.85, 0.36, "lake"), "II": (2.487, 0.57, 0.41, "flood plain - foothill"),
             "III": (16.967, 1.15, 2.32, "hill"), "IV": (1.486, -0.25, 1.34, "gorge")}
INLET_WEIGHT = 1.0          # up to 2x more deposit right at an inlet, fading with distance
FUTURE_END = 2100


# ------------------------------------------------------------------------------------- overview
def _line_len_m(coords: list[list[float]]) -> float:
    out = 0.0
    for (x0, y0), (x1, y1) in zip(coords, coords[1:]):
        out += math.hypot((x1 - x0) * 111_320 * math.cos(math.radians(y0)), (y1 - y0) * 110_540)
    return out


WALL_NEAR_M = 300


def wall_on_lake(res: Reservoir, feats: list) -> list:
    """Only the dam lines that touch this lake: within WALL_NEAR_M of the full-level water zone (or, without a zone,
    today's water or the catalogue outline). Other small dams and bunds within the search radius are dropped, so
    the map never draws a wall kilometres away from the lake."""
    from shapely.geometry import shape
    z = ((store.read_json(res.id, "zone") or {}).get("geojson") or (store.read_json(res.id, "water_now") or {}).get("geojson")
         or (res.polygon.__geo_interface__ if res.polygon is not None else None))
    if not z or not feats:
        return feats
    lake = shape(z).buffer(0)
    k = 111_320 * math.cos(math.radians(res.lat))
    return [f for f in feats if shape(f["geometry"]).distance(lake) * k <= WALL_NEAR_M]


def dam_wall(res: Reservoir, refresh: bool = False) -> dict:
    """OpenStreetMap dam lines near the dam point: {"geojson": FeatureCollection | None, "source"}."""
    cached = store.read_json(res.id, "dam_wall")
    if cached is not None and not refresh:
        return cached
    import requests
    q = (f'[out:json][timeout:60];(way["waterway"="dam"](around:{DAM_SEARCH_M},{res.lat},{res.lon});'
         f'way["man_made"="dam"](around:{DAM_SEARCH_M},{res.lat},{res.lon}););out geom;')
    try:
        r = requests.post(OVERPASS, data={"data": q}, headers={"User-Agent": USER_AGENT}, timeout=90)
        r.raise_for_status()
        els = r.json().get("elements", [])
    except Exception as e:  # noqa: BLE001  (service busy: show the dam point only, try again next time)
        return {"geojson": None, "error": str(e)[:200]}
    feats = []
    for el in els:
        pts = [[p["lon"], p["lat"]] for p in el.get("geometry", [])]
        if len(pts) < 2:
            continue
        n = _line_len_m(pts)
        if n < 60:
            continue
        d = min(math.hypot((x - res.lon) * 111_320 * math.cos(math.radians(res.lat)), (y - res.lat) * 110_540)
                for x, y in pts)
        tags = el.get("tags", {})
        feats.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": pts},
                      "properties": {"name": tags.get("name:en") or tags.get("name") or "Dam",
                                     "length_m": round(n), "dist_m": round(d)}})
    feats.sort(key=lambda f: f["properties"]["dist_m"])
    feats = wall_on_lake(res, feats[:12])
    out = {"geojson": {"type": "FeatureCollection", "features": feats} if feats else None,
           "source": "OpenStreetMap (waterway=dam, man_made=dam)"}
    store.write_json(res.id, "dam_wall", out)
    return out


OUTLINE_TRIES = 6     # recent clear dates to try for the outline


def _direct_outline(res: Reservoir) -> dict | None:
    """No water records yet (the water step has not run): outline from the newest Sentinel-2 photo of the last
    90 days that shows the lake area clearly (<= 5 % of the zone hidden). Its area is the area seen."""
    from . import pc
    zone = _zone_shape(res)
    zkm2 = zone.area * 111.32 * 110.57 * math.cos(math.radians(zone.centroid.y))
    try:
        days = pc.recent_days("S2", list(zone.bounds))
    except Exception:  # noqa: BLE001
        return None
    for d in days[:OUTLINE_TRIES * 2]:
        try:
            o = outline(res, "S2", d, 0.0)
        except Exception:  # noqa: BLE001
            continue
        if o["hidden_km2"] <= 0.05 * zkm2:
            o["area_km2"] = round(o["seen_km2"], 1)
            o["note"] = "no water records yet: area is the water seen on this photo"
            store.write_json(res.id, "water_now", o)
            return o
    return None
SEEN_ENOUGH = 0.85    # stop at the first photo that shows this share of the measured water area


def water_now(res: Reservoir, refresh: bool = False) -> dict | None:
    """Water spread on the latest clear image: {"date", "sensor", "area_km2", "geojson"}."""
    cached = store.read_json(res.id, "water_now")
    w = store.read_df(res.id, "water", parse_dates=["date"])
    if w is None or not len(w):
        return cached if cached and not refresh else (_direct_outline(res) or cached)
    ok = w[w.usable.astype(bool) & ~w.get("outlier", pd.Series(False, index=w.index)).astype(bool)]
    if not len(ok):
        return cached
    ok = ok.sort_values("date", ascending=False)
    from .water import outline_ok
    good = ok[outline_ok(ok).fillna(False).astype(bool)]   # cloud- and haze-free, consistent with its neighbours
    clear = ok[ok.clear_frac >= 0.9]
    cands = pd.concat([good, clear, ok]).drop_duplicates(subset=["date", "sensor"])
    pick = cands.iloc[0]
    day = pick.date.strftime("%Y-%m-%d")
    if cached and cached.get("date") == day and not refresh:
        return cached
    best, tried = None, []
    for _, c in cands.head(OUTLINE_TRIES).iterrows():   # the area record can be clear while this photo is cloudy
        d = c.date.strftime("%Y-%m-%d")
        try:
            o = outline(res, c.sensor, d, float(c.area_km2))
        except Exception as e:  # noqa: BLE001  (no water seen / photo missing: try the next clear date)
            tried.append(f"{d} {c.sensor}: {str(e)[:60]}")
            continue
        o["seen_share"] = round(o["seen_km2"] / o["area_km2"], 3) if o["area_km2"] else None
        if best is None or (o["seen_share"] or 0) > (best["seen_share"] or 0):
            best = o
        if o["seen_share"] is not None and o["seen_share"] >= SEEN_ENOUGH:
            break
        tried.append(f"{d} {c.sensor}: only {o['seen_km2']} of {o['area_km2']} km2 seen")
    if best is None:
        return cached
    if tried:
        best["skipped"] = tried
    store.write_json(res.id, "water_now", best)
    return best


def _zone_shape(res: Reservoir):
    """Possible-water zone (full level), saved by the water step; catalogue outline + 1 km if missing."""
    from shapely.geometry import Point, shape
    zz = store.read_json(res.id, "zone") or {}
    z, a = zz.get("geojson"), res.attrs.get("area_skm")
    try:
        unfinished_big = zz.get("final") is False and float(a) > 0 and float(zz.get("zone_km2") or 0) > 5 * float(a)
    except (TypeError, ValueError):
        unfinished_big = False
    if z and not (unfinished_big and res.polygon is not None):   # an unfinished zone 5x the lake can hold a neighbour
        return shape(z).buffer(0)
    poly = res.polygon if res.polygon is not None else Point(res.lon, res.lat).buffer(0.02)
    return poly.buffer(0.01)


def outline(res: Reservoir, sensor: str, day: str, area_km2: float) -> dict:
    """Water outline on one image, only as seen that day (Planetary Computer, ris.pc): {"date", "sensor",
    "area_km2" (measured area record), "seen_km2", "hidden_km2", "scale_m", "geojson", "hidden"}.
    Nothing is filled in under cloud or outside the swath; that part is returned as "hidden"."""
    from . import pc
    from .water import _slim
    zone = _zone_shape(res)
    zkm2 = zone.area * 111.32 * 110.57 * math.cos(math.radians(zone.centroid.y))
    if sensor == "S2":
        scale = 10.0 if zkm2 <= 400 else 20.0 if zkm2 <= 1500 else 30.0
    else:
        scale = 30.0
    o = pc.water_outline(sensor, zone, day, scale)
    if o["water"] is None:
        raise ValueError(f"no water seen on {day}")
    shp = _slim(o["water"], min_part_km2=0.02, max_hole_km2=0.02, tol_deg=scale / 111_320 / 2)
    hid = o["hidden"]
    hid = _slim(hid, min_part_km2=0.05, max_hole_km2=0.05, tol_deg=scale / 111_320) if hid is not None else None
    return {"date": day, "sensor": sensor, "area_km2": round(float(area_km2), 1), "seen_km2": round(o["seen_km2"], 2),
            "hidden_km2": round(o["hidden_km2"], 2), "scale_m": scale, "source": "Planetary Computer",
            "geojson": shp.__geo_interface__, "hidden": hid.__geo_interface__ if hid is not None and not hid.is_empty else None}


# ------------------------------------------------------------------------------- sediment model
def _national_yield() -> tuple[float, int, float, float] | None:
    """Median storage loss per km2 of catchment per year over every CWC survey (MCM / km2 / yr).
    In Indian units: x 1e4 = ha-m per 100 km2 per year (the median is about 5.7)."""
    from . import surveys
    d = surveys.load()
    if d is None:
        return None
    g = d[(d.kind == "gross") & (d.year_survey > d.year_built) & (d.loss_mcm > 0) & (d.catchment_km2 > 0)]
    r = g.loss_mcm / (g.year_survey - g.year_built) / g.catchment_km2
    return float(r.median()), int(len(r)), float(r.quantile(0.25)), float(r.quantile(0.75))


def _design_live(res: Reservoir) -> float | None:
    """Design live capacity (MCM), on the same footing as our gross capacity (GDW). The register's OWN live share
    (register live / register gross) times our gross: subtracting register live from a gross figure taken from a
    different source turned small mismatches into large bottom-part errors (scripts/gap1/dead_share_source.py:
    bottom-part silt 41 % -> 29 % on EXPLORE dams)."""
    from .catalog import dam_facts
    if not res.id.startswith("gdw-"):
        return None
    f = dam_facts().get(int(res.id.split("-")[1])) or {}
    s, cap = f.get("live_share"), res.attrs.get("cap_mcm")
    # a bottom part above 60 % of the lake is a typing error in the register (the surveyed dams reach 54 %)
    return float(cap) * float(s) if s and s == s and s >= 0.4 and cap else None


def survey_record(res: Reservoir) -> dict:
    """The dam's CWC sonar survey, if any. Used ONLY as a check on our answer, never as an input."""
    return (store.read_json(res.id, "validation_survey") or {}).get("survey") or {}


def lake_key(res: Reservoir) -> str | None:
    s = survey_record(res)
    return ((s.get("state") or "").lower() + "|" + (s.get("name") or "").lower()).strip() if s.get("name") else None


def _estimate(res: Reservoir, b, cap, catch, year: float, key: str | None) -> dict | None:
    """Our silt answer for `year`: the survey-free model, corrected by satellite-measured space where that passes the
    checks in ris/satsilt.py. A dam's own sonar survey is never used."""
    from . import satsilt, siltmodel
    from .catalog import dam_facts
    live = _design_live(res)
    e = siltmodel.estimate(float(b), float(cap), float(catch), year, live, key)
    why = (dam_facts().get(int(res.id.split("-")[1])) or {}).get("cap_reason") if res.id.startswith("gdw-") else None
    return satsilt.correct(res.id, e, float(b), float(cap), float(catch), year, live, key, why)


def capacity_today(res: Reservoir) -> float | None:
    """Our survey-free capacity today (MCM): starting capacity minus our silt answer; None when either is missing or doubtful."""
    from .catalog import dam_facts
    a, cap = res.attrs, res.attrs.get("cap_mcm")
    why = (dam_facts().get(int(res.id.split("-")[1])) or {}).get("cap_reason") if res.id.startswith("gdw-") else "unknown"
    catch = (store.read_json(res.id, "catchment") or {}).get("area_km2") or a.get("catch_skm")
    if why in ("too large", "unknown") or not (a.get("year_dam") and cap and catch):
        return None
    d = date.today()
    e = _estimate(res, a["year_dam"], cap, catch, d.year + d.timetuple().tm_yday / 365.25, lake_key(res))
    return float(cap) - float(e["loss_mcm"]) if e and e.get("loss_mcm") is not None and e["loss_mcm"] < cap else None


def sediment_volume(res: Reservoir) -> dict | None:
    """Storage lost to sediment over time, from OUR survey-free model for every dam:
    {"year_built", "rate_mcm_yr", "source", "kind", "anchor", "survey_check"}. A dam's own sonar survey is never
    used here; where one exists it is attached as survey_check (our estimate for the survey year vs the survey), and
    the model used is one that never saw that survey (held-out fold)."""
    b, cap = res.attrs.get("year_dam"), res.attrs.get("cap_mcm")
    catch = (store.read_json(res.id, "catchment") or {}).get("area_km2") or res.attrs.get("catch_skm")
    now = date.today().year + 0.5
    key = lake_key(res)
    est = _estimate(res, b, cap, catch, now, key) if b and cap and catch else None
    if est:
        age = now - float(b)
        out = {"year_built": float(b), "rate_mcm_yr": est["loss_mcm"] / age, "original_mcm": float(cap), "original_source": res.attrs.get("cap_source"), "anchor": None,
               "kind": "modelled", "rate_lo_mcm_yr": est["loss_lo_mcm"] / age, "rate_hi_mcm_yr": est["loss_hi_mcm"] / age,
               "range_kind": "90% range of the model's tested errors", "held_out": est.get("held_out", False),
               "source": f"silt model trained on 438 CWC sonar surveys (age, capacity, catchment)"
                         + (", with this dam's own survey left out" if est.get("held_out") else "")
                         + ("; corrected by the usable space satellites measure today (typical error 35% on 33 checked dams, early result)"
                            if est.get("corrected") else f"; typical error about {est['typical_error_pct']}%")}
        if est.get("corrected"):
            out["satellite_check"] = {"model_only_mcm": round(est["model_only_mcm"], 1),
                                      "satellite_mcm": round(est["satellite_loss_mcm"], 1), "seen_share": est["seen_share"]}
        if est.get("dead_loss_mcm") is not None:
            out["dead_zone"] = {k: round(v, 2) if isinstance(v, float) else v for k, v in est.items() if k.startswith("dead")}
        out["survey_check"] = _survey_check(res, b, cap, catch, key)
        return out
    nat = _national_yield()
    if b and cap and catch and nat:
        rate = float(catch) * nat[0]
        return {"year_built": float(b), "rate_mcm_yr": rate, "original_mcm": float(cap), "original_source": res.attrs.get("cap_source"), "anchor": None,
                "kind": "modelled", "rate_lo_mcm_yr": float(catch) * nat[2], "rate_hi_mcm_yr": float(catch) * nat[3],
                "source": f"typical Indian sediment yield, {nat[0] * 1e4:.1f} ha-m per 100 km2 of "
                          f"catchment a year (median of {nat[1]} CWC surveys) x {float(catch):,.0f} km2",
                "survey_check": _survey_check(res, b, cap, catch, None)}
    return None


def _survey_check(res: Reservoir, b, cap, catch, key) -> dict | None:
    """Our estimate for the survey year next to the CWC sonar survey (whole dam and, if known, the dead zone)."""
    s = survey_record(res)
    gr, lv = s.get("gross") or {}, s.get("live") or {}
    if not (gr.get("loss_mcm") and gr.get("year_survey") and b and cap and catch) or gr["year_survey"] <= float(b):
        return None
    ys = float(gr["year_survey"])
    e = _estimate(res, b, cap, catch, ys, key)
    if not e:
        return None
    out = {"year": int(ys), "survey_mcm": float(gr["loss_mcm"]), "ours_mcm": round(e["loss_mcm"], 1),
           "error_pct": round(100 * (e["loss_mcm"] - float(gr["loss_mcm"])) / float(gr["loss_mcm"]), 1),
           "in_range": bool(e["loss_lo_mcm"] <= float(gr["loss_mcm"]) <= e["loss_hi_mcm"]),
           "independent": True}   # held-out fold if the survey was in training, else it never was
    if lv.get("loss_mcm") is not None and lv.get("year_survey") == gr.get("year_survey") and e.get("dead_loss_mcm") is not None:
        sd = float(gr["loss_mcm"]) - float(lv["loss_mcm"])
        if sd > 0:
            out.update({"survey_dead_mcm": round(sd, 1), "ours_dead_mcm": round(e["dead_loss_mcm"], 1),
                        "dead_error_pct": round(100 * (e["dead_loss_mcm"] - sd) / sd, 1)})
    return out


def _reservoir_type(depth: np.ndarray) -> tuple[str, float]:
    """USBR type from the shape factor m = d log(capacity) / d log(depth)."""
    d = depth[~np.isnan(depth)]
    dmax = float(np.percentile(d, 99.9))
    e = np.sort(np.clip(dmax - d, 0, None))           # height of each cell's bed above the deepest point
    hs = np.linspace(0.15, 1.0, 12) * dmax
    n = np.searchsorted(e, hs)
    cs = np.concatenate([[0], np.cumsum(e)])
    vol = n * hs - cs[n]
    ok = vol > 0
    m = float(np.polyfit(np.log(hs[ok]), np.log(vol[ok]), 1)[0]) if ok.sum() >= 3 else 2.5
    t = "I" if m > 3.5 else "II" if m > 2.5 else "III" if m > 1.5 else "IV"
    return t, m


def _dead_split(res: Reservoir, vol: dict) -> dict | None:
    """Share of the silt lying below the lowest usable level (MDDL), and the original dead storage - always from our
    dead-zone model (held-out for surveyed dams); the dam's own survey is never used."""
    b, cap = vol.get("year_built"), vol.get("original_mcm") or res.attrs.get("cap_mcm")
    catch = (store.read_json(res.id, "catchment") or {}).get("area_km2") or res.attrs.get("catch_skm")
    live0 = _design_live(res)
    if not (b and cap and catch and live0):
        return None
    est = _estimate(res, b, cap, catch, date.today().year + 0.5, lake_key(res))
    if not est or est.get("dead_loss_mcm") is None or not est.get("loss_mcm"):
        return None
    return {"dead0_mcm": est["dead0_mcm"], "dead_share": float(min(est["dead_loss_mcm"] / est["loss_mcm"], 1.0)),
            "source": "dead-zone model"}


def model(res: Reservoir, refresh: bool = False) -> dict | None:
    """Thickness shape on the depth-map grid (saved as sediment.npz) and its metadata (sediment.json)."""
    from scipy import ndimage
    from . import depthmap
    rid = res.id
    meta = store.read_json(rid, "sediment")
    p = store.folder(rid) / "sediment.npz"
    if meta and p.exists() and not refresh:
        return meta
    g = depthmap.load(rid)
    vol = sediment_volume(res)
    if g is None or vol is None:
        return None
    depth = g["depth"]
    wet = ~np.isnan(depth)
    lat = (g["bbox"][1] + g["bbox"][3]) / 2
    px_m2 = (g["step"] * 111_320) ** 2 * math.cos(math.radians(lat))
    t, m = _reservoir_type(depth)                    # kept for information only; no longer used for placement
    # WHERE (ours, see ris/siltplace.py): across-lake weights learned from laser-measured bed rise, and the
    # dead-zone / live-zone split from the survey or the Gap 1 dead-zone model. No USBR curves.
    from . import siltplace
    pw = siltplace.weights(res, g)
    if pw is None:                                    # no placement model or no river inlet: even layer
        w, pinfo = np.where(wet, 1.0, 0.0), {"placement": "even (no river inlet found)"}
    else:
        w, pinfo = pw
    dz = _dead_split(res, vol)
    z = siltplace.mddl_depth(g, dz["dead0_mcm"] / float(vol.get("original_mcm") or res.attrs.get("cap_mcm") or 0 or 1), px_m2) if dz else None
    if dz and z is not None:
        deep = wet & (np.nan_to_num(depth) > z)
        sh = dz["dead_share"]
        wd, wl = np.where(deep, w, 0), np.where(wet & ~deep, w, 0)
        shape_ = (sh * wd / max(wd.sum(), 1e-12) + (1 - sh) * wl / max(wl.sum(), 1e-12)) if wl.sum() and wd.sum() else w
        pinfo.update({"dead_share": round(sh, 3), "dead_share_source": dz["source"], "mddl_depth_m": round(z, 1)})
    else:
        shape_ = w
    shape_ = np.where(wet, shape_, 0).astype(np.float32)
    shape_ /= float(shape_.sum() * px_m2)             # thickness (m) per m3 of sediment
    np.savez_compressed(p, shape=shape_)
    now = date.today().year
    meta = {**vol, "type": t, "shape_factor_m": round(m, 2), "px_m2": px_m2, **pinfo, "now_year": now,
            "loss_now_mcm": round(vol["rate_mcm_yr"] * (now - vol["year_built"]), 1),
            # range: 90% range of the silt model's tested errors (fallback: 25th-75th percentile national yield)
            "loss_now_lo_mcm": round(vol["rate_lo_mcm_yr"] * (now - vol["year_built"]), 1) if vol.get("rate_lo_mcm_yr") else None,
            "loss_now_hi_mcm": round(vol["rate_hi_mcm_yr"] * (now - vol["year_built"]), 1) if vol.get("rate_hi_mcm_yr") else None,
            "method": "survey-free placement learned from laser-measured bed rise on 71 lakes + dead/live split from "
                      + ("the dead-zone model") + "; volume from "
                      + "the survey-free silt model (the dam's own survey is only a check)"}
    meta = measured_cap(rid, meta)
    store.write_json(rid, "sediment", meta)
    return meta


MEASURED_SURE = 0.9   # share of the satellite-measured volume counted as certain (curve errors are a few %)


def measured_cap(rid: str, meta: dict) -> dict:
    """Today's silt loss can never leave less space than the satellites measure today: the volume between the
    lowest and highest water seen (depth_info.curve_volume_above_lowest_mcm) is space that is certainly still
    there. A yearly rate carried forward for decades (e.g. from a 1992 survey) can overshoot it; then the
    loss is held at original - measured; later years add the yearly rate on top of that (see loss_at)."""
    meta = {k: v for k, v in meta.items() if k not in ("loss_max_mcm", "loss_capped", "loss_model_mcm")}
    orig = meta.get("original_mcm")
    seen = (store.read_json(rid, "depth_info") or {}).get("curve_volume_above_lowest_mcm")
    if not orig or not seen or meta.get("loss_now_mcm") is None:
        return meta
    if meta.get("original_source"):             # the register may hold a capacity already revised for silt, so
        return meta                             # "original minus space seen today" would not be the silt: no bound
    sure = MEASURED_SURE * float(seen)          # allow for the satellite volume being a little high
    if sure >= float(orig):                     # measured more than the catalogue's original size: the two do
        return meta                             # not describe the same thing (e.g. live vs gross), no bound
    top = float(orig) - sure
    meta["loss_max_mcm"] = round(top, 1)
    if meta["loss_now_mcm"] > top:
        meta["loss_model_mcm"] = meta["loss_now_mcm"]
        meta["loss_now_mcm"] = round(top, 1)
        meta["loss_capped"] = (f"the yearly rate carried forward gives {meta['loss_model_mcm']:,.0f} MCM, but satellites "
                               f"measure at least {sure:,.0f} MCM of space still there today, so at most {top:,.0f} MCM is lost")
        for k in ("loss_now_lo_mcm", "loss_now_hi_mcm"):
            if meta.get(k) is not None:
                meta[k] = round(min(meta[k], top), 1)
    return meta


def loss_at(meta: dict, year: float) -> float:
    """Storage lost to sediment by `year` (MCM), never more than 95 % of the original capacity. Up to today it is
    also never more than what today's satellite-measured space allows (loss_max_mcm, see measured_cap); after today
    silt keeps arriving at the yearly rate from wherever today's value stands (the satellite bound says how much
    space is left now, not that silting stops)."""
    rate, b0 = meta["rate_mcm_yr"], meta["year_built"]
    v = max(0.0, rate * (year - b0))
    top, now = meta.get("loss_max_mcm"), meta.get("now_year")
    if top is not None:
        v = min(v, top) if now is None or year <= now else min(rate * (now - b0), top) + rate * (year - now)
    cap = meta.get("original_mcm")
    return min(v, 0.95 * float(cap)) if cap else v


def thickness(rid: str, meta: dict, year: float, grids: tuple | None = None) -> np.ndarray:
    """Sediment thickness (m) above the original bed in `year`, on the depth-map grid; never above the
    full level (cells that fill up pass their share on). grids: (shape, depth map) already loaded, to save
    reading them from disk again when many years are asked for (see survey_sheet)."""
    from . import depthmap
    if grids is None:
        grids = (np.load(store.folder(rid) / "sediment.npz")["shape"], depthmap.load(rid))
    shape_, g = grids
    now_t = shape_ * loss_at(meta, meta["now_year"]) * 1e6
    room = np.nan_to_num(g["depth"]) + now_t                    # original depth below the full level
    want = loss_at(meta, year) * 1e6 / meta["px_m2"]            # sum of thickness over cells
    w = shape_.astype(float) / max(float(shape_.sum()), 1e-12)
    t = np.zeros_like(room)
    for _ in range(6):                                          # spread what overflows full cells
        free = (t < room - 1e-6) & (w > 0)
        left = want - t.sum()
        if left <= 1e-6 or not free.any():
            break
        ww = np.where(free, w, 0)
        t = np.minimum(t + ww / ww.sum() * left, room)
    return t.astype(np.float32)


def hotspot_cells(rid: str, meta: dict, year: float | None = None, target: int = 700) -> dict:
    """Thickness aggregated to square cells (GeoJSON polygons, property t = mean thickness, m)."""
    from . import depthmap
    g = depthmap.load(rid)
    t = thickness(rid, meta, year or meta["now_year"])
    wet = ~np.isnan(g["depth"])
    k = max(2, int(round(math.sqrt(wet.sum() / target))))
    H, W = (t.shape[0] // k) * k, (t.shape[1] // k) * k
    tb = t[:H, :W].reshape(H // k, k, W // k, k)
    wb = wet[:H, :W].reshape(H // k, k, W // k, k)
    share = wb.mean(axis=(1, 3))
    mean_t = tb.sum(axis=(1, 3)) / np.maximum(wb.sum(axis=(1, 3)), 1)
    minx, _, _, maxy = g["bbox"]
    s = g["step"] * k
    feats = []
    for r, c in zip(*np.nonzero(share >= 0.3)):
        x0, y1 = minx + c * s, maxy - r * s
        inset = s * 0.06                                       # a thin gap between cells
        ring = [[x0 + inset, y1 - inset], [x0 + s - inset, y1 - inset], [x0 + s - inset, y1 - s + inset],
                [x0 + inset, y1 - s + inset], [x0 + inset, y1 - inset]]
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
                      "properties": {"t": round(float(mean_t[r, c]), 2)}})
    return {"type": "FeatureCollection", "features": feats, "cell_m": round(s * 111_320)}


# ----------------------------------------------------------------------------- bed through time (3D)
SED_PALETTE = ["fff4d6", "fde2a3", "f9c06a", "ef9a3c", "d9722a", "b14e20", "7e3315"]   # sequential, one hue family


def _ramp(v: np.ndarray, vmax: float, palette: list[str]) -> np.ndarray:
    cols = np.array([[int(p[i:i + 2], 16) for i in (0, 2, 4)] for p in palette], float)
    t = np.clip(np.nan_to_num(v) / max(vmax, 1e-6), 0, 1) * (len(cols) - 1)
    i0 = np.floor(t).astype(int).clip(0, len(cols) - 2)
    w = (t - i0)[..., None]
    return cols[i0] * (1 - w) + cols[i0 + 1] * w


def _sample_index(g: dict, bb: list[float], step: float, H: int, W: int):
    """Nearest depth-map cell for every cell of a grid (bounds bb, cell step, H x W), as in basin3d."""
    minx, _, _, maxy = g["bbox"]
    s0 = g["step"]
    cy = ((maxy - (bb[3] - (np.arange(H) + 0.5) * step)) / s0).astype(int)
    cx = (((bb[0] + (np.arange(W) + 0.5) * step) - minx) / s0).astype(int)
    ny, nx = g["depth"].shape
    inside = (cy[:, None] >= 0) & (cy[:, None] < ny) & (cx[None, :] >= 0) & (cx[None, :] < nx)
    return np.clip(cy, 0, ny - 1)[:, None], np.clip(cx, 0, nx - 1)[None, :], inside


def bed_scene(rid: str, sed: dict, year: float, colour: str = "depth") -> tuple[bytes, bytes, dict]:
    """Elevation (Terrarium PNG) and texture (JPEG) of the basin with the bed as it was / will be in `year`.
    colour: "depth" (water depth at full level) or "sediment" (thickness deposited since the dam was built)."""
    import io
    from PIL import Image
    from scipy import ndimage
    from . import depthmap
    from .ui import depth_rgba
    folder = store.folder(rid)
    bm = store.read_json(rid, "basin3d")
    g = depthmap.load(rid)
    a = np.asarray(Image.open(folder / "basin3d_elev.png").convert("RGB"), float)
    elev = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    H, W = elev.shape
    bb = bm["bounds"]
    step = (bb[2] - bb[0]) / W
    t_now = thickness(rid, sed, sed["now_year"])
    t_y = thickness(rid, sed, year)
    change = t_y - t_now                                      # + raised since today, - lower (the past)
    cy, cx, inside = _sample_index(g, bb, step, H, W)
    wet = inside & ~np.isnan(g["depth"][cy, cx])
    frl = float(bm["full_level_m"])                           # sea-level datum, like the elevation image
    dch = ndimage.median_filter(np.where(wet, change[cy, cx], 0), size=3)
    elev_y = np.where(wet, np.minimum(elev + dch, frl), elev)
    TH, TW = H * depthmap.TEX_FACTOR, W * depthmap.TEX_FACTOR
    ty, tx, tin = _sample_index(g, bb, step / depthmap.TEX_FACTOR, TH, TW)
    twet = tin & ~np.isnan(g["depth"][ty, tx])
    photo = np.asarray(Image.open(folder / "basin3d_photo.jpg").convert("RGB"), float)
    if photo.shape[:2] != (TH, TW):
        photo = np.asarray(Image.fromarray(photo.astype(np.uint8)).resize((TW, TH), Image.BILINEAR), float)
    depth_y = np.where(twet, np.clip(g["depth"][ty, tx] - change[ty, tx], 0, None), np.nan).astype(np.float32)
    if colour == "sediment":
        tt = t_y[ty, tx]
        vmax = max(float(np.percentile(t_now[t_now > 0], 99)) if (t_now > 0).any() else 1.0, 0.5)
        rgb = _ramp(tt, vmax, SED_PALETTE)
        rgb = np.where((tt > 0.05)[..., None], rgb, np.array([226, 236, 240], float))
        scale_max = vmax
    else:
        vmax = float(bm["max_depth_m"])
        rgb = depth_rgba(depth_y, g["measured"][ty, tx], vmax, depthmap.nice_step(vmax),
                         depthmap.DEPTH_PALETTE)[..., :3].astype(float)
        scale_max = vmax
    tex = np.where(twet[..., None], rgb, photo).clip(0, 255).astype(np.uint8)
    be, bt = io.BytesIO(), io.BytesIO()
    Image.fromarray(depthmap._terrarium(elev_y)).save(be, "PNG")
    Image.fromarray(tex).save(bt, "JPEG", quality=88)
    lost = loss_at(sed, year)
    orig = sed.get("original_mcm")
    stats = {"year": year, "loss_mcm": lost, "left_mcm": (float(orig) - lost) if orig else None,
             "loss_pct": 100 * lost / float(orig) if orig else None, "scale_max": scale_max,
             "max_thickness_m": float(t_y.max()), "mean_change_m": float(change[~np.isnan(g["depth"])].mean())}
    return be.getvalue(), bt.getvalue(), stats


HEAT_PALETTE = ["2fbf4f", "9fdc3a", "f3e43a", "f8b132", "f0662a", "d8231c"]   # green (little) -> red (most)


def sediment_overlay(rid: str, sed: dict, year: float, max_px: int = 2400) -> dict | None:
    """Smooth heat picture of the deposit thickness in `year` (transparent PNG data URI + corners), to drape
    over the reservoir on the 3D map: green = thin, yellow, orange, red = thickest."""
    import base64
    import io
    from PIL import Image
    from scipy import ndimage
    from . import depthmap
    from .map3d import SMOOTH_FACTOR, _smooth_upsample
    g = depthmap.load(rid)
    if g is None:
        return None
    t = thickness(rid, sed, year).astype(float)
    wet = ~np.isnan(g["depth"])
    rows, cols = np.where(wet.any(1))[0], np.where(wet.any(0))[0]
    sl = (slice(rows.min(), rows.max() + 1), slice(cols.min(), cols.max() + 1))
    t, wet = t[sl], wet[sl]
    # smooth inside the lake only (normalised convolution), so the shore does not pull values to zero
    num = ndimage.gaussian_filter(np.where(wet, t, 0), 2.0)
    den = ndimage.gaussian_filter(wet.astype(float), 2.0)
    t = np.where(wet, num / np.maximum(den, 1e-6), np.nan)
    f = max(1, min(SMOOTH_FACTOR, max_px // max(t.shape)))
    t, _ = _smooth_upsample(t, np.zeros(t.shape, np.uint8), f)
    now_t = thickness(rid, sed, sed["now_year"])
    vmax = max(float(np.percentile(now_t[now_t > 0], 99)) if (now_t > 0).any() else 1.0, 0.5)
    ok = ~np.isnan(t)
    rgb = _ramp(np.where(ok, t, 0), vmax, HEAT_PALETTE)
    alpha = np.where(ok, 215, 0)
    im = Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8))
    if max(im.size) > max_px:
        im.thumbnail((max_px, max_px), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    minx, _, _, maxy = g["bbox"]
    s = g["step"]
    x0, x1 = minx + cols.min() * s, minx + (cols.max() + 1) * s
    y1, y0 = maxy - rows.min() * s, maxy - (rows.max() + 1) * s
    return {"url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
            "coordinates": [[x0, y1], [x1, y1], [x1, y0], [x0, y0]], "vmax": vmax}
