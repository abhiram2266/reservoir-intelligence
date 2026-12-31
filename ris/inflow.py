"""Daily inflow monitor: rain on the catchment -> river flow into the reservoir -> mud carried in -> space lost.

Free sources, no key, no Earth Engine (so it can run every day for every reservoir):
* Rain: Open-Meteo's weather model for the last 92 days (averaged over MAX_RAIN_POINTS points inside the
  catchment); older days from the CHIRPS catchment record (rainfall step) where it exists.
* River flow: GloFAS v4 river discharge via the Open-Meteo flood API, at each river inlet (snapped to the
  river cell of the 5 km GloFAS grid near the inlet), summed over inlets.
* Mud: a sediment rating curve, mud(t/day) = a * Q^b (the standard way to turn river flow into sediment
  load). The exponent b = RATING_B is the typical value for Indian rivers; the factor a is set so that the
  yearly total equals the space this reservoir is losing per year (sediment.json: our own silt estimate, never the dam's
  boat survey) - the yearly amount is anchored, the daily split follows the river flow.
* Space lost: mud trapped (Brune trap efficiency) / dry density of settled mud.

Everything here is labelled an estimate: the daily split is modelled, only the yearly total is anchored.
"""
from __future__ import annotations

import time
from datetime import date, timedelta

import numpy as np
import pandas as pd
import requests

from . import store
from .config import USER_AGENT

FORECAST = "https://api.open-meteo.com/v1/forecast"
FLOOD = "https://flood-api.open-meteo.com/v1/flood"
START = "2024-01-01"        # river-flow history kept short: the free service counts long requests as many calls
MAX_RAIN_POINTS = 5
SNAP_STEP = 0.05            # GloFAS grid spacing, degrees
SNAP_RADIUS = 2             # look 2 cells each way for the river
MIN_INLET_SHARE = 0.03      # inlets draining under 3 % of the catchment are left out
MIN_TRAP = 0.05             # below this the dam passes nearly all mud on: mud left blank (see mud())
RATING_B = 1.8              # sediment rating exponent (typical 1.5-2.2 for Indian monsoon rivers)
DRY_DENSITY_T_M3 = 1.2      # settled reservoir mud
HEAVY_MUD_PCT = 0.97        # a "mud event" day: top 3 % of daily mud


def _get(url: str, params: dict, tries: int = 4):
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    for k in range(tries):
        try:
            r = s.get(url, params=params, timeout=120)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 500, 502, 503):
                time.sleep(5 * (k + 1))
                continue
            raise RuntimeError(f"{url}: HTTP {r.status_code} {r.text[:200]}")
        except requests.RequestException:
            time.sleep(5 * (k + 1))
    raise RuntimeError(f"{url}: no answer")


def _as_list(j):
    return j if isinstance(j, list) else [j]


# ---- rain -------------------------------------------------------------------------------------------
def rain_points(catch_geojson: dict, n: int = MAX_RAIN_POINTS) -> list[tuple[float, float]]:
    """Up to n points on a regular grid inside the catchment (at least its centre)."""
    from shapely.geometry import Point, shape
    poly = shape(catch_geojson)
    x0, y0, x1, y1 = poly.bounds
    for k in range(4, 40):
        xs, ys = np.linspace(x0, x1, k + 2)[1:-1], np.linspace(y0, y1, k + 2)[1:-1]
        pts = [(x, y) for x in xs for y in ys if poly.contains(Point(x, y))]
        if len(pts) >= n:
            idx = np.linspace(0, len(pts) - 1, n).round().astype(int)
            return [pts[i] for i in idx]
    c = poly.representative_point()
    return pts or [(c.x, c.y)]


def daily_rain(rid: str, points: list[tuple[float, float]], start: str, end: str) -> pd.DataFrame:
    """Mean daily rain (mm) on the catchment: the last 92 days from Open-Meteo (cheap, every day); older days
    from the CHIRPS catchment record when the rainfall step has made one (rain_daily)."""
    lat = ",".join(f"{p[1]:.4f}" for p in points)
    lon = ",".join(f"{p[0]:.4f}" for p in points)
    days = int(min(92, max(3, (date.today() - date.fromisoformat(start)).days + 1)))
    j = _get(FORECAST, {"latitude": lat, "longitude": lon, "daily": "precipitation_sum", "past_days": days,
                        "forecast_days": 1, "timezone": "Asia/Kolkata"})
    d = _mean_daily(j, "precipitation_sum")
    old = store.read_df(rid, "rain_daily", ["date"])
    if old is not None and len(old) and "rain_mm" in old:
        d = pd.concat([old[old.date < d.date.min()][["date", "rain_mm"]].rename(columns={"rain_mm": "v"}), d])
    d = d[(d.date >= pd.Timestamp(start)) & (d.date <= pd.Timestamp(end))]
    return d.rename(columns={"v": "rain_mm"})


