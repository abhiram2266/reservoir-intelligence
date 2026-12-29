"""RIS web server: JSON API over the ris package + the static front end in web/.

    python -m server                 # http://127.0.0.1:8600

Every endpoint reads saved results (fast). Things that need Earth Engine (a new reservoir, today's water
outline, a catchment) run only when asked for, in a background thread, with progress at /api/jobs/<rid>.
"""
from __future__ import annotations

import contextlib
import math
import os
import threading
import time
import traceback
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from starlette.applications import Starlette
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ris import catalog, store
from ris.catalog import Reservoir

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
BENCH = ROOT / "data" / "benchmark" / "india.csv"


# ------------------------------------------------------------------------------------------ helpers
def _clean(o):
    """JSON-safe: NaN/inf -> None, numpy -> python, timestamps -> ISO dates."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, (pd.Timestamp, date)):
        return o.strftime("%Y-%m-%d")
    return o


def ok(data, status: int = 200, cache: int = 0) -> JSONResponse:
    r = JSONResponse(_clean(data), status_code=status)
    if cache:
        r.headers["Cache-Control"] = f"max-age={cache}"
    return r


def err(msg: str, status: int = 404) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=status)


def _res(rid: str) -> Reservoir | None:
    d = store.read_json(rid, "reservoir")
    return Reservoir.from_dict(d) if d else None


def _records(df: pd.DataFrame | None, cols: list[str] | None = None) -> list[dict]:
    if df is None or not len(df):
        return []
    if cols:
        df = df[[c for c in cols if c in df.columns]]
    return df.to_dict("records")


_memo: dict = {}


def memo(key, fn, ttl: float = 3600):
    """Small in-process cache for heavier computations (grids, overlays)."""
    hit = _memo.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    v = fn()
    _memo[key] = (time.time(), v)
    return v


# ------------------------------------------------------------------------------------------ catalogue
def benchmark(_: Request):
    if not BENCH.exists():
        return ok({"rows": [], "stats": None})
    b = pd.read_csv(BENCH)
    rows = b.to_dict("records")
    for r in rows:
        r["rid"] = f"gdw-{int(r['gdw_id'])}"
    s = b.dropna(subset=["satellite_live_mcm", "survey_live_now_mcm"])
    e = s.difference_pct.abs()
    stats = {"checked": int(len(s)), "median_abs_pct": float(e.median()) if len(s) else None,
             "within_10": int((e <= 10).sum()), "history_checked": int(b.history_median_err_m.notna().sum()) if "history_median_err_m" in b else 0,
             "history_median_err_m": float(b.history_median_err_m.median())
             if "history_median_err_m" in b and b.history_median_err_m.notna().any() else None}
    return ok({"rows": rows, "stats": stats})


def search(req: Request):
    q = req.query_params.get("q", "").strip()
    if len(q) < 2:
        return ok([])
    hits = catalog.search(q, limit=10)
    done = set(store.processed_ids())
    return ok([{"gdw_id": int(r.gdw_id), "rid": f"gdw-{int(r.gdw_id)}", "name": r.display_name,
                "cap_mcm": r.cap_mcm, "country": r.country, "analysed": f"gdw-{int(r.gdw_id)}" in done}
               for r in hits.itertuples()])


def reservoirs(_: Request):
    out = []
    for rid in store.processed_ids():
        r = store.read_json(rid, "reservoir") or {}
        a = r.get("attrs", {})
        out.append({"rid": rid, "name": r.get("name", rid), "river": r.get("river"), "state": a.get("admin_unit"),
                    "cap_mcm": a.get("cap_mcm"), "year": a.get("year_dam"), "lon": r.get("lon"), "lat": r.get("lat")})
    return ok(sorted(out, key=lambda x: x["name"] or ""))


def open_reservoir(req: Request):
    """Make sure a catalogue reservoir has a results folder (reservoir.json) so it can be analysed."""
    gid = int(req.path_params["gid"])
    res = catalog.get_reservoir(gid)
    store.write_json(res.id, "reservoir", res.to_dict())
    return ok({"rid": res.id, "analysed": store.read_json(res.id, "summary") is not None})


OSM_JOBS: dict[str, dict] = {}


async def open_osm(req: Request):
    """Find the lake behind an OpenStreetMap dam (JRC water record) and open it as a reservoir, or say why not."""
    from ris import osm_lake
    q = req.query_params
    oid = str(q.get("id", ""))
    if not oid or oid[0] not in "nwr" or not oid[1:].isdigit():
        return err("bad OpenStreetMap id", 400)
    # the lookup runs in the background (Earth Engine can be busy for minutes); the page polls this endpoint
    old = store.read_json(f"osm-{oid}", "osm_lake")
    if old and old.get("rule") == osm_lake.RULE:
        return ok({**old, "analysed": store.read_json(old["rid"], "summary") is not None})
    job = OSM_JOBS.get(oid)
    if job is None or job.get("error"):
        args = (oid, float(q["lon"]), float(q["lat"]), str(q.get("name", ""))[:120], "weir" if q.get("kind") == "weir" else "dam")
        job = OSM_JOBS[oid] = {"started": time.time()}

        def work():
            try:
                osm_lake.open_dam(*args)
                job["done"] = True
            except Exception as e:  # noqa: BLE001
                job["error"] = f"{type(e).__name__}: {str(e)[:160]}"
        threading.Thread(target=work, daemon=True).start()
    if job.get("error"):
        e = job["error"]; OSM_JOBS.pop(oid, None)
        return ok({"pending": False, "error": f"Earth Engine could not answer ({e})"})
    return ok({"pending": True, "waited_s": round(time.time() - job["started"])})


# ------------------------------------------------------------------------------------------ one reservoir
def _latest_area(rid: str, water) -> dict | None:
    """The water area of the image the maps use (clear, haze-free), else the newest measurement."""
    wn = store.read_json(rid, "water_now")
    if wn:
        return {"km2": float(wn["area_km2"]), "date": wn["date"], "sensor": wn.get("sensor")}
    if water is None or not len(water):
        return None
    return {"km2": float(water.iloc[-1].area_km2), "date": water.iloc[-1].date, "sensor": water.iloc[-1].sensor}


def reservoir(req: Request):
    from ris import validate
    rid = req.path_params["rid"]
    res = _res(rid)
    if res is None:
        return err("unknown reservoir")
    a = res.attrs
    summary = store.read_json(rid, "summary")
    vs = store.read_json(rid, "validation_survey") or {}
    sed = store.read_json(rid, "sediment") or {}
    water = store.read_df(rid, "water", ["date"])
    levels = store.read_df(rid, "levels", ["date"])
    off = store.read_df(rid, "official_daily", ["date"])
    # the cross-section: original gross capacity = silt + water today + empty
    # silt is always OUR model's answer; the dam's own sonar survey is only shown as a check (survey_check)
    orig = a.get("cap_mcm") or sed.get("original_mcm")
    lost = sed.get("loss_now_mcm")
    water_now = None
    if off is not None and len(off) and off.live_storage_mcm.notna().any():
        last = off.dropna(subset=["live_storage_mcm"]).iloc[-1]
        dead = ((vs.get("deep") or {}).get("dead_mcm"))
        water_now = {"mcm": float(last.live_storage_mcm) + (float(dead) if dead else 0.0), "date": last.date,
                     "source": "CEA daily bulletin (live)" + (" + dead storage" if dead else ""), "kind": "Observed"}
    head = {"name": res.name, "river": res.river, "state": a.get("admin_unit"), "country": res.country,
            "year_built": a.get("year_dam"), "dam_height_m": a.get("dam_hgt_m"),
            "cap_source": a.get("cap_source"), "year_source": a.get("year_source"), "lon": res.lon, "lat": res.lat,
            "original_mcm": orig, "lost_mcm": lost, "lost_kind": "Modelled" if lost else None, "survey_check": sed.get("survey_check"),
            "lost_range": [sed.get("loss_now_lo_mcm"), sed.get("loss_now_hi_mcm")], "water_now": water_now,
            "lost_model_mcm": sed.get("loss_model_mcm") if sed.get("loss_capped") else None,
            "latest_area": _latest_area(rid, water),
            "latest_level": None if levels is None or not len(levels) else
            {"m": float(levels.iloc[-1].level_m), "date": levels.iloc[-1].date, "source": levels.iloc[-1].source}}
    return ok({"rid": rid, "head": head, "analysed": summary is not None,
               "updated": (summary or {}).get("updated"),
               "availability": (summary or {}).get("availability"),
               "trust": validate.trust(rid) if summary else [],
               "has": {k: store.exists(rid, k) for k in ("depth_info", "sediment", "bed_change", "forecast",
                                                          "catchment", "basin3d")},
               "outline": res.polygon.simplify(0.0003).__geo_interface__ if res.polygon is not None else None})


def water(req: Request):
    rid = req.path_params["rid"]
    w = store.read_df(rid, "water", ["date"])
    lv = store.read_df(rid, "levels", ["date"])
    off = store.read_df(rid, "official_daily", ["date"])
    sh = store.read_df(rid, "shore_levels", ["date"])
    return ok({"area": _records(w, ["date", "sensor", "area_km2", "clear_frac", "usable", "outlier"]),
               "levels": _records(lv, ["date", "level_m", "source"]),
               "official": _records(off, ["date", "level_m", "live_storage_mcm", "frl_m", "mddl_m"]),
               "history": _records(sh, ["date", "level_cal_m", "level_lo_m", "level_hi_m", "sensor"]),
               "history_check": store.read_json(rid, "shore_levels_check")})


def _official_area(rid: str) -> dict | None:
    """Water area implied by the official daily storage table: the slope of live storage against level
    (1 MCM per metre = 1 km2). An independent look at the same curve the satellites measure."""
    off = store.read_df(rid, "official_daily", ["date"])
    if off is None or "live_storage_mcm" not in off:
        return None
    off = off.dropna(subset=["level_m", "live_storage_mcm"])
    off = off[off.live_storage_mcm > 0]
    if len(off) < 200 or off.level_m.nunique() < 30:
        return None
    lo, hi = off.level_m.quantile([0.02, 0.98])
    c = np.polyfit(off.level_m, off.live_storage_mcm, 3)
    z = np.linspace(lo, hi, 30)
    a = np.polyval(np.polyder(c), z)
    if (a <= 0).any():
        return None
    return {"points": [[float(x), float(y)] for x, y in zip(z, a)], "days": int(len(off)),
            "source": "CEA daily bulletin (slope of live storage against level)"}


def storage(req: Request):
    rid = req.path_params["rid"]
    pairs = store.read_df(rid, "pairs", ["date"])
    curves = store.read_json(rid, "curves") or []
    for c in curves:                                    # sample each fitted area-level curve for drawing
        z = np.linspace(c["zmin"], c["zmax"], 40)
        c["points"] = [[float(x), float(np.polyval(c["coef"], x))] for x in z]
    return ok({"pairs": _records(pairs, ["date", "level_m", "area_km2", "sensor"]), "curves": curves,
               "official_area": _official_area(rid),
               "change": _records(store.read_df(rid, "capacity_change")),
               "series": _records(store.read_df(rid, "storage_series", ["date"])),
               "validation": store.read_json(rid, "validation_survey"),
               "depth": store.read_json(rid, "depth_info"), "levels_info": store.read_json(rid, "levels_info")})


def geo(req: Request):
    """Everything for the overview map that is already saved (no Earth Engine)."""
    from shapely.geometry import mapping, shape
    rid = req.path_params["rid"]
    res = _res(rid)
    if res is None:
        return err("unknown reservoir")
    out = {"outline": res.polygon.simplify(0.0003).__geo_interface__ if res.polygon is not None else None,
           "dam": [res.lon, res.lat], "dam_height_m": res.attrs.get("dam_hgt_m"),
           "inlets": store.read_json(rid, "inlets") or [],
           "dam_wall": (store.read_json(rid, "dam_wall") or {}).get("geojson"),
           "water_now": store.read_json(rid, "water_now"), "catchment": None, "upstream": [],
           "view": (store.read_json(rid, "basin3d") or {}).get("view_bounds"), "photo": None}
    b3 = store.read_json(rid, "basin3d") or {}
    if b3.get("bounds") and (store.folder(rid) / "basin3d_photo.jpg").exists():
        out["photo"] = {"url": f"/api/r/{rid}/hero-photo", "bounds": b3["bounds"]}
    c = store.read_json(rid, "catchment")
    if c and c.get("geojson"):
        g = shape(c["geojson"]).simplify(0.002, preserve_topology=True)
        out["catchment"] = {"geojson": mapping(g), "area_km2": c.get("area_km2"), "bounds": list(g.bounds)}
    ups = store.read_df(rid, "upstream_dams")
    out["upstream"] = _records(ups, ["display_name", "cap_mcm", "year_dam", "lon", "lat"])
    if out["view"] is None and res.polygon is not None:
        out["view"] = list(res.polygon.bounds)
    return ok(out)


def depth_overlay(req: Request):
    from ris import map3d
    rid = req.path_params["rid"]
    o = memo(("depth", rid), lambda: map3d.depth_overlay(rid))
    if not o:
        return err("no depth map yet")
    info = store.read_json(rid, "depth_info") or {}
    from ris.depthmap import DEPTH_PALETTE
    return ok({**o, "info": info, "palette": DEPTH_PALETTE}, cache=600)


def _sed(rid: str):
    from ris import scene
    res = _res(rid)
    return scene.model(res) if res else None


def sediment(req: Request):
    from ris import scene
    rid = req.path_params["rid"]
    sed = _sed(rid)
    if not sed:
        a = (_res(rid).attrs if _res(rid) else {})
        if store.exists(rid, "depth_info") and not a.get("year_dam"):
            return err("No official record of when this dam was built was found, so its silt cannot be estimated honestly")
        return err("Needs a depth map, and the dam's capacity and catchment")
    year = int(req.query_params.get("year", sed["now_year"]))
    style = req.query_params.get("style", "heat")
    out = {"meta": sed, "year": year, "loss_mcm": scene.loss_at(sed, year), "end": scene.FUTURE_END}
    if style == "heat":
        out["overlay"] = memo(("heat", rid, year), lambda: scene.sediment_overlay(rid, sed, year))
        out["palette"] = scene.HEAT_PALETTE
    else:
        out["cells"] = memo(("cells", rid, year), lambda: scene.hotspot_cells(rid, sed, year))
        out["palette"] = scene.SED_PALETTE
    series = [{"year": y, "loss_mcm": scene.loss_at(sed, y)} for y in range(int(sed["year_built"]), scene.FUTURE_END + 1)]
    out["series"] = series
    return ok(out)


def measured(req: Request):
    from ris.bedmap import cell_polygon
    rid = req.path_params["rid"]
    bc = store.read_json(rid, "bed_change")
    cells = store.read_df(rid, "bed_cells")
    if not bc or cells is None or not len(cells):
        return err("no measured bed change yet")
    size = float(bc.get("cell_size_m") or 300)
    feats = [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [cell_polygon(r["lon"], r["lat"], size * 0.9)]},
              "properties": {"dz": r["dz_m"], "cls": r["class"]}} for r in cells.dropna(subset=["dz_m"]).to_dict("records")]
    return ok({"summary": bc, "cells": {"type": "FeatureCollection", "features": feats}})


def forecast(req: Request):
    rid = req.path_params["rid"]
    return ok({"forecast": store.read_json(rid, "forecast"), "sediment": store.read_json(rid, "sediment")})


def methods(req: Request):
    rid = req.path_params["rid"]
    s = store.read_json(rid, "summary") or {}
    files = sorted(p.name for p in store.folder(rid).iterdir() if p.suffix in (".csv", ".json"))
    return ok({"steps": s.get("steps"), "updated": s.get("updated"), "files": files,
               "recommendations": s.get("recommendations")})


def download(req: Request):
    rid, name = req.path_params["rid"], req.path_params["name"]
    p = store.folder(rid) / name
    if p.suffix not in (".csv", ".json") or not p.exists() or p.parent != store.folder(rid):
        return err("no such file")
    return FileResponse(p, filename=f"{rid}_{name}")


def photo_img(req: Request):
    """The saved photo of one day (made by ris.water.day_photo)."""
    rid, sensor, day = req.path_params["rid"], req.path_params["sensor"], req.path_params["day"]
    if len(day) != 10 or not sensor.isalnum():
        return err("bad request", 400)
    p = store.folder(rid) / "photos" / f"{day}_{sensor}.png"
    if not p.exists():
        return err("no photo")
    if req.query_params.get("fade"):                 # overview map: only the lake and a strip around it
        try:
            p = _faded_photo(rid, p)
        except Exception:  # noqa: BLE001 - fall back to the full photo
            pass
    return FileResponse(p, headers={"cache-control": "public, max-age=604800"})


FADE_KEEP_M, FADE_OVER_M = 600, 1500


def _faded_photo(rid: str, p):
    """The day photo, see-through away from the lake: fully shown over the possible-water zone (full level) plus
    FADE_KEEP_M, then fading out over FADE_OVER_M, so it blends into the base map instead of sitting on it as a
    square. Saved next to the photo (<day>_<sensor>_fade.png)."""
    import json
    from PIL import Image, ImageDraw
    from scipy import ndimage
    from shapely.geometry import shape
    out = p.with_name(p.stem + "_fade.png")
    if out.exists() and out.stat().st_mtime >= p.stat().st_mtime:
        return out
    meta = json.loads(p.with_suffix(".json").read_text())
    zone = (store.read_json(rid, "zone") or {}).get("geojson") or (store.read_json(rid, "water_now") or {}).get("geojson")
    if not zone:
        return p
    im = Image.open(p).convert("RGBA"); W, H = im.size
    (x0, y0), (x1, y1), _, (x3, y3) = meta["corners"]          # top-left, top-right, bottom-right, bottom-left
    A = np.array([[x1 - x0, x3 - x0], [y1 - y0, y3 - y0]])      # lon/lat = TL + A @ (u, v), u, v in 0..1
    Ainv = np.linalg.inv(A)

    def px(coords):
        uv = (Ainv @ (np.asarray(coords, float) - [x0, y0]).T).T
        return [(float(u * W), float(v * H)) for u, v in uv]
    mask = Image.new("L", (W, H), 0); d = ImageDraw.Draw(mask)
    g = shape(zone).buffer(0)
    for part in getattr(g, "geoms", [g]):
        d.polygon(px(part.exterior.coords), fill=255)
        for hole in part.interiors:
            d.polygon(px(hole.coords), fill=0)
    inside = np.asarray(mask) > 0
    if not inside.any():
        return p
    dist_m = ndimage.distance_transform_edt(~inside) * float(meta.get("res_m") or 10)
    a = np.clip(1 - (dist_m - FADE_KEEP_M) / FADE_OVER_M, 0, 1)
    rgba = np.asarray(im).copy()
    rgba[..., 3] = (rgba[..., 3] * a).astype(np.uint8)
    Image.fromarray(rgba).save(out, optimize=True)
    return out


def hero_photo(req: Request):
    """The reservoir's own cloud-free Sentinel-2 photo (built with the 3D scene), for the page header."""
    p = store.folder(req.path_params["rid"]) / "basin3d_photo.jpg"
    if not p.exists():
        return err("no photo")
    return FileResponse(p, headers={"cache-control": "public, max-age=86400"})


