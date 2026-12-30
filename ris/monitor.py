"""Near real-time monitoring: pick up each new satellite image as soon as it is published.

For one reservoir, ``check`` does this:
  1. asks Earth Engine which Sentinel-2 / Landsat 8-9 scenes exist over the lake in the last
     LOOKBACK_DAYS (metadata only: no pixels are read, so the check costs almost nothing);
  2. if any scene is not in the saved record yet, measures the water area on just those days and
     adds them to the record (the same water test as the full analysis);
  3. if a new clear image is found, outlines the water on it and compares that outline with the
     previous one: land newly exposed (water that left), land newly flooded, and the change in
     water spread in km2 and %;
  4. refreshes the water levels and storage built from the areas (also once a day when there is no new image, because
     gauges and SWOT bring new levels on their own days);
  5. works the silt answer out again from the refreshed data, so no page or check shows an old one.

``check_all`` runs this for every analysed reservoir; the server calls it every 5 hours.
Everything is measured on the images: nothing is interpolated between them.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta

import pandas as pd

from . import store
from .catalog import Reservoir

LOOKBACK_DAYS = 45        # Landsat Collection 2 scenes are published up to ~3 weeks after capture
MIN_CHANGE_KM2 = 0.01     # exposed / flooded patches smaller than this are edge noise, dropped
EDGE_DEG = 0.0003         # ~30 m (one Landsat pixel): shoreline jitter between two images is removed
HISTORY_KEEP = 60
LEVELS_EVERY_H = 24       # new gauge / SWOT levels are asked for at least this often


def _area_km2(geom) -> float:
    from pyproj import Geod
    if geom is None or geom.is_empty:
        return 0.0
    return abs(Geod(ellps="WGS84").geometry_area_perimeter(geom)[0]) / 1e6


def _clean_part(geom, edge_deg: float = EDGE_DEG):
    """Drop slivers along the shoreline (a pixel wide) and tiny patches; keep real change."""
    from shapely.geometry import MultiPolygon, Polygon
    from shapely.ops import unary_union
    if geom is None or geom.is_empty:
        return None
    g = geom.buffer(-edge_deg / 2).buffer(edge_deg / 2)
    parts = [p for p in (g.geoms if isinstance(g, MultiPolygon) else [g])
             if isinstance(p, Polygon) and _area_km2(p) >= MIN_CHANGE_KM2]
    if not parts:
        return None
    return unary_union(parts).simplify(0.0001, preserve_topology=True)


def compare(prev: dict, now: dict) -> dict:
    """Change between two water outlines (as saved by scene.water_now)."""
    from shapely.geometry import shape
    from shapely.ops import unary_union
    a, b = shape(prev["geojson"]).buffer(0), shape(now["geojson"]).buffer(0)
    # Shoreline jitter is one pixel of the coarser of the two outlines (10 m Sentinel-2, 30 m Landsat).
    px = max(float(prev.get("scale_m") or 30), float(now.get("scale_m") or 30))
    edge = px / 111_320
    # Where either day's satellite did not see the ground (cloud, swath edge), no change is claimed.
    hid = [shape(x["hidden"]).buffer(0) for x in (prev, now) if x.get("hidden")]
    blind = unary_union(hid) if hid else None
    da, db = a.difference(b), b.difference(a)
    if blind is not None:
        da, db = da.difference(blind), db.difference(blind)
    exposed, flooded = _clean_part(da, edge), _clean_part(db, edge)
    f, t = float(prev["area_km2"]), float(now["area_km2"])
    return {
        "from_date": prev["date"], "to_date": now["date"],
        "from_sensor": prev.get("sensor"), "to_sensor": now.get("sensor"),
        "days": (date.fromisoformat(now["date"]) - date.fromisoformat(prev["date"])).days,
        "from_km2": round(f, 2), "to_km2": round(t, 2),
        "change_km2": round(t - f, 2), "change_pct": round(100 * (t - f) / f, 1) if f > 0 else None,
        "exposed_km2": round(_area_km2(exposed), 2), "flooded_km2": round(_area_km2(flooded), 2),
        "exposed": exposed.__geo_interface__ if exposed is not None else None,
        "flooded": flooded.__geo_interface__ if flooded is not None else None,
        "from_hidden": prev.get("hidden"), "to_hidden": now.get("hidden"),
        "from_hidden_km2": prev.get("hidden_km2"), "to_hidden_km2": now.get("hidden_km2"),
    }


def _levels_due(state: dict) -> bool:
    t = state.get("levels_checked")
    return not t or datetime.now() - datetime.fromisoformat(t) >= timedelta(hours=LEVELS_EVERY_H)


def refresh_answer(res: Reservoir, state: dict) -> None:
    """New levels and storage, then the silt answer from them. Errors are recorded in `state`, never hidden."""
    from . import pipeline, scene
    now = datetime.now().isoformat(timespec="seconds")
    try:
        out = pipeline.run(res, steps=["levels", "storage"])
        state["levels"] = {k: v.get("status") for k, v in out.get("steps", {}).items() if k in ("levels", "storage")}
        if state["levels"].get("levels") != "error":
            state["levels_checked"] = now
    except Exception as e:  # noqa: BLE001 - the new areas are saved either way
        state["levels"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
        return
    try:
        m = scene.model(res, refresh=True)
        state["silt"] = "ok" if m else "no silt answer"
        if m:
            state["silt_updated"] = now
    except Exception as e:  # noqa: BLE001
        state["silt"] = f"error {type(e).__name__}: {str(e)[:160]}"
    p = store.read_df(res.id, "pairs", ["date"])
    state["newest_data"] = str(p.date.max().date()) if p is not None and len(p) else None


def check(res: Reservoir, refresh_levels: bool = True, progress=None) -> dict:
    """Look for new images over one reservoir and fold them in. Returns the saved monitor state."""
    from . import gee, scene, water
    say = progress or (lambda f, m: None)
    rid = res.id
    state = store.read_json(rid, "monitor") or {}
    raw = store.read_df(rid, "water_raw", ["date"])
    if raw is None or raw.empty:
        state.update(status="not analysed", checked=datetime.now().isoformat(timespec="seconds"))
        store.write_json(rid, "monitor", state)
        return state
    gee.init()
    have = set(zip(raw.date.dt.strftime("%Y-%m-%d"), raw.sensor))
    start = (date.today() - timedelta(days=LOOKBACK_DAYS)).isoformat()
    say(0.05, "Looking for new satellite images")
    scenes = water.image_dates(res, start)
    new = sorted(set(scenes) - have)
    state.update(checked=datetime.now().isoformat(timespec="seconds"), status="ok",
                 latest_scene=max((d for d, _ in scenes), default=state.get("latest_scene")))
    if not new:
        state.update(new_images=0, new_usable=0, message="No new image since the last check")
        if refresh_levels and _levels_due(state):
            say(0.6, "Looking for new water levels")
            refresh_answer(res, state)
        store.write_json(rid, "monitor", state)
        return state

    say(0.2, f"Measuring water on {len(new)} new image{'s' if len(new) > 1 else ''}")
    fresh = water.area_since(res, min(d for d, _ in new))
    if len(fresh):
        key = fresh.date.dt.strftime("%Y-%m-%d") + "|" + fresh.sensor
        fresh = fresh[key.isin({f"{d}|{s}" for d, s in new})]
    raw = (pd.concat([raw, fresh]).drop_duplicates(["date", "sensor"], keep="last")
           .sort_values(["date", "sensor"]).reset_index(drop=True))
    raw["date"] = pd.to_datetime(raw["date"])
    store.write_df(rid, "water_raw", raw)
    clean = water.clean_series(raw)
    store.write_df(rid, "water", clean)
    store.write_df(rid, "water_lowest", water.yearly_lowest(clean))
    added = clean[clean.date.isin(pd.to_datetime(fresh.date)) & clean.usable.astype(bool)
                  & ~clean.get("outlier", pd.Series(False, index=clean.index)).astype(bool)] if len(fresh) else clean.iloc[:0]
    state.update(new_images=int(len(fresh)), new_usable=int(len(added)),
                 message=(f"{len(fresh)} new image{'s' if len(fresh) != 1 else ''}, "
                          f"{len(added)} clear enough to measure"))

    if len(added):
        say(0.5, "Outlining the water on the newest clear image")
        prev = store.read_json(rid, "water_now")
        now = scene.water_now(res, refresh=True)
        if prev and now and prev.get("geojson") and now.get("date") != prev.get("date"):
            ch = compare(prev, now)
            store.write_json(rid, "water_prev", prev)
            store.write_json(rid, "water_change", ch)
            hist = store.read_json(rid, "water_change_history") or []
            hist = [h for h in hist if h.get("to_date") != ch["to_date"]]
            hist.append({k: v for k, v in ch.items() if k not in ("exposed", "flooded")})
            store.write_json(rid, "water_change_history", hist[-HISTORY_KEEP:])
        if refresh_levels:
            say(0.7, "Updating water levels, storage and silt")
            refresh_answer(res, state)
        state["updated"] = state["checked"]
    elif refresh_levels and _levels_due(state):
        refresh_answer(res, state)
    store.write_json(rid, "monitor", state)
    say(1.0, state["message"])
    return state


def check_all(log=print, stop=None) -> dict:
    """Run ``check`` for every analysed reservoir. Returns a small summary."""
    from .catalog import get_reservoir
    t0, n, upd, fail = time.time(), 0, 0, 0
    for rid in store.processed_ids():
        if stop and stop(rid):
            continue
        if not rid.startswith("gdw-") or store.read_json(rid, "summary") is None:
            continue
        n += 1
        try:
            s = check(get_reservoir(int(rid.split("-")[1])))
            upd += bool(s.get("new_usable"))
            log(f"{rid}: {s.get('message')}")
        except Exception as e:  # noqa: BLE001 - one failure must not stop the round
            fail += 1
            log(f"{rid}: failed {type(e).__name__}: {str(e)[:160]}")
    return {"checked": n, "updated": upd, "failed": fail, "seconds": round(time.time() - t0),
            "finished": datetime.now().isoformat(timespec="seconds")}


# ------------------------------------------------------------------ compare with the past
BACK_MONTHS = (1, 3, 6, 12, 18, 24, 30)
BACK_WINDOW_DAYS = 45     # the past image is the clearest one within this many days of the date asked for


def past_image(res: Reservoir, months: int) -> dict | None:
    """The clearest measured image near ``months`` before the current outline's date."""
    now = store.read_json(res.id, "water_now")
    w = store.read_df(res.id, "water", ["date"])
    if not now or w is None or w.empty:
        return None
    target = pd.Timestamp(now["date"]) - pd.DateOffset(months=months)
    ok = w[w.usable.astype(bool) & ~w.get("outlier", pd.Series(False, index=w.index)).astype(bool)]
    from .water import outline_ok
    good = ok[outline_ok(ok).fillna(False).astype(bool)]
    ok = good if len(good) else ok
    ok = ok[(ok.date - target).abs() <= pd.Timedelta(days=BACK_WINDOW_DAYS)]
    if ok.empty:
        return None
    ok = ok.assign(gap=(ok.date - target).abs().dt.days)
    best = ok.sort_values(["clear_frac", "gap"], ascending=[False, True]).iloc[0]
    return {"date": best.date.strftime("%Y-%m-%d"), "sensor": best.sensor, "area_km2": float(best.area_km2),
            "target": target.strftime("%Y-%m-%d")}


def compare_back(res: Reservoir, months: int, refresh: bool = False) -> dict:
    """Difference map between the water now and the water about ``months`` months earlier."""
    from . import scene
    name = f"water_compare_{months}"
    now = store.read_json(res.id, "water_now") or scene.water_now(res)
    cached = store.read_json(res.id, name)
    if cached and not refresh and cached.get("to_date") == (now or {}).get("date"):
        return cached
    past = past_image(res, months)
    if not now or past is None:
        out = {"available": False, "months": months,
               "reason": f"no clear image within {BACK_WINDOW_DAYS} days of {months} months earlier"}
    else:
        key = f"outline_{past['date']}_{past['sensor']}"
        old = store.read_json(res.id, key)
        if old is None:
            old = scene.outline(res, past["sensor"], past["date"], past["area_km2"])
            store.write_json(res.id, key, old)
        out = {"available": True, "months": months, "target_date": past["target"], **compare(old, now)}
    store.write_json(res.id, name, out)
    return out