def _mean_daily(j, var: str) -> pd.DataFrame:
    frames = [pd.DataFrame({"date": pd.to_datetime(x["daily"]["time"]), "v": x["daily"][var]}) for x in _as_list(j)]
    d = pd.concat(frames)
    return d.groupby("date", as_index=False).v.mean()


# ---- river flow -------------------------------------------------------------------------------------
def _cells_near(lon: float, lat: float) -> list[tuple[float, float, float]]:
    """GloFAS cells within SNAP_RADIUS of a point, each with its mean flow (m3/s) over the last 30 days."""
    off = np.arange(-SNAP_RADIUS, SNAP_RADIUS + 1) * SNAP_STEP
    cells = [(round(lon + dx, 3), round(lat + dy, 3)) for dx in off for dy in off]
    end = date.today() - timedelta(days=1)
    j = _get(FLOOD, {"latitude": ",".join(f"{c[1]:.3f}" for c in cells),
                     "longitude": ",".join(f"{c[0]:.3f}" for c in cells), "daily": "river_discharge",
                     "start_date": (end - timedelta(days=30)).isoformat(), "end_date": end.isoformat()})
    out = []
    for c, x in zip(cells, _as_list(j)):
        q = np.nanmean(np.array(x["daily"]["river_discharge"], dtype=float))
        # the API answers with the grid cell it used; two requests landing in one cell are one river
        out.append((round(x.get("longitude", c[0]), 3), round(x.get("latitude", c[1]), 3), float(q) if np.isfinite(q) else 0.0))
    return out


def snap_inlets(inlets: list[dict]) -> list[dict]:
    """River cell for each inlet. The biggest inlet takes the cell with the most flow near it; each smaller
    inlet takes the cell whose flow best matches its share of the catchment (flow grows with the area
    drained), never a cell already used - so a side stream is not snapped onto the main river."""
    inlets = sorted(inlets, key=lambda i: -(i.get("share_of_dam_catchment") or 0))
    # Inlets on the same river (one further up than the other) are nested: their shares add up past the whole
    # catchment. Keep the biggest first and add others only while the total stays within the catchment.
    kept, total = [], 0.0
    for i in inlets:
        sh = i.get("share_of_dam_catchment") or 0
        if not kept or total + sh <= 1.05:
            kept.append(i); total += sh
    inlets = kept
    used: set = set()
    out = []
    main_q = None
    for k, i in enumerate(inlets):
        share = i.get("share_of_dam_catchment") or 0
        cand = [c for c in _cells_near(i["lon"], i["lat"]) if (c[0], c[1]) not in used and c[2] > 0]
        if not cand:
            continue
        if k == 0:
            best = max(cand, key=lambda c: c[2])
            main_q = best[2] / max(share, 1e-3)          # flow of the whole catchment, by this inlet's share
        else:
            want = (main_q or 0) * share
            best = min(cand, key=lambda c: abs(np.log((c[2] + 1e-3) / (want + 1e-3))))
            if want > 0 and not 0.2 < best[2] / want < 5:   # nothing near looks like this stream: leave it out
                continue
        used.add((best[0], best[1]))
        out.append({"lon": best[0], "lat": best[1], "mean_flow_m3s": round(best[2], 2), "share": share,
                    "inlet_lon": i["lon"], "inlet_lat": i["lat"], "upstream_km2": i.get("upstream_km2")})
    return out


def daily_flow(cells: list[tuple[float, float]], start: str, end: str) -> pd.DataFrame:
    """River flow (m3/s, daily mean) at each inlet cell (flow_1, flow_2, ...) and their sum (flow_m3s)."""
    j = _get(FLOOD, {"latitude": ",".join(f"{c[1]:.3f}" for c in cells),
                     "longitude": ",".join(f"{c[0]:.3f}" for c in cells), "daily": "river_discharge",
                     "start_date": start, "end_date": end, "forecast_days": 0})
    d = None
    for k, x in enumerate(_as_list(j), 1):
        f = pd.DataFrame({"date": pd.to_datetime(x["daily"]["time"]),
                          f"flow_{k}": np.array(x["daily"]["river_discharge"], dtype=float)})
        d = f if d is None else d.merge(f, on="date", how="outer")
    cols = [c for c in d.columns if c.startswith("flow_")]
    d["flow_m3s"] = d[cols].sum(axis=1, min_count=1)
    return d