# ------------------------------------------------------------------------------------------ 3D pages
def view3d(req: Request):
    from ris import scene, viewer3d
    rid, mode = req.path_params["rid"], req.path_params["mode"]
    if mode == "sheet":                              # survey-style sheet filled by the models (ris/survey_sheet.py)
        from ris import survey_sheet
        res = _res(rid)
        page = memo(("sheet", rid), lambda: survey_sheet.build(res)) if res else None
        return HTMLResponse(page or "<p style='font-family:sans-serif;color:#8fa3aa'>Needs a depth map and a silt estimate.</p>")
    if mode == "bed":
        data = memo(("grid", rid, 0), lambda: viewer3d.grids(rid, None))
        if not data:
            return HTMLResponse("<p style='font-family:sans-serif;color:#8fa3aa'>No depth map yet.</p>")
        lv = store.read_df(rid, "levels", ["date"])
        dz = data["datum_offset_m"] or 0.0
        level = float(lv.sort_values("date").level_m.iloc[-1]) + dz if lv is not None and len(lv) else data["frl"]
        return HTMLResponse(viewer3d.html(data, "bed", data["auto_exag"], level=min(level, data["frl"]),
                                          height=int(req.query_params.get("h", 600))))
    sed = _sed(rid)
    if not sed:
        return HTMLResponse("<p style='font-family:sans-serif;color:#8fa3aa'>No sediment model yet.</p>")
    data = memo(("grid", rid, 1), lambda: viewer3d.grids(rid, sed))
    built, now = int(sed["year_built"]), int(sed["now_year"])
    events = [{"year": built, "kind": "built", "short": "B", "label": f"Dam built {built}"},
              {"year": now, "kind": "today", "short": "T", "label": f"Today {now}"}]
    if sed.get("anchor"):
        y = int(sed["anchor"]["year"])
        events.append({"year": y, "kind": "survey", "short": "S",
                       "label": f"CWC survey {y}: {float(sed['anchor']['loss_mcm']):,.0f} MCM lost"})
    orig = float(sed["original_mcm"]) if sed.get("original_mcm") else None
    if orig and sed["rate_mcm_yr"] > 0 and built + 0.5 * orig / sed["rate_mcm_yr"] <= scene.FUTURE_END:
        events.append({"year": int(built + 0.5 * orig / sed["rate_mcm_yr"]), "kind": "half", "short": "½",
                       "label": "Half the storage gone"})
    years = {"built": built, "now": now, "end": scene.FUTURE_END, "rate": sed["rate_mcm_yr"], "original": orig,
             "loss_now": scene.loss_at(sed, now), "events": events}
    return HTMLResponse(viewer3d.html(data, "timeline", data["auto_exag"], years=years,
                                      height=int(req.query_params.get("h", 860))))


