"""Run the full analysis for one reservoir and save every result under data/results/<id>/.

Each step is independent where possible: if one fails (e.g. no water levels), the others still run and
the failure is recorded in summary.json with the reason. Re-running updates incrementally: satellite
images, rainfall and turbidity are only fetched from the last saved year onward.
"""
from __future__ import annotations

import math
import time
import traceback
from datetime import date, datetime
from typing import Any, Callable

import pandas as pd

from . import assess, bedmap, catchment, erosion, forecast, gee, levels, rainfall, storage, store, turbidity, water
from .catalog import Reservoir

Progress = Callable[[float, str], None]

STEPS = ["water", "levels", "storage", "catchment", "history", "erosion", "rainfall", "turbidity", "bedmap", "forecast"]


def _merge_incremental(old: pd.DataFrame | None, new: pd.DataFrame, from_year: int, keys: list[str]) -> pd.DataFrame:
    if old is None or old.empty:
        return new
    keep = old[old.date.dt.year < from_year]
    parts = [df for df in (keep, new) if df is not None and not df.empty]
    if not parts:
        return new
    out = pd.concat(parts).drop_duplicates(keys, keep="last").sort_values(keys).reset_index(drop=True)
    if "date" in out.columns:
        out["date"] = pd.to_datetime(out["date"])
    return out