# ---- mud --------------------------------------------------------------------------------------------
def brune(capacity_mcm: float | None, inflow_mcm_yr: float | None) -> float:
    """Share of incoming mud a reservoir keeps (Brune 1953, median curve); 0.9 when unknown."""
    if not capacity_mcm or not inflow_mcm_yr or inflow_mcm_yr <= 0:
        return 0.9
    ci = capacity_mcm / inflow_mcm_yr
    return float(np.clip(1 - 0.05 / np.sqrt(ci), 0, 1)) if ci > 0 else 0.9


def mud(d: pd.DataFrame, loss_mcm_yr: float, trap: float) -> tuple[pd.DataFrame, float]:
    """Add daily mud (tonnes in) per river (mud_1, ...) and in all (mud_t), and space lost (m3). Each river's
    mud follows its own flow (a * Q^b); one factor a for the reservoir, set so a typical year's total equals
    the modelled yearly loss. Returns (table, a)."""
    rivers = sorted((c for c in d.columns if c.startswith("flow_") and c != "flow_m3s"), key=lambda c: int(c[5:]))
    if not rivers:
        rivers = ["flow_m3s"]
    shapes = {c: d[c].clip(lower=0).fillna(0) ** RATING_B for c in rivers}
    shape = sum(shapes.values())
    years = d.date.dt.year
    full = years.map(years.value_counts()) >= 360
    per_year = shape[full].groupby(years[full]).sum()
    typical = float(per_year.median()) if len(per_year) else float(shape.sum() / max(len(shape) / 365.25, 1))
    out = d.copy()
    if trap < MIN_TRAP:
        # the dam keeps almost none of the mud (small pond on a big river, or a barrage): the silt it loses
        # cannot tell how much mud passes, so mud is left blank rather than guessed; rain and flow stay
        for c in rivers:
            if c != "flow_m3s":
                out[f"mud_{c[5:]}"] = np.nan
        out["mud_t"] = np.nan
        out["space_lost_m3"] = np.nan
        return out, None
    tonnes_yr = loss_mcm_yr * 1e6 * DRY_DENSITY_T_M3 / trap      # mud that must come in to fill that space
    a = tonnes_yr / typical if typical > 0 else 0.0
    for c in rivers:
        if c != "flow_m3s":
            out[f"mud_{c[5:]}"] = a * shapes[c]
    out["mud_t"] = a * shape
    out["space_lost_m3"] = out.mud_t * trap / DRY_DENSITY_T_M3
    return out, a


def _sum_or_none(x: pd.Series):
    """Sum, or None when no value is known (no rain record for those days is not the same as no rain)."""
    return float(x.sum()) if x.notna().any() else None


# ---- whole reservoir -------------------------------------------------------------------------------
def build(rid: str, refresh_all: bool = False) -> dict | None:
    """Build or extend data/results/<rid>/inflow_daily.csv and inflow.json. None when the catchment or inlets
    are not known yet; with no yearly silt loss known, rain and flow are kept and mud is left blank."""
    catch = store.read_json(rid, "catchment") or {}
    inlets = [i for i in (store.read_json(rid, "inlets") or []) if (i.get("share_of_dam_catchment") or 0) >= MIN_INLET_SHARE]
    if not catch.get("geojson") or not inlets:
        return None
    info = store.read_json(rid, "inflow") or {}
    end = (date.today() - timedelta(days=1)).isoformat()
    old = None if refresh_all else store.read_df(rid, "inflow_daily", ["date"])
    start = START if old is None or not len(old) else (old.date.max() - pd.Timedelta(days=10)).date().isoformat()

    cells = info.get("cells") if info.get("cells") and not refresh_all else None
    if not cells:
        cells = snap_inlets(inlets)
        if not cells:
            return None
    pts = rain_points(catch["geojson"])
    rain = daily_rain(rid, pts, start, end)
    flow = daily_flow([(c["lon"], c["lat"]) for c in cells], start, end)
    new = rain.merge(flow, on="date", how="outer").sort_values("date")
    if old is not None and len(old):
        cols = ["date"] + [c for c in old.columns if c == "rain_mm" or c.startswith("flow_")]
        keep = old[cols]
        new = new.merge(keep, on="date", how="left", suffixes=("", "_old"))
        for c in cols[1:]:
            if c + "_old" in new:
                new[c] = new[c].fillna(new.pop(c + "_old")) if c in new else new.pop(c + "_old")
        d = pd.concat([keep[keep.date < pd.Timestamp(start)], new], ignore_index=True)
    else:
        d = new
    return _finish(rid, d, cells, len(pts), date.today().isoformat())


def rescale(rid: str) -> dict | None:
    """Redo the mud from the saved river flow after our silt estimate changed (no download)."""
    info, d = store.read_json(rid, "inflow"), store.read_df(rid, "inflow_daily", ["date"])
    if not info or d is None or not len(d):
        return None
    d = d[["date"] + [c for c in d.columns if c == "rain_mm" or c.startswith("flow_")]]
    return _finish(rid, d, info.get("cells"), info.get("rain_points"), info.get("updated"))