# ------------------------------------------------------------------------------------------ jobs
JOBS: dict[str, dict] = {}


def _run_job(rid: str, kind: str):
    from ris import pipeline, scene
    job = JOBS[rid]
    try:
        res = _res(rid)
        if kind == "analyse":
            def progress(frac, msg=""):
                job.update(progress=float(frac), message=str(msg))
            pipeline.run(res, progress=lambda f, m="": progress(0.85 * f, m))
            if rid.startswith(("gdw-", "osm-")):
                # then everything the pages need: depth map (3D), laser checks, sediment model, trust table
                progress(0.88, "Building the depth map, sediment model and checks")
                import importlib.util
                spec = importlib.util.spec_from_file_location("finish_all", ROOT / "scripts" / "finish_all.py")
                fa = importlib.util.module_from_spec(spec); spec.loader.exec_module(fa)
                row = fa.finish(int(rid.split("-")[1]) if rid.startswith("gdw-") else res, force=False, with_bedmap=False)
                if "re-run" in str(row.get("status", "")):
                    raise RuntimeError(row["status"])
        elif kind == "catchment":
            job["message"] = "Tracing the catchment"
            pipeline.run(res, steps=["catchment"])
        elif kind == "water_now":
            job["message"] = "Outlining today's water"
            scene.water_now(res, refresh=True)
        elif kind == "dam_wall":
            scene.dam_wall(res, refresh=True)
        elif kind.startswith("compare"):
            from ris import monitor
            job["message"] = "Outlining the water on the past image and comparing"
            monitor.compare_back(res, int(kind[7:]))
        elif kind == "monitor":
            from ris import monitor
            monitor.check(res, progress=lambda f, m="": job.update(progress=float(f), message=str(m)))
        job.update(state="done", progress=1.0, message="Done")
    except Exception as e:  # noqa: BLE001
        job.update(state="failed", message=f"{type(e).__name__}: {e}", trace=traceback.format_exc()[-1500:])
    finally:
        _pending(rid, kind, add=False)