class Run:
    def __init__(self, res: Reservoir, progress: Progress | None = None, full: bool = False):
        self.res, self.rid, self.full = res, res.id, full
        self.progress = progress or (lambda f, m: None)
        self.status: dict[str, dict[str, Any]] = {}
        self.ctx: dict[str, Any] = {}

    def _get(self, key: str, file: str, dates: bool = True):
        """Value from this run, else from the saved results of an earlier run."""
        if self.ctx.get(key) is None:
            self.ctx[key] = store.read_df(self.rid, file, ["date"] if dates else None)
        return self.ctx[key]

    # ------------------------------------------------------------------ steps
    def step_water(self):
        old = None if self.full else store.read_df(self.rid, "water_raw", ["date"])
        start = water.START_YEAR if old is None or old.empty else int(old.date.dt.year.max()) - 1
        new = water.area_timeseries(self.res, start_year=start,
                                    progress=lambda f, m: self.progress(0.02 + 0.30 * f, m))
        raw = _merge_incremental(old, new, start, ["date", "sensor"])
        first = int(raw.date.dt.year.min()) if len(raw) else start
        if first > water.START_YEAR + 1:        # back-fill early years (e.g. after a quick recent-only run)
            early = water.area_timeseries(self.res, start_year=water.START_YEAR, end_year=first - 1,
                                          progress=lambda f, m: self.progress(0.02 + 0.30 * f, m))
            if not early.empty:
                raw = (pd.concat([early, raw]).drop_duplicates(["date", "sensor"], keep="last")
                       .sort_values(["date", "sensor"]).reset_index(drop=True))
        if len(raw):
            raw["date"] = pd.to_datetime(raw["date"])
        store.write_df(self.rid, "water_raw", raw)
        clean = water.clean_series(raw)
        store.write_df(self.rid, "water", clean)
        store.write_df(self.rid, "water_lowest", water.yearly_lowest(clean))
        self.ctx["water"] = clean
        return {"usable_dates": int(len(clean)), "all_dates": int(len(raw)),
                "first_year": int(clean.date.dt.year.min()) if len(clean) else None,
                "last_year": int(clean.date.dt.year.max()) if len(clean) else None}

    def step_levels(self):
        lv, info = levels.collect(self.res)
        store.write_df(self.rid, "levels", lv)
        store.write_json(self.rid, "levels_info", info)
        clean = self._get("water", "water")
        pairs = levels.pair_with_areas(clean, lv)
        info["terrain_only"] = False
        if len(pairs) < storage.MIN_PAIRS_PER_ERA and clean is not None and len(clean):
            # no altimeter / gauge: first the ICESat-2 laser ground heights x wet fraction (ris/laserlevels.py),
            # which reach below the DEM's water surface; the DEM terrain levels below are the fallback
            from . import laserlevels
            try:
                from .validate import DATA as LASER
                if (LASER / f"{self.rid}.parquet").exists():
                    g = laserlevels.frequency_grid(self.res, clean)
                    ll, linfo = laserlevels.levels_from_areas(self.res, clean, g)
                    info["sources"][laserlevels.SOURCE] = {**linfo, "points": int(len(ll))}
                    if len(ll) >= storage.MIN_PAIRS_PER_ERA:
                        pairs = ll.assign(level_source=laserlevels.SOURCE, gap_days=0)[
                            ["date", "area_km2", "sensor", "clear_frac", "level_m", "level_source", "gap_days"]]
                        lv = pd.concat([lv, ll[["date", "level_m", "level_unc_m"]].assign(source=laserlevels.SOURCE)],
                                       ignore_index=True)
                        store.write_df(self.rid, "levels", lv)
                        info["terrain_only"] = True       # nothing measured below the lowest laser-seen ground
            except Exception as e:  # noqa: BLE001
                info["sources"][laserlevels.SOURCE] = {"status": "error", "reason": f"{type(e).__name__}: {e}"[:300]}
            store.write_json(self.rid, "levels_info", info)
        if len(pairs) < storage.MIN_PAIRS_PER_ERA and clean is not None and len(clean):
            # no altimeter / gauge over this lake: levels from the water's edge on mapped terrain (measured
            # above the DEM's own water surface only; see ris/demlevels.py)
            from . import demlevels
            try:
                dl, dinfo = demlevels.levels_from_areas(self.res, clean)
                info["sources"][demlevels.SOURCE] = {**dinfo, "points": int(len(dl))}
                if len(dl) >= storage.MIN_PAIRS_PER_ERA:
                    pairs = dl.assign(level_source=demlevels.SOURCE, gap_days=0)[
                        ["date", "area_km2", "sensor", "clear_frac", "level_m", "level_source", "gap_days"]]
                    lv = pd.concat([lv, dl[["date", "level_m", "level_unc_m"]].assign(source=demlevels.SOURCE)],
                                   ignore_index=True)
                    store.write_df(self.rid, "levels", lv)
                    info["terrain_only"] = True
            except Exception as e:  # noqa: BLE001
                info["sources"][demlevels.SOURCE] = {"status": "error", "reason": f"{type(e).__name__}: {e}"[:300]}
            store.write_json(self.rid, "levels_info", info)
        store.write_df(self.rid, "pairs", pairs)
        self.ctx.update(levels=lv, pairs=pairs)
        return {"levels": int(len(lv)), "pairs": int(len(pairs)), "sources": info["sources"]}

    def step_storage(self):
        pairs = self._get("pairs", "pairs")
        if pairs is None or len(pairs) < storage.MIN_PAIRS_PER_ERA:
            for f in ("curves.json", "capacity_change.csv", "storage_series.csv"):     # never leave an answer from older pairs
                (store.folder(self.rid) / f).unlink(missing_ok=True)
            raise SkipStep(f"only {0 if pairs is None else len(pairs)} image/level pairs (need {storage.MIN_PAIRS_PER_ERA}+)")
        curves = storage.era_curves(pairs)
        store.write_json(self.rid, "curves", [c.to_dict() for c in curves])
        change = storage.bootstrap_change(pairs)
        store.write_df(self.rid, "capacity_change", change)
        if curves:
            store.write_df(self.rid, "storage_series", storage.storage_series(self._get("levels", "levels"), curves[-1]))
            off = store.read_df(self.rid, "official_daily", parse_dates=["date"])
            val = storage.validate_official(curves[-1], off) if off is not None and len(off) else None
            if val:
                store.write_json(self.rid, "validation_official", val[0])
                store.write_df(self.rid, "validation_official_days", val[1])
            else:
                for f in ("validation_official.json", "validation_official_days.csv"):
                    (store.folder(self.rid) / f).unlink(missing_ok=True)
        self._validate_survey(pairs)
        self.ctx["change"] = change
        return {"eras": [c.era for c in curves], "comparisons": int(len(change))}

    def _validate_survey(self, pairs) -> None:
        """Satellite live capacity (MDDL -> FRL, latest decade) vs the latest official capacity survey."""
        from . import links, surveys
        info = (store.read_json(self.rid, "levels_info") or {}).get("sources", {}).get("CEA official", {})
        link = links.get(self.rid)
        if link:
            sv = surveys.match(link["cwc"]) if link["cwc"] else None
        else:
            sv = surveys.match(self.res.name, [self.res.attrs.get("alt_name"), self.res.attrs.get("dam_name")],
                               self.res.attrs.get("admin_unit"))
        out = {"survey": sv}
        if info.get("frl_m") and info.get("mddl_m"):
            recent = pairs[pairs.date.dt.year >= pairs.date.dt.year.max() - 9]
            cap = storage.live_capacity(recent, info["mddl_m"], info["frl_m"])
            out["satellite"] = cap
            live = (sv or {}).get("live")
            if cap and live and live.get("loss_mcm") is not None:
                surveyed_now = live["initial_mcm"] - live["loss_mcm"]
                out["comparison"] = {
                    "survey_live_now_mcm": round(surveyed_now, 1), "survey_year": live["year_survey"],
                    "satellite_live_mcm": cap["live_mcm"],
                    "difference_pct": round(100 * (cap["live_mcm"] - surveyed_now) / surveyed_now, 1),
                    "satellite_loss_since_built_mcm": round(live["initial_mcm"] - cap["live_mcm"], 1),
                    "survey_loss_mcm": live["loss_mcm"],
                    "satellite_loss_rate_mcm_yr": round((live["initial_mcm"] - cap["live_mcm"])
                                                        / max(1, cap["years"][1] - live["year_built"]), 2)}
        out["deep"] = self._deep_part(pairs, info, out.get("satellite"), sv)
        store.write_json(self.rid, "validation_survey", out)

    def _dead_storage(self, c, lo: float, mddl: float | None, frl: float | None) -> dict | None:
        """Storage below the lowest observed level, from the same deep profile the depth map uses
        (power-law shape to the riverbed; without a dam height 3D-LAKES L2 or our curve's tangent)."""
        import numpy as np
        from . import depthmap
        if mddl is None:
            return None
        zs, frac, src = depthmap._deep_profile(self.res, c, lo, frl)
        a_lo = float(c.area(lo))

        def vol(z0, z1):
            if z1 <= z0:
                return 0.0
            z = np.linspace(z0, z1, 300)
            return float(np.trapezoid(a_lo * np.interp(z, zs, frac, left=0.0, right=1.0), z))
        return {"source": src, "bottom_level_m": round(float(zs.min()), 2),
                "dead_mcm": round(vol(float(zs.min()), min(mddl, lo)), 1),
                "live_below_seen_mcm": round(vol(mddl, lo), 1)}

    def _deep_part(self, pairs, info: dict, cap: dict | None, sv: dict | None) -> dict | None:
        """3D-LAKES: independent curve check, dead storage below the MDDL (Modelled) and gross storage."""
        from . import bathy3d
        try:
            if not bathy3d.available(self.res.attrs.get("hylak_id")):
                return None
            recent = pairs[pairs.date.dt.year >= pairs.date.dt.year.max() - 9]
            c = storage.fit_curve(recent.level_m.to_numpy(), recent.area_km2.to_numpy())
            if c is None:
                return None
            out: dict = {}
            l1 = bathy3d.curve(self.res, "L1")
            if l1 is not None:
                out["check_L1"] = bathy3d.compare_with(l1, c.coef.tolist(), c.zmin, c.zmax)
            lo = cap["observed_levels_m"][0] if cap else c.zmin
            deep = self._dead_storage(c, lo, info.get("mddl_m"), info.get("frl_m"))
            if deep:
                out.update(deep)
                gross_sv = (sv or {}).get("gross") or {}
                if cap and deep.get("dead_mcm") is not None:
                    out["satellite_gross_mcm"] = round(cap["live_mcm"] + deep["dead_mcm"], 1)
                    if gross_sv.get("loss_mcm") is not None and gross_sv.get("initial_mcm"):
                        now = gross_sv["initial_mcm"] - gross_sv["loss_mcm"]
                        out["gross_comparison"] = {
                            "survey_gross_now_mcm": round(now, 1), "survey_year": gross_sv["year_survey"],
                            "difference_pct": round(100 * (out["satellite_gross_mcm"] - now) / now, 1)}
                raw = bathy3d.deep_part(self.res, lo, info.get("mddl_m"), info.get("frl_m")) or {}
                deep["lakes3d_live_mcm"] = raw.get("live_mcm_raw")
                live_sv = (sv or {}).get("live") or {}
                if raw.get("live_mcm_raw") and live_sv.get("loss_mcm") is not None:
                    now = live_sv["initial_mcm"] - live_sv["loss_mcm"]
                    out["lakes3d_live_difference_pct"] = round(100 * (raw["live_mcm_raw"] - now) / now, 1)
            return out or None
        except Exception as e:  # noqa: BLE001 - optional extra; never break the storage step
            return {"error": f"{type(e).__name__}: {e}"[:300]}

    def step_history(self):
        """Water levels from 1985 on without a gauge: wet/dry split of each image along stable banks,
        calibrated against whatever observed levels exist (official gauge, SWOT, altimetry). When it
        passes the accuracy check, the levels and storage steps are refreshed to use it."""
        from . import waterline
        lv = self._get("levels", "levels")
        pairs = self._get("pairs", "pairs")
        if lv is None or pairs is None or len(pairs) < storage.MIN_PAIRS_PER_ERA:
            raise SkipStep("needs observed levels and image/level pairs first")
        truth = lv[lv.source != "Satellite shoreline"]
        if len(truth) < 10:
            raise SkipStep(f"only {len(truth)} observed levels to calibrate against")
        pairs = pairs.assign(date=pd.to_datetime(pairs.date))
        inlets = store.read_json(self.rid, "inlets") or []
        cache = str(store.folder(self.rid) / "shore_ref.npz")
        if self.full:
            store.folder(self.rid).joinpath("shore_ref.npz").unlink(missing_ok=True)
        check, cal, split = waterline.reconstruct(self.res, pairs, inlets, truth, cache)
        store.write_json(self.rid, "shore_levels_check", check)
        if len(split):
            store.write_df(self.rid, "shore_split", split)
            store.write_df(self.rid, "shore_levels", cal)
        out = {k: check.get(k) for k in ("usable", "matched_days", "median_abs_error_m", "rmse_m",
                                         "share_within_1m", "stable_points", "reason")}
        if check.get("usable"):
            self.ctx.pop("levels", None)
            self.ctx.pop("pairs", None)
            self.step_levels()
            self.step_storage()
            out["levels_before_official"] = int((cal.date < truth.date.min()).sum())
        return out

    def step_catchment(self):
        c = catchment.compute(self.res)
        inlets = catchment.find_inlets(self.res)
        ups = catchment.upstream_dams(self.res, c["geojson"])
        store.write_json(self.rid, "catchment", {"geojson": c["geojson"], "meta": c["meta"], "area_km2": c["area_km2"]})
        store.write_json(self.rid, "inlets", inlets)
        store.write_json(self.rid, "catchment_ids", {"ids": c["basin_ids"], "area_km2": c["area_km2"]})
        store.write_df(self.rid, "upstream_dams", ups)
        self.ctx.update(catch_ids=c["basin_ids"], catch_km2=c["area_km2"], inlets=inlets, upstream=ups)
        return {"area_km2": round(c["area_km2"]), "inlets": len(inlets), "upstream_dams": int(len(ups))}

    def _catch_geom(self):
        if "catch_ids" not in self.ctx:
            c = store.read_json(self.rid, "catchment_ids")
            if not c:
                raise SkipStep("catchment step did not complete")
            self.ctx.update(catch_ids=c["ids"], catch_km2=c["area_km2"])
        return catchment.catchment_geometry(self.ctx["catch_ids"])

    def step_erosion(self):
        geom = self._catch_geom()
        subs, level = catchment.sub_basins(geom, self.ctx["catch_km2"])
        a = self.res.attrs
        summary, rows = erosion.compute(geom, self.res.lat, self.ctx["catch_km2"], subs,
                                        a.get("cap_mcm"), a.get("dis_avg_ls"))
        summary["subbasin_level"] = level
        store.write_json(self.rid, "erosion", summary)
        store.write_json(self.rid, "subbasins", rows)
        self.ctx["erosion"] = summary
        self.ctx["top_subbasin"] = rows[0] if rows else None
        return {"gross_erosion_t_yr": round(summary["gross_erosion_t_yr"]), "subbasins": len(rows)}

    def step_rainfall(self):
        geom = self._catch_geom()
        old = None if self.full else store.read_df(self.rid, "rain_daily", ["date"])
        start = rainfall.RAIN_START_YEAR if old is None or old.empty else int(old.date.dt.year.max())
        new, src = rainfall.daily_series(geom, self.res.lat, start_year=start)
        daily = _merge_incremental(old, new, start, ["date"])
        events = rainfall.heavy_rain_events(daily)
        annual = rainfall.annual_totals(daily)
        store.write_df(self.rid, "rain_daily", daily)
        store.write_df(self.rid, "rain_events", events)
        store.write_df(self.rid, "rain_annual", annual)
        self.ctx.update(rain=daily, events=events, annual=annual, rain_source=src)
        return {"days": int(len(daily)), "events": int(len(events)), "source": src}

    def step_turbidity(self):
        inlets = self.ctx.get("inlets", store.read_json(self.rid, "inlets", []))
        old = None if self.full else store.read_df(self.rid, "ndti", ["date"])
        start = 2013 if old is None or old.empty else int(old.date.dt.year.max())
        new = turbidity.ndti_series(self.res, inlets, start_year=start)
        nd = _merge_incremental(old, new, start, ["date", "sensor", "zone"])
        store.write_df(self.rid, "ndti", nd)
        events = self._get("events", "rain_events")
        zone = "inlet 1" if inlets else "whole reservoir"
        out: dict[str, Any] = {"observations": int(len(nd)), "zone": zone}
        if events is not None and len(events):
            pe = turbidity.pair_events(nd, events, zone)
            store.write_df(self.rid, "ndti_events", pe)
            summ = turbidity.event_summary(pe, nd, zone)
            summ["zone"] = zone
            store.write_json(self.rid, "ndti_event_summary", summ)
            self.ctx["turbidity_events"] = summ
            out["events_with_images"] = summ.get("events_with_images", 0)
        return out

    def step_bedmap(self):
        inlets = self.ctx.get("inlets", store.read_json(self.rid, "inlets", []))
        idx, thr = bedmap.potential_deposition(self.res, inlets)
        pc = bedmap.potential_cells(self.res, idx, thr)
        thr["cell_size_m"] = bedmap._grid_scale(water.geo_for(self.res).region_km2)
        store.write_df(self.rid, "potential_cells", pc)
        store.write_json(self.rid, "potential", thr)
        out: dict[str, Any] = {"potential_cells": int(len(pc))}
        pairs = self._get("pairs", "pairs")
        if pairs is not None and len(pairs):
            pe = storage.assign_eras(pairs)
            r = bedmap.bed_change(self.res, pe)
            if r:
                summary, cells = r
                if inlets and len(cells):
                    near = cells[cells["class"] == "High deposition"]
                    near_n = sum(any(_km(c.lon, c.lat, i["lon"], i["lat"]) < 8 for i in inlets) for c in near.itertuples())
                    summary["high_cells_near_inlet"] = int(near_n)
                store.write_json(self.rid, "bed_change", summary)
                store.write_df(self.rid, "bed_cells", cells)
                store.write_df(self.rid, "pairs_eras", pe)
                self.ctx["bed_change"] = summary
                out.update(measured_cells=int(len(cells)), old_era=summary["old_era"], new_era=summary["new_era"])
            else:
                out["measured"] = "not enough level-matched images in two eras"
        else:
            out["measured"] = "no water levels"
        return out

    def step_forecast(self):
        change = self._get("change", "capacity_change", dates=False)
        fc = forecast.build(change, self.ctx.get("erosion", store.read_json(self.rid, "erosion")),
                            self._get("annual", "rain_annual", dates=False),
                            self.res.attrs.get("cap_mcm"), self.res.attrs.get("year_dam"), date.today().year)
        store.write_json(self.rid, "forecast", fc)
        self.ctx["forecast"] = fc
        return {"lines": list(fc["lines"])}

    # ------------------------------------------------------------------ driver
    def run(self, steps: list[str] | None = None) -> dict[str, Any]:
        gee.init()
        store.write_json(self.rid, "reservoir", self.res.to_dict())
        steps = steps or STEPS
        weights = {"water": .25, "levels": .04, "storage": .03, "catchment": .06, "history": .14, "erosion": .1,
                   "rainfall": .12, "turbidity": .18, "bedmap": .1, "forecast": .02}
        done = 0.0
        for name in steps:
            self.progress(done, f"running: {name}")
            t0 = time.time()
            try:
                info = getattr(self, f"step_{name}")()
                self.status[name] = {"status": "ok", "info": info}
            except SkipStep as e:
                self.status[name] = {"status": "skipped", "reason": str(e)}
            except Exception as e:  # noqa: BLE001 - record and continue with the other steps
                self.status[name] = {"status": "error", "reason": f"{type(e).__name__}: {e}"[:500],
                                     "trace": traceback.format_exc()[-1500:]}
            self.status[name]["seconds"] = round(time.time() - t0, 1)
            done += weights.get(name, .05)
        summary = self._summary()
        store.write_json(self.rid, "summary", summary)
        self.progress(1.0, "done")
        return summary

    def _summary(self) -> dict[str, Any]:
        prev = store.read_json(self.rid, "summary", {}) or {}
        steps = {**prev.get("steps", {}), **self.status}
        w = steps.get("water", {}).get("info", {})
        lv = store.read_df(self.rid, "levels")
        pairs = store.read_df(self.rid, "pairs")
        rain = store.read_df(self.rid, "rain_daily")
        catch = store.read_json(self.rid, "catchment") or {}
        ups = store.read_df(self.rid, "upstream_dams")
        facts = {
            "water_stats": w, "levels_info": store.read_json(self.rid, "levels_info"),
            "levels_count": 0 if lv is None else len(lv), "pairs_count": 0 if pairs is None else len(pairs),
            "rain_days": 0 if rain is None else len(rain), "catchment_km2": catch.get("area_km2"),
            "original_capacity_mcm": self.res.attrs.get("cap_mcm"),
            "bed_change": store.read_json(self.rid, "bed_change"),
            "forecast": store.read_json(self.rid, "forecast"),
            "top_subbasin": (store.read_json(self.rid, "subbasins") or [None])[0],
            "turbidity_events": store.read_json(self.rid, "ndti_event_summary"),
            "upstream_dams_count": 0 if ups is None else len(ups),
        }
        if facts["top_subbasin"]:
            facts["top_subbasin"] = {k: v for k, v in facts["top_subbasin"].items() if k != "geometry"}
        return {"reservoir_id": self.rid, "name": self.res.name,
                "updated": datetime.utcnow().isoformat(timespec="seconds"),
                "steps": steps, "availability": assess.availability(facts),
                "recommendations": assess.recommendations(facts)}


class SkipStep(Exception):
    pass


def _km(lon1, lat1, lon2, lat2) -> float:
    dy = (lat2 - lat1) * 111.32
    dx = (lon2 - lon1) * 111.32 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)


def run(res: Reservoir, steps: list[str] | None = None, progress: Progress | None = None, full: bool = False) -> dict:
    return Run(res, progress, full).run(steps)