def _finish(rid: str, d: pd.DataFrame, cells, n_points, updated) -> dict:
    """Mud, events and yearly totals from daily rain and flow, tied to our own yearly silt estimate; saved."""
    sed = store.read_json(rid, "sediment") or {}
    rate = sed.get("rate_mcm_yr")          # no yearly silt loss known: rain and flow still kept, mud left blank
    if rate and sed.get("loss_capped") and sed.get("year_built") and sed.get("now_year", 0) > sed["year_built"]:
        rate = sed["loss_now_mcm"] / (sed["now_year"] - sed["year_built"])   # held to today's measured space
    inflow_mcm_yr = float(d.flow_m3s.mean() * 86400 * 365.25 / 1e6) if d.flow_m3s.notna().any() else None
    cap = (store.read_json(rid, "depth_info") or {}).get("volume_mcm") or sed.get("original_mcm")
    trap = brune(cap, inflow_mcm_yr)
    d, a = mud(d, float(rate), trap) if rate else mud(d, 0.0, 0.0)
    store.write_df(rid, "inflow_daily", d)

    thr = float(d.mud_t.quantile(HEAVY_MUD_PCT)) if d.mud_t.notna().any() else np.inf
    ev = d[d.mud_t >= thr]
    ev = ev.assign(gap=ev.date.diff().dt.days.fillna(99))
    events = []
    for _, g in ev.groupby((ev.gap > 3).cumsum()):
        events.append({"start": str(g.date.min().date()), "end": str(g.date.max().date()),
                       "mud_t": float(g.mud_t.sum()), "peak_flow_m3s": float(g.flow_m3s.max()),
                       "rain_mm": _sum_or_none(d[(d.date >= g.date.min() - pd.Timedelta(days=3)) & (d.date <= g.date.max())].rain_mm)})
    events.sort(key=lambda e: -e["mud_t"])
    yr = d.assign(y=d.date.dt.year).groupby("y").agg(rain_mm=("rain_mm", lambda x: x.sum(min_count=1)), mud_t=("mud_t", lambda x: x.sum(min_count=1)),
                                                      space_lost_m3=("space_lost_m3", lambda x: x.sum(min_count=1)), days=("date", "size"))
    out = {"updated": updated, "cells": cells, "rain_points": n_points,
           "inflow_mcm_yr": round(inflow_mcm_yr, 1) if inflow_mcm_yr else None, "trap_efficiency": round(trap, 3),
           "rating_b": RATING_B, "rating_a": a, "loss_mcm_yr": float(rate) if rate else None,
           "loss_source": sed.get("source"), "loss_kind": sed.get("kind"),
           "events": events[:12],
           "years": [{"year": int(y), **{k: (None if pd.isna(v) else float(v)) for k, v in r.items()}} for y, r in yr.iterrows()],
           "last_day": str(d.date.max().date())}
    store.write_json(rid, "inflow", out)
    return out


def refresh_all(max_new: int = 10, log=lambda m: None) -> dict:
    """Once a day: extend every reservoir that already has an inflow record (a few small requests each), then
    build up to max_new new ones. Stops quietly when the free service's daily allowance runs out."""
    done = new = skipped = 0
    stopped = None
    today = date.today().isoformat()
    rids = sorted(d.name for d in store.RESULTS_DIR.glob("gdw-*"))
    have = [r for r in rids if store.exists(r, "inflow")]
    todo = [r for r in rids if r not in have]
    for r in have + todo:
        first = r not in have
        if first and new >= max_new:
            break
        if not first and (store.read_json(r, "inflow") or {}).get("updated") == today:
            continue
        try:
            out = build(r)
        except RuntimeError as e:          # allowance used up (HTTP 429) or service down: try again later
            stopped = str(e)[:160]
            break
        except Exception as e:  # noqa: BLE001 - one reservoir's odd data must not stop the rest
            log(f"inflow {r}: skipped ({type(e).__name__}: {str(e)[:100]})")
            skipped += 1
            continue
        if out is None:
            skipped += 1
            continue
        if first:
            new += 1
        else:
            done += 1
        if not store.exists(r, "rivers"):
            try:
                from . import rivers
                rivers.build(r)
            except Exception:  # noqa: BLE001 - names/lines are extras; tried again next time
                pass
        log(f"inflow {r}: up to {out['last_day']}")
    return {"updated": done, "new": new, "skipped": skipped, "stopped": stopped,
            "with_record": len(have) + new, "reservoirs": len(rids)}