# running jobs are listed on disk, so a server restart picks them up again instead of losing them
PENDING = ROOT / "data" / "jobs_pending.json"
_PLOCK = threading.Lock()


def _pending(rid: str, kind: str, add: bool) -> None:
    import json
    with _PLOCK:
        cur = json.loads(PENDING.read_text()) if PENDING.exists() else []
        cur = [j for j in cur if not (j[0] == rid and j[1] == kind)] + ([[rid, kind]] if add else [])
        PENDING.write_text(json.dumps(cur))


def _resume_jobs() -> None:
    import json
    if not PENDING.exists():
        return
    for rid, kind in json.loads(PENDING.read_text()):
        if store.read_json(rid, "reservoir"):
            JOBS[rid] = {"rid": rid, "kind": kind, "state": "running", "progress": 0.0,
                         "message": "Resuming after a server restart", "started": time.time()}
            threading.Thread(target=_run_job, args=(rid, kind), daemon=True).start()


async def start_job(req: Request):
    rid, kind = req.path_params["rid"], req.path_params["kind"]
    if kind not in ("analyse", "catchment", "water_now", "dam_wall", "monitor") and kind not in COMPARE_KINDS:
        return err("unknown job", 400)
    if JOBS.get(rid, {}).get("state") == "running":
        return ok(JOBS[rid])
    JOBS[rid] = {"rid": rid, "kind": kind, "state": "running", "progress": 0.0, "message": "Starting",
                 "started": time.time()}
    _pending(rid, kind, add=True)
    threading.Thread(target=_run_job, args=(rid, kind), daemon=True).start()
    return ok(JOBS[rid])


def job(req: Request):
    return ok(JOBS.get(req.path_params["rid"], {"state": "none"}))


def index(_: Request):
    return FileResponse(WEB / "index.html")


# ------------------------------------------------------------------------------------------ live (daily bulletins)
LIVE = {"state": "idle", "checked": None, "latest": None, "error": None}
LIVE_EVERY_S = 6 * 3600


def _cea_name(rid: str) -> str | None:
    info = (store.read_json(rid, "levels_info") or {}).get("sources", {}).get("CEA official", {})
    return info.get("name") if info.get("status") == "ok" else None


def refresh_live() -> None:
    """Fetch the newest CEA daily bulletins and update each analysed reservoir's official record."""
    from datetime import timedelta

    from ris import official
    LIVE["state"] = "fetching"
    try:
        official.download(start=date.today() - timedelta(days=14), workers=2)
        t = official.build_table()
        LIVE["latest"] = str(t.date.max().date()) if len(t) else None
        for d in sorted(store.RESULTS_DIR.glob("gdw-*")):
            name = _cea_name(d.name)
            if name:
                s = official.series(name)
                if len(s):
                    store.write_df(d.name, "official_daily", s)
        LIVE.update(state="ok", error=None)
    except Exception as e:  # noqa: BLE001 - a failed fetch keeps yesterday's data
        LIVE.update(state="failed", error=f"{type(e).__name__}: {str(e)[:160]}")
    try:   # CWC weekly bulletins (gauge levels of ~160 reservoirs, every Thursday)
        from ris import cwcweekly
        if not _cwc_downloading():
            LIVE["cwc_weekly"] = cwcweekly.refresh()
    except Exception as e:  # noqa: BLE001 - keeps last week's record
        LIVE["cwc_weekly"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    try:   # daily rain -> river flow -> mud coming in, for every reservoir (free, small requests)
        from ris import inflow
        LIVE["inflow"] = inflow.refresh_all(max_new=10)
    except Exception as e:  # noqa: BLE001 - keeps yesterday's record
        LIVE["inflow"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    LIVE["checked"] = time.time()


def _cwc_downloading() -> bool:
    """True while the one-off archive download (scripts/cwc_weekly.py) is still going."""
    log = ROOT / "data" / "benchmark" / "cwc_weekly.log"
    return log.exists() and "CWC-WEEKLY DONE" not in log.read_text(encoding="utf-8", errors="ignore")


def _live_loop() -> None:
    while True:
        refresh_live()
        time.sleep(LIVE_EVERY_S)


# ------------------------------------------------------------------ new satellite images (daily)
MONITOR = {"state": "idle", "last": None, "error": None}
MONITOR_EVERY_S = 5 * 3600
MONITOR_FILE = ROOT / "data" / "monitor_state.json"


def _monitor_loop() -> None:
    """Every 5 hours, look for new Sentinel-2 / Landsat images over every analysed reservoir (the same update the
    app starts when it is opened, see sync)."""
    import json
    time.sleep(600)                                   # let the server settle first
    while True:
        last = json.loads(MONITOR_FILE.read_text()) if MONITOR_FILE.exists() else {}
        MONITOR["last"] = last or None
        if time.time() - float(last.get("t", 0)) >= MONITOR_EVERY_S:
            _start_sync(None, force=True)
        time.sleep(300)


# ------------------------------------------------------------------ update everything when the app is opened
# Opening the app starts one update of every dam: new satellite images (water, level, storage), the official
# bulletins, and rain / river flow / mud. The dam on screen is done first. A dam checked in the last SYNC_GAP_S is
# skipped, so reopening the app a minute later does not redo the work; there is nothing newer to find that soon.
SYNC = {"state": "idle", "done": 0, "total": 0, "message": None, "started": None, "finished": None, "updated": []}
SYNC_GAP_S = 30 * 60
_SYNC_LOCK = threading.Lock()
_SYNC_FIRST: list = []


def _checked_ago(rid: str) -> float:
    from datetime import datetime
    c = (store.read_json(rid, "monitor") or {}).get("checked")
    try:
        return time.time() - datetime.fromisoformat(c).timestamp() if c else 1e12
    except ValueError:
        return 1e12


def _sync_run(gap: float) -> None:
    import json
    from ris import monitor
    t0 = time.time()
    ids = [r for r in sorted(store.processed_ids()) if r.startswith("gdw-") and store.read_json(r, "summary")]
    todo = [r for r in ids if _checked_ago(r) >= gap]
    SYNC.update(state="running", done=0, total=len(todo), updated=[], started=t0, finished=None,
                message="Looking for new satellite images")
    live_done = False
    n_fail = 0
    while todo:
        rid = next((r for r in _SYNC_FIRST if r in todo), todo[0])   # the dam on screen goes first
        todo.remove(rid)
        if rid in _SYNC_FIRST:
            _SYNC_FIRST.remove(rid)
        if JOBS.get(rid, {}).get("state") != "running":
            try:
                st = monitor.check(_res(rid))
                if st.get("new_usable"):
                    SYNC["updated"].append(rid)
            except Exception:  # noqa: BLE001 - one dam failing must not stop the round
                n_fail += 1
        SYNC["done"] += 1
        SYNC["message"] = f"Checked {SYNC['done']} of {SYNC['total']} dams for new satellite images"
        if not live_done:                              # bulletins and river flow right after the first dam
            live_done = True
            if LIVE.get("state") != "fetching" and time.time() - float(LIVE.get("checked") or 0) >= gap:
                SYNC["message"] = "Fetching the latest official bulletins, rain and river flow"
                refresh_live()
    if not live_done and LIVE.get("state") != "fetching" and time.time() - float(LIVE.get("checked") or 0) >= gap:
        refresh_live()
    out = {"checked": SYNC["total"], "updated": len(SYNC["updated"]), "failed": n_fail,
           "seconds": round(time.time() - t0), "finished": time.strftime("%Y-%m-%dT%H:%M:%S")}
    MONITOR_FILE.write_text(json.dumps({**out, "t": t0}))
    MONITOR.update(state="ok", last=out, error=None)
    SYNC.update(state="done", finished=time.time(),
                message=f"Up to date: {SYNC['total']} dams checked, {len(SYNC['updated'])} with new images")


def _start_sync(first: str | None, force: bool = False) -> None:
    if first and first not in _SYNC_FIRST:
        _SYNC_FIRST.insert(0, first)
    if not _SYNC_LOCK.acquire(blocking=False):         # already running: the dam asked for jumps the queue
        return

    def work():
        try:
            _sync_run(0 if force else SYNC_GAP_S)
        except Exception as e:  # noqa: BLE001
            SYNC.update(state="failed", message=f"Update failed: {type(e).__name__}: {str(e)[:160]}", finished=time.time())
        finally:
            _SYNC_LOCK.release()
    threading.Thread(target=work, daemon=True).start()


async def sync(req: Request):
    """POST: start the update (the app does this when it opens, and when a dam is opened). GET: its progress."""
    if req.method == "POST":
        first = req.query_params.get("first")
        _start_sync(first if first and first.startswith("gdw-") else None)
    return ok({k: v for k, v in SYNC.items()})


def _next_check() -> str | None:
    import json
    from datetime import datetime
    if MONITOR.get("state") == "running":
        return "running"
    last = json.loads(MONITOR_FILE.read_text()) if MONITOR_FILE.exists() else {}
    if not last.get("t"):
        return None
    return datetime.fromtimestamp(max(time.time(), float(last["t"]) + MONITOR_EVERY_S)).isoformat(timespec="seconds")


def monitor_status(_: Request):
    return ok({**MONITOR, "every_hours": MONITOR_EVERY_S // 3600, "next_check": _next_check()})


def _levels_on(rid: str, c: dict) -> dict:
    """Water level on the two compared dates (nearest reading within 3 days), so the map can be read
    against the gauge: a bigger yellow band should go with a bigger drop in level."""
    lv = store.read_df(rid, "levels", ["date"])
    out = {}
    if lv is None or lv.empty:
        return out
    for side in ("from", "to"):
        d = c.get(f"{side}_date")
        if not d:
            continue
        gap = (lv.date - pd.Timestamp(d)).abs()
        i = gap.idxmin()
        if gap[i] <= pd.Timedelta(days=3):
            out[f"{side}_level_m"] = round(float(lv.level_m[i]), 2)
            out["level_source"] = str(lv.source[i])
    return out


COMPARE_KINDS = {f"compare{m}" for m in (1, 3, 6, 12, 18, 24, 30)}


def compare_one(req: Request):
    """Saved difference map against ``months`` earlier, if it is up to date ({"available": None} if not built)."""
    rid, months = req.path_params["rid"], req.path_params["months"]
    c = store.read_json(rid, f"water_compare_{months}")
    now = store.read_json(rid, "water_now") or {}
    if c and (not c.get("available") or c.get("to_date") == now.get("date")):
        old = store.read_json(rid, f"outline_{c.get('from_date')}_{c.get('from_sensor')}") if c.get("available") else None
        return ok({**c, **(_levels_on(rid, c) if c.get("available") else {}),
                   "from_geojson": (old or {}).get("geojson"), "to_geojson": now.get("geojson")})
    return ok({"available": None, "months": months})


PHOTOS: dict = {}
PHOTO_TTL_S = 30 * 24 * 3600    # saved photos do not expire


def photo(req: Request):
    """True-colour tile link for the satellite image of one day (for the side-by-side map)."""
    from ris import gee, water as wmod
    rid, sensor, day = req.path_params["rid"], req.query_params.get("sensor", ""), req.query_params.get("date", "")
    if sensor not in wmod.SENSORS or len(day) != 10:
        return err("sensor and date needed", 400)
    key = (rid, sensor, day)
    hit = PHOTOS.get(key)
    if hit and time.time() - hit[0] < PHOTO_TTL_S:
        return ok(hit[1])
    res = _res(rid)
    if res is None:
        return err("unknown reservoir")
    try:
        ph = wmod.day_photo(res, sensor, day)
    except Exception as e:  # noqa: BLE001
        return err(f"satellite photo not available: {type(e).__name__}", 503)
    out = {"url": f"/api/r/{rid}/photo-img/{sensor}/{day}", "coordinates": ph["corners"], "date": day, "sensor": sensor}
    PHOTOS[key] = (time.time(), out)
    return ok(out)


def monitor_one(req: Request):
    """Latest check for one reservoir and the change between its last two clear images."""
    rid = req.path_params["rid"]
    ch = store.read_json(rid, "water_change")
    if ch:
        ch = {**ch, **_levels_on(rid, ch), "from_geojson": (store.read_json(rid, "water_prev") or {}).get("geojson"),
              "to_geojson": (store.read_json(rid, "water_now") or {}).get("geojson")}
    return ok({"state": store.read_json(rid, "monitor"), "change": ch,
               "history": store.read_json(rid, "water_change_history") or [],
               "every_hours": MONITOR_EVERY_S // 3600, "next_check": _next_check()})


def live_india(_: Request):
    """Every reservoir in today's CEA bulletin: % full now and on the same day last year."""
    from ris import official

    def build():
        t = official.load_table()
        if t is None or not len(t):
            return {"available": False}
        t = t[(t.live_cap_frl_mcm > 0) & t.live_storage_mcm.notna() & (t.live_storage_mcm >= 0)]
        day = t.date.max()
        now = t[t.date == day].drop_duplicates("name").set_index("name")
        ly = t[(t.date >= day - pd.Timedelta(days=368)) & (t.date <= day - pd.Timedelta(days=362))]
        ly = ly.assign(off=(ly.date - (day - pd.Timedelta(days=365))).abs()).sort_values("off").drop_duplicates("name").set_index("name")
        rids = {}
        for d in store.RESULTS_DIR.glob("gdw-*"):
            n = _cea_name(d.name)
            if n:
                rids[n] = d.name
        rows = []
        for name, r in now.iterrows():
            share = float(min(r.live_storage_mcm / r.live_cap_frl_mcm, 1.2))
            prev = ly.loc[name] if name in ly.index else None
            rows.append({"name": name.title(), "share": share, "live_mcm": float(r.live_storage_mcm),
                         "cap_mcm": float(r.live_cap_frl_mcm), "rid": rids.get(name),
                         "last_year_share": None if prev is None else float(min(prev.live_storage_mcm / prev.live_cap_frl_mcm, 1.2))})
        both = [r for r in rows if r["last_year_share"] is not None]
        tot_now = sum(r["live_mcm"] for r in rows); cap = sum(r["cap_mcm"] for r in rows)
        ly_live = sum(r["last_year_share"] * r["cap_mcm"] for r in both)
        ly_cap = sum(r["cap_mcm"] for r in both)
        now_both = sum(r["live_mcm"] for r in both)
        return {"available": True, "date": day, "age_days": (pd.Timestamp(date.today()) - day).days,
                "reservoirs": len(rows), "live_mcm": tot_now, "cap_mcm": cap, "share": tot_now / cap if cap else None,
                "share_same_set": now_both / ly_cap if ly_cap else None,
                "last_year_share": ly_live / ly_cap if ly_cap else None,
                "rows": sorted(rows, key=lambda r: -r["share"]), "source": "CEA daily reservoir bulletin"}
    return ok(memo(("india-live", LIVE.get("checked")), build, ttl=1800))


MAJOR_KM2 = 10   # the map shows reservoirs this big with a measured outline: the ones the satellite can analyse well


def india_dams(req: Request):
    """GeoJSON of Indian dams in the catalogue enriched with live CEA levels, silt loss, and benchmark checks.
    Default: reservoirs of at least MAJOR_KM2 with an outline, plus any already analysed; ?scope=all for every dam in the catalogue."""
    from ris import links, official
    scope = "all" if req.query_params.get("scope") == "all" else "major"

    def build():
        cat = catalog.load_catalog()
        ind = cat[cat.country == "India"].copy()
        done = set(store.processed_ids())
        if scope == "major":   # big reservoirs, plus any smaller one that already has results
            ind = ind[((ind.area_skm >= MAJOR_KM2) & ind.has_polygon) | ("gdw-" + ind.gdw_id.astype(int).astype(str)).isin(done)]
        bench = {}
        if BENCH.exists():
            for b in pd.read_csv(BENCH).to_dict("records"):
                bench[int(b["gdw_id"])] = b

        # Live CEA snapshot keyed by gdw_id
        live_by_gid: dict[int, dict] = {}
        t = official.load_table()
        if t is not None and len(t):
            t = t[(t.live_cap_frl_mcm > 0) & t.live_storage_mcm.notna() & (t.live_storage_mcm >= 0)]
            if len(t):
                day = t.date.max()
                now = t[t.date == day].drop_duplicates("name").set_index("name")
                ly = t[(t.date >= day - pd.Timedelta(days=368)) & (t.date <= day - pd.Timedelta(days=362))]
                ly = ly.assign(off=(ly.date - (day - pd.Timedelta(days=365))).abs()).sort_values("off").drop_duplicates("name").set_index("name")
                cea_to_gid = {v["cea"]: k for k, v in links.LINKS.items() if v.get("cea")}
                for d in store.RESULTS_DIR.glob("gdw-*"):
                    n = _cea_name(d.name)
                    if n and d.name.startswith("gdw-"):
                        try:
                            cea_to_gid.setdefault(n, int(d.name.split("-", 1)[1]))
                        except ValueError:
                            pass
                for cea_name, gid in cea_to_gid.items():
                    if cea_name in now.index:
                        r = now.loc[cea_name]
                        share = float(min(r.live_storage_mcm / r.live_cap_frl_mcm, 1.2))
                        prev = ly.loc[cea_name] if cea_name in ly.index else None
                        ly_share = None if prev is None else float(min(prev.live_storage_mcm / prev.live_cap_frl_mcm, 1.2))
                        live_by_gid[gid] = {
                            "lv": round(100 * share, 1),
                            "ly": None if ly_share is None else round(100 * ly_share, 1),
                            "dy": None if ly_share is None else round(100 * (share - ly_share), 1),
                            "live_mcm": round(float(r.live_storage_mcm), 1),
                            "live_cap": round(float(r.live_cap_frl_mcm), 1),
                        }

        # Analysed metadata (sediment + depth) keyed by gdw_id
        ana_meta: dict[int, dict] = {}
        for rid in done:
            if not rid.startswith("gdw-"):
                continue
            try:
                gid = int(rid.split("-", 1)[1])
            except ValueError:
                continue
            sed = store.read_json(rid, "sediment") or {}
            vs = store.read_json(rid, "validation_survey") or {}
            orig = sed.get("original_mcm")
            lost = sed.get("loss_now_mcm")                     # our model; surveys are only checks
            loss_pct = round(100 * float(lost) / float(orig), 1) if orig and lost and float(orig) > 0 else None
            kind = "Modelled" if lost else None
            # newest water level (dam gauge, else satellite), rivers, last week's rain and this year's mud
            lvl = None
            for name, src in (("official_daily", "gauge"), ("cwc_weekly", "gauge (weekly)")):
                g = store.read_df(rid, name, ["date"])
                if g is not None and len(g) and g.level_m.notna().any():
                    r0 = g.dropna(subset=["level_m"]).iloc[-1]
                    lvl = {"m": round(float(r0.level_m), 2), "d": str(r0.date.date()), "s": src}
                    break
            satn = _satellite_now(rid, pd.Timestamp(lvl["d"]) if lvl else pd.Timestamp("1900-01-01"))
            if satn:
                lvl = {"m": round(satn["level_m"], 2), "d": str(pd.Timestamp(satn["date"]).date()), "s": "satellite"}
            inf = store.read_json(rid, "inflow") or {}
            idd = store.read_df(rid, "inflow_daily", ["date"]) if inf else None
            r7 = mud_y = mud_typ = None
            if idd is not None and len(idd):
                lastd = idd.date.max()
                rr = idd[idd.date > lastd - pd.Timedelta(days=7)].rain_mm
                r7 = round(float(rr.sum()), 1) if rr.notna().any() else None
                my = idd[idd.date.dt.year == lastd.year].mud_t
                mud_y = float(my.sum()) if my.notna().any() else None
                full = [y["mud_t"] for y in inf.get("years", []) if y.get("days", 0) >= 360 and y.get("mud_t") is not None]
                mud_typ = float(np.median(full)) if full else None
            from ris.rivers import unique_names
            rnames = unique_names(store.read_json(rid, "rivers") or [])
            ana_meta[gid] = {
                "wl": lvl["m"] if lvl else None, "wd": lvl["d"] if lvl else None, "ws": lvl["s"] if lvl else None,
                "r7": r7, "mud": None if mud_y is None else round(mud_y), "mudt": None if mud_typ is None else round(mud_typ),
                "rvs": ", ".join(rnames[:3]),
                "dp": int(store.exists(rid, "depth_info")),
                "sl": loss_pct,
                "lm": None if lost is None else round(float(lost), 1),
                "orig": None if orig is None else round(float(orig), 1),
                "lk": kind,
            }

        def _s(v):
            return "" if v is None or (isinstance(v, float) and math.isnan(v)) else str(v)

        def _f(v, d=1):
            if v is None:
                return None
            f = float(v)
            return None if math.isnan(f) or math.isinf(f) else round(f, d)

        landmarks = {367, 1666, 336, 1687, 334, 351, 326, 6951, 1895, 352, 1959, 315, 337}
        feats = []
        tot_cap = 0.0
        for r in ind.itertuples():
            gid = int(r.gdw_id)
            rid = f"gdw-{gid}"
            cap = _f(r.cap_mcm, 1)
            if cap:
                tot_cap += cap
            an = 1 if rid in done else 0
            am = ana_meta.get(gid, {})
            lv = live_by_gid.get(gid, {})
            bk = bench.get(gid, {})
            name = _s(r.display_name).split(" - ")[0]
            feats.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [round(float(r.lon), 4), round(float(r.lat), 4)]},
                "properties": {
                    "gid": gid, "rid": rid, "n": name, "rv": _s(r.river), "st": _s(r.admin_unit),
                    "yr": int(r.year_dam) if pd.notna(r.year_dam) else None,
                    "cap": cap, "h": _f(r.dam_hgt_m, 0), "use": _s(r.main_use),
                    "an": an, "dp": am.get("dp", 0),
                    "sl": am.get("sl"), "lm": am.get("lm"), "orig": am.get("orig") or cap, "lk": am.get("lk"),
                    "lv": lv.get("lv"), "ly": lv.get("ly"), "dy": lv.get("dy"),
                    "lmcm": lv.get("live_mcm"), "lcap": lv.get("live_cap"),
                    "df": _f(bk.get("difference_pct"), 1), "sy": int(bk["survey_year"]) if pd.notna(bk.get("survey_year")) else None,
                    "rk": 1 if gid in landmarks or (cap is not None and cap >= 3500) else 0,
                    "wl": am.get("wl"), "wd": am.get("wd"), "ws": am.get("ws"), "r7": am.get("r7"),
                    "mud": am.get("mud"), "mudt": am.get("mudt"), "rvs": am.get("rvs") or "",
                },
            })
        return {
            "summary": {
                "total_dams": len(feats),
                "total_cap_mcm": round(tot_cap),
                "analysed": sum(1 for f in feats if f["properties"]["an"]),
                "live": len(live_by_gid),
                "benchmarked": len(bench),
                "scope": scope, "min_km2": MAJOR_KM2,
            },
            "geojson": {"type": "FeatureCollection", "features": feats},
        }
    return ok(memo(("india-dams", scope, LIVE.get("checked")), build, ttl=1800), cache=600)


def laser(req: Request):
    from ris import validate
    rid = req.path_params["rid"]
    res = _res(rid)
    pts = memo(("laser", rid), lambda: validate.laser_points(res), ttl=6 * 3600) if res is not None else None
    if pts is None or not len(pts):
        return ok({"available": False})
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(float(r.lon), 5), round(float(r.lat), 5)]},
              "properties": {"h": round(float(r.h), 1), "d": r.date.strftime("%d %b %Y")}} for r in pts.itertuples()]
    return ok({"available": True, "points": int(pts.attrs.get("total", len(feats))), "shown": len(feats),
               "passes": int(pts.date.nunique()),
               "lo": float(pts.h.quantile(0.02)), "hi": float(pts.h.quantile(0.98)),
               "geojson": {"type": "FeatureCollection", "features": feats}})


def _sat_series(rid: str):
    """Levels from satellite photos alone: each clear photo's measured water area read off this reservoir's own
    measured area-level curve (latest era), only inside the range the curve was measured over - never
    extrapolated. Returns (DataFrame date/sensor/area_km2/level_m/level_pm_m, curve coefficients) or None."""
    w = store.read_df(rid, "water", ["date"])
    curves = store.read_json(rid, "curves") or []
    if w is None or not len(w) or not curves:
        return None
    if "usable" in w:
        w = w[w.usable.astype(str).str.lower() == "true"]
    w = w.dropna(subset=["area_km2"]).sort_values("date")
    c = curves[-1]
    z = np.linspace(c["zmin"], c["zmax"], 2001)
    a = np.polyval(c["coef"], z)
    if np.any(np.diff(a) <= 0):
        return None
    w = w[(w.area_km2 >= a[0]) & (w.area_km2 <= a[-1])]
    if not len(w):
        return None
    lvl = np.interp(w.area_km2.to_numpy(), a, z)
    slope = np.interp(lvl, z[1:], np.diff(a) / np.diff(z))
    rmse = float(c.get("rmse_km2") or 0)
    out = pd.DataFrame({"date": w.date.to_numpy(), "sensor": w.get("sensor", pd.Series([None] * len(w))).to_numpy(),
                        "area_km2": w.area_km2.to_numpy(), "level_m": lvl, "level_pm_m": rmse / np.maximum(slope, 1e-6)})
    return out.drop_duplicates("date", keep="last").reset_index(drop=True), c


def _satellite_now(rid: str, after) -> dict | None:
    """Level from the newest clear satellite photo taken after the last gauge reading (see _sat_series)."""
    got = _sat_series(rid)
    if not got:
        return None
    s, c = got
    s = s[s.date > after]
    if not len(s):
        return None
    r = s.iloc[-1]
    return {"date": r.date, "sensor": r.sensor, "area_km2": float(r.area_km2), "level_m": float(r.level_m),
            "level_pm_m": float(r.level_pm_m), "coef": c["coef"]}


def inflow(req: Request):
    """Daily rain on the catchment, river flow in and mud carried in (estimate; yearly total anchored)."""
    rid = req.path_params["rid"]
    info = store.read_json(rid, "inflow")
    d = store.read_df(rid, "inflow_daily", ["date"])
    if not info or d is None or not len(d):
        return ok({"available": False})
    cap = (store.read_json(rid, "depth_info") or {}).get("volume_mcm") or (store.read_json(rid, "sediment") or {}).get("original_mcm")
    return ok({"available": True, **{k: v for k, v in info.items() if k != "cells"}, "inlets": len(info.get("cells") or []),
               "capacity_mcm": cap, "days": _records(d, ["date", "rain_mm", "flow_m3s", "mud_t", "space_lost_m3"])})


def _side_rivers(rv: list, labels_: list) -> list:
    """Thinner lines for each river's big side rivers (scripts/audit/full_rivers.py), named after the river they join."""
    out = []
    for r, label in zip(rv, labels_):
        for b in r.get("branches") or []:
            up, main_up = b.get("upstream_km2"), r.get("upstream_km2")
            share = (r.get("share") or 1) * up / main_up if up and main_up else 0.05
            out.append({"type": "Feature", "geometry": b["geometry"],
                        "properties": {"name": f"Side river joining the {label}", "share": share, "upstream_km2": up,
                                       "no_flow": True, "branch": True}})
    return out


def rivers(req: Request):
    """The rivers feeding the reservoir, each with its line and its own numbers (water and mud it brings)."""
    rid = req.path_params["rid"]
    rv = store.read_json(rid, "rivers") or []
    d = store.read_df(rid, "inflow_daily", ["date"])
    info = store.read_json(rid, "inflow") or {}
    feats = []
    if d is None or not len(d):
        # No river-flow record for this dam: still draw the rivers (line, name, size), without numbers.
        from ris.rivers import labels
        for r, label in zip(rv, labels(rv)):
            props = {"name": label, "share": r.get("share"), "upstream_km2": r.get("upstream_km2"), "no_flow": True}
            feats.append({"type": "Feature", "geometry": r.get("geometry") or {"type": "Point", "coordinates": r["inlet"]},
                          "properties": props})
            feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": r["inlet"]},
                          "properties": {**props, "inlet": True}})
        feats = _side_rivers(rv, labels(rv)) + feats
        return ok({"type": "FeatureCollection", "features": feats, "available": bool(feats), "rain_7d_mm": None})
    last = d.dropna(subset=["flow_m3s"]).iloc[-1]
    this_year = d[d.date.dt.year == last.date.year]
    mud_all = (float(this_year.mud_t.sum()) or None) if this_year.mud_t.notna().any() else None
    rain7 = d[d.date > last.date - pd.Timedelta(days=7)].rain_mm
    from ris.rivers import labels
    for r, label in zip(rv, labels(rv)):
        k = r["index"]
        fq, fm = f"flow_{k}", f"mud_{k}"
        props = {"name": label, "share": r.get("share"), "upstream_km2": r.get("upstream_km2"),
                 "flow_now": float(last[fq]) if fq in d and pd.notna(last.get(fq)) else None,
                 "flow_typical": float(d[fq].median()) if fq in d else None,
                 "mud_now_t": float(last[fm]) if fm in d and pd.notna(last.get(fm)) else None,
                 "mud_year_t": float(this_year[fm].sum()) if fm in d and this_year[fm].notna().any() else None,
                 "mud_share": float(this_year[fm].sum()) / mud_all if fm in d and mud_all else None,
                 "date": str(last.date.date())}
        geom = r.get("geometry") or {"type": "Point", "coordinates": r["inlet"]}
        feats.append({"type": "Feature", "geometry": geom, "properties": props})
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": r["inlet"]}, "properties": {**props, "inlet": True}})
    feats = _side_rivers(rv, labels(rv)) + feats                      # side rivers first, so the main river draws on top
    return ok({"type": "FeatureCollection", "features": feats, "available": True,
               "rain_7d_mm": float(rain7.sum()) if rain7.notna().any() else None,
               "rain_today_mm": None if pd.isna(last.rain_mm) else float(last.rain_mm),
               "loss_source": info.get("loss_source")})


def live(req: Request):
    rid = req.path_params["rid"]
    off = store.read_df(rid, "official_daily", ["date"])
    source = "CEA daily reservoir bulletin"
    if off is None or not len(off):
        cw = store.read_df(rid, "cwc_weekly", ["date"])          # dam gauge, read once a week by CWC
        if cw is not None and len(cw):
            off = pd.DataFrame({"date": cw.date, "level_m": cw.level_m, "frl_m": cw.frl_m, "mddl_m": np.nan,
                                "live_storage_mcm": cw.live_bcm * 1000, "live_cap_frl_mcm": cw.live_cap_bcm * 1000})
            source = "CWC weekly reservoir bulletin"
        else:                                   # no gauge published: levels from the satellite photos alone
            got = _sat_series(rid)
            if not got or len(got[0]) < 2:
                return ok({"available": False, "service": LIVE})
            sat, c = got
            zlo = float(c["zmin"])
            vol = [float(np.trapezoid(np.polyval(c["coef"], zz), zz)) for zz in
                   (np.linspace(zlo, v, 100) for v in sat.level_m)]          # stored above the lowest level seen
            off = pd.DataFrame({"date": sat.date, "level_m": sat.level_m, "frl_m": np.nan, "mddl_m": np.nan,
                                "live_storage_mcm": vol, "live_cap_frl_mcm": np.nan})
            source = "Satellite photos (water area read off this reservoir's area-level curve)"
    off = off.dropna(subset=["level_m"]).sort_values("date")
    last = off.iloc[-1]
    day = last.date

    def on(days_back: int):
        t = day - pd.Timedelta(days=days_back)
        near = off[(off.date - t).abs() <= pd.Timedelta(days=3)]
        return None if not len(near) else near.iloc[(near.date - t).abs().argmin()]
    wk, yr = on(7), on(365)
    cap = last.get("live_cap_frl_mcm")
    full = float(last.live_storage_mcm) / float(cap) if cap and pd.notna(last.live_storage_mcm) and cap > 0 else None
    recent = off.drop_duplicates("date", keep="last")          # whole gauge record: the chart picks its own range
    sat = _satellite_now(rid, day)
    if sat:
        coef = sat.pop("coef")
        zz = np.linspace(float(last.level_m), sat["level_m"], 200)
        dv = float(np.trapezoid(np.polyval(coef, zz), zz))            # km2 x m = MCM, change since the gauge reading
        if pd.notna(last.get("live_storage_mcm")):
            sat["live_mcm"] = float(last.live_storage_mcm) + dv
            sat["share_full"] = sat["live_mcm"] / float(cap) if cap and cap > 0 else None
        sat["change_since_gauge_m"] = sat["level_m"] - float(last.level_m)
    return ok({"available": True, "date": day, "age_days": (pd.Timestamp(date.today()) - day).days,
               "level_m": float(last.level_m), "frl_m": last.get("frl_m"), "mddl_m": last.get("mddl_m"),
               "live_mcm": last.get("live_storage_mcm"), "live_cap_mcm": cap, "share_full": full,
               "week_change_m": None if wk is None else float(last.level_m - wk.level_m),
               "last_year_m": None if yr is None else float(yr.level_m),
               "last_year_share": None if yr is None or not cap or pd.isna(yr.live_storage_mcm)
               else float(yr.live_storage_mcm) / float(cap),
               "series": _records(recent, ["date", "level_m", "live_storage_mcm"]),
               "source": source, "service": LIVE, "satellite": sat})


routes = [
    Route("/api/benchmark", benchmark), Route("/api/search", search), Route("/api/reservoirs", reservoirs),
    Route("/api/open/{gid:int}", open_reservoir, methods=["POST"]),
    Route("/api/open-osm", open_osm, methods=["POST"]),
    Route("/api/r/{rid}", reservoir), Route("/api/r/{rid}/water", water), Route("/api/r/{rid}/storage", storage),
    Route("/api/r/{rid}/geo", geo), Route("/api/r/{rid}/depth-overlay", depth_overlay),
    Route("/api/r/{rid}/sediment", sediment), Route("/api/r/{rid}/measured", measured),
    Route("/api/r/{rid}/forecast", forecast), Route("/api/r/{rid}/live", live), Route("/api/r/{rid}/inflow", inflow), Route("/api/r/{rid}/rivers", rivers),
    Route("/api/r/{rid}/laser", laser), Route("/api/live/india", live_india), Route("/api/india/dams", india_dams), Route("/api/r/{rid}/methods", methods),
    Route("/api/r/{rid}/file/{name}", download), Route("/api/r/{rid}/monitor", monitor_one), Route("/api/r/{rid}/compare/{months:int}", compare_one), Route("/api/r/{rid}/photo", photo), Route("/api/r/{rid}/photo-img/{sensor}/{day}", photo_img), Route("/api/r/{rid}/hero-photo", hero_photo),
    Route("/api/monitor", monitor_status), Route("/api/sync", sync, methods=["GET", "POST"]),
    Route("/api/r/{rid}/jobs/{kind}", start_job, methods=["POST"]), Route("/api/r/{rid}/job", job),
    Route("/view/{rid}/{mode}", view3d),
    Mount("/static", StaticFiles(directory=WEB), name="static"),
    Route("/{path:path}", index),                 # the single-page app handles its own routes
]


class Revalidate:
    """Front-end files change during development: make browsers re-check them (ETag keeps it cheap)."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)

        async def send2(msg):
            if msg["type"] == "http.response.start":
                msg["headers"] = [*msg.get("headers", []), (b"cache-control", b"no-cache")]
            await send(msg)
        await self.app(scope, receive, send2)


@contextlib.asynccontextmanager
async def lifespan(_app):
    if os.environ.get("RIS_LIVE", "1") != "0":                  # RIS_LIVE=0 turns the bulletin fetch off
        threading.Thread(target=_live_loop, daemon=True).start()
    if os.environ.get("RIS_MONITOR", "1") != "0":               # RIS_MONITOR=0 turns the daily image check off
        threading.Thread(target=_monitor_loop, daemon=True).start()
    threading.Thread(target=_resume_jobs, daemon=True).start()
    yield


app = Starlette(routes=routes, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app = Revalidate(app)
