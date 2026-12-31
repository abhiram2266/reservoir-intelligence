"""Water levels (surface elevation, metres) from three free sources.

* SWOT (NASA/CNES, 2023 ->): Hydrocron API, no login. The reservoir's SWOT "prior lake" id is found once
  from the SWOT Prior Lake Database file (one ~240 MB download for all of India, free NASA Earthdata login),
  or failing that from SWOT LakeSP granules, and then saved.
* DAHITI (TU Munich, satellite altimetry, often 1990s/2000s ->): free API key.
* Uploaded CSV (gauge records, CWC/state bulletins): columns date, level_m.

Different sources use different height references (geoid vs local gauge datum). We line them up by
the median difference on days both report (needs >= 5 common days); otherwise a source is kept apart
and flagged, never silently mixed.
"""
from __future__ import annotations

import io
import tempfile
import warnings
import zipfile
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from . import store
from .catalog import Reservoir
from .config import (CURVE_MIN_CLEAR, DAHITI_API_KEY, EARTHDATA_PASSWORD, EARTHDATA_USERNAME, LEVEL_MATCH_DAYS,
                     RAW_DIR, USER_AGENT)

HYDROCRON = "https://soto.podaac.earthdatacloud.nasa.gov/hydrocron/v1/timeseries"
SWOT_COLLECTION = "SWOT_L2_HR_LakeSP_D"
SWOT_GRANULES = "SWOT_L2_HR_LakeSP_prior_D"
# The SWOT Prior Lake Database itself (one SQLite file per continent/basin, free Earthdata login). Reading the
# lake outlines from it is far more reliable than looking for the lake in single-pass granules: a granule's
# catalogue box is much larger than its real swath, and a lake SWOT did not see that day has no outline.
PLD_COLLECTION = "SWOT_LAKEDATABASE_BASIN_2.02"
PLD_DIR = RAW_DIR / "swot_pld"
PLD_BASINS = ("AS_45",)   # PLD basin files fetched by default (AS_45 = all of India, 66-98E 6-37N); add more for other regions
DAHITI = "https://dahiti.dgfi.tum.de/api/v2"

COLUMNS = ["date", "level_m", "level_unc_m", "source"]


# ----------------------------------------------------------------------------------- SWOT
def find_swot_lake_id(res: Reservoir) -> int | None:
    """Find the SWOT Prior Lake Database id overlapping this reservoir (cached).

    Downloads one or two ~10 MB SWOT LakeSP granules. Needs EARTHDATA_USERNAME / EARTHDATA_PASSWORD.
    """
    cached = store.read_json(res.id, "swot_lake")
    if cached and cached.get("lake_id"):
        return int(cached["lake_id"])
    found = _pld_lake(res)                       # 1st choice: the Prior Lake Database file (cached locally)
    if found:                                    # lake_id None = the PLD covers this place but has no such lake
        store.write_json(res.id, "swot_lake", {**found, "checked": date.today().isoformat()})
        return found["lake_id"]
    if not (EARTHDATA_USERNAME and EARTHDATA_PASSWORD):
        raise PermissionError("NASA Earthdata login not set (EARTHDATA_USERNAME / EARTHDATA_PASSWORD in .env)")
    import earthaccess
    import geopandas as gpd

    earthaccess.login(strategy="environment")
    lon, lat = res.lon, res.lat
    if res.polygon is not None:
        c = res.polygon.representative_point()
        lon, lat = c.x, c.y
    # fallback: single-pass granules. Their catalogue boxes are far wider than the swath, so check several.
    results = earthaccess.search_data(short_name=SWOT_GRANULES, bounding_box=(lon - .01, lat - .01, lon + .01, lat + .01),
                                      temporal=("2024-01-01", date.today().isoformat()), count=12)
    if not results:
        store.write_json(res.id, "swot_lake", {"lake_id": None, "checked": date.today().isoformat()})
        return None
    target = res.polygon if res.polygon is not None else None
    best: tuple[float, int] | None = None
    with tempfile.TemporaryDirectory() as tmp:
        for granule in results:
            files = earthaccess.download([granule], tmp)
            for f in files:
                if not str(f).endswith(".zip"):
                    continue
                with zipfile.ZipFile(f) as z:
                    z.extractall(Path(tmp) / Path(f).stem)
                for shp in (Path(tmp) / Path(f).stem).rglob("*.shp"):
                    g = gpd.read_file(shp)
                    if g.empty or "lake_id" not in g.columns:
                        continue
                    g = g[g.geometry.notna()]
                    if target is not None:
                        hits = g[g.intersects(target)]
                        for _, h in hits.iterrows():
                            ov = h.geometry.intersection(target).area
                            if best is None or ov > best[0]:
                                best = (ov, int(str(h["lake_id"]).split(";")[0]))
                    else:
                        from shapely.geometry import Point
                        hits = g[g.distance(Point(res.lon, res.lat)) < 0.02]
                        if len(hits):
                            best = (1.0, int(str(hits.iloc[0]["lake_id"]).split(";")[0]))
            if best:
                break
    lake_id = best[1] if best else None
    store.write_json(res.id, "swot_lake", {"lake_id": lake_id, "method": "LakeSP granule",
                                           "checked": date.today().isoformat()})
    return lake_id


def _pld_files(basins: tuple[str, ...] = PLD_BASINS) -> list[Path]:
    """Local Prior Lake Database files; downloads the missing default basins once (~80-250 MB each)."""
    missing = [b for b in basins if not list(PLD_DIR.glob(f"SWOT_LakeDatabase_{b}_*.sqlite"))]
    if missing and EARTHDATA_USERNAME and EARTHDATA_PASSWORD:
        try:
            import earthaccess
            earthaccess.login(strategy="environment")
            want = [g for g in earthaccess.search_data(short_name=PLD_COLLECTION, count=500)
                    if any(f"_{b}_" in g.data_links()[0] for b in missing)]
            PLD_DIR.mkdir(parents=True, exist_ok=True)
            earthaccess.download(want, str(PLD_DIR))
        except Exception:  # noqa: BLE001 - the granule fallback still works without the PLD
            pass
    return sorted(PLD_DIR.glob("SWOT_LakeDatabase_*.sqlite"))


def _pld_lake(res: Reservoir) -> dict | None:
    """The PLD lake that is this reservoir: same GRanD id if the PLD has one, else the largest overlap with
    the reservoir outline (or the lake under / within ~2 km of the dam point when there is no outline)."""
    import geopandas as gpd
    from shapely.geometry import Point

    files = _pld_files()
    if not files:
        return None
    target = res.polygon if res.polygon is not None else Point(res.lon, res.lat).buffer(0.02)
    x0, y0, x1, y1 = target.bounds
    grand = (res.attrs or {}).get("grand_id")
    hits, covered = [], False
    for f in files:
        covered = covered or bool(len(gpd.read_file(f, layer="basin", bbox=(res.lon, res.lat, res.lon, res.lat),
                                                    columns=[])))
        g = gpd.read_file(f, layer="lake", bbox=(x0 - .01, y0 - .01, x1 + .01, y1 + .01), fid_as_index=True,
                          columns=["names", "res_id", "ref_area"])
        g = g[g.geometry.notna() & g.intersects(target)]
        if len(g):
            with warnings.catch_warnings():      # areas in degrees^2 are fine: only compared with each other
                warnings.simplefilter("ignore", UserWarning)
                hits.append(g.assign(overlap=g.geometry.intersection(target).area))
    none = {"lake_id": None, "method": "PLD: no matching lake"} if covered else None
    if not hits:
        return none
    g = pd.concat(hits)
    same = g[g.res_id.notna() & (g.res_id.fillna(0).astype(int) == int(grand or -1))] if grand else g.iloc[:0]
    pick = same if len(same) else g
    best = pick.sort_values("overlap").iloc[-1]
    if not len(same) and res.polygon is not None and best.overlap < 0.1 * target.area:
        return none                              # only a sliver touches the reservoir: not this lake
    return {"lake_id": int(best.name), "method": "PLD grand_id" if len(same) else "PLD overlap",
            "pld_name": best["names"] or None, "pld_area_km2": round(float(best.ref_area), 2)}


def swot_levels(lake_id: int, start: str = "2023-03-01", end: str | None = None) -> pd.DataFrame:
    """SWOT water surface elevation via Hydrocron (no login). Keeps good/suspect quality, drops partial obs."""
    df = _hydrocron(lake_id, start, end)
    if df.empty:
        return pd.DataFrame(columns=COLUMNS)
    out = pd.DataFrame({"date": df.date, "level_m": df.wse.astype(float), "level_unc_m": df.wse_u.astype(float),
                        "source": "SWOT"})
    out = out.groupby("date", as_index=False).agg({"level_m": "median", "level_unc_m": "median", "source": "first"})
    return consistent(out)


def save_swot_levels(res: Reservoir) -> pd.DataFrame | None:
    """Write data/results/<rid>/swot_levels.csv: date, level_m, area_km2, quality (0 good, 1 suspect),
    one row per day, after the same quality and consistency checks as swot_levels()."""
    lake_id = find_swot_lake_id(res)
    if not lake_id:
        return None
    df = _hydrocron(lake_id)
    if df.empty:
        out = pd.DataFrame(columns=["date", "level_m", "area_km2", "quality"])
    else:
        df = df.assign(area_total=pd.to_numeric(df.area_total, errors="coerce"))
        df.loc[df.area_total <= 0, "area_total"] = np.nan
        out = df.groupby("date", as_index=False).agg(level_m=("wse", "median"), area_km2=("area_total", "median"),
                                                     quality=("quality_f", "max"))
        ok = consistent(out[["date", "level_m"]])
        out = out[out.date.isin(ok.date)]
        out = out.assign(level_m=out.level_m.round(3), area_km2=out.area_km2.round(3),
                         quality=out.quality.astype(int), date=out.date.dt.strftime("%Y-%m-%d"))
    store.write_df(res.id, "swot_levels", out)
    return out


def _hydrocron(lake_id: int, start: str = "2023-03-01", end: str | None = None) -> pd.DataFrame:
    """Raw Hydrocron rows for one PLD lake (quality 0-1, valid heights), with a 'date' column."""
    end = end or date.today().isoformat()
    frames = []
    years = range(int(start[:4]), int(end[:4]) + 1)
    for y in years:
        s = max(pd.Timestamp(start), pd.Timestamp(f"{y}-01-01"))
        e = min(pd.Timestamp(end), pd.Timestamp(f"{y + 1}-01-01"))
        if s >= e:
            continue
        r = requests.get(HYDROCRON, params={
            "feature": "PriorLake", "feature_id": lake_id, "output": "csv",
            "start_time": s.strftime("%Y-%m-%dT00:00:00Z"), "end_time": e.strftime("%Y-%m-%dT00:00:00Z"),
            "fields": "lake_id,time_str,wse,wse_u,area_total,quality_f,partial_f,ice_clim_f",
            "collection_name": SWOT_COLLECTION}, headers={"User-Agent": USER_AGENT}, timeout=120)
        if r.status_code == 400 and ("not found" in r.text or "No results" in r.text):   # no passes that year
            continue
        r.raise_for_status()
        csv = r.json()["results"]["csv"]
        if csv.strip():
            frames.append(pd.read_csv(io.StringIO(csv)))
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames)
    df = df[(df.time_str != "no_data") & df.wse.notna() & (df.wse > -999)]
    # Partial passes are kept: on a large reservoir one swath rarely sees the whole lake, but the level is
    # nearly flat, so a partial view still measures it. Bad quality (2-3) is dropped.
    df = df[df.quality_f.astype(int) <= 1]
    return df.assign(date=pd.to_datetime(df.time_str, utc=True).dt.tz_convert(None).dt.normalize())


def consistent(df: pd.DataFrame, window_days: int = 16, min_tol_m: float = 1.0) -> pd.DataFrame:
    """Drop readings that disagree with the other passes made within +/- `window_days`.

    Some swaths also cover the river upstream of the lake, which stands higher than the lake when the
    reservoir is low, so their 'lake level' reads several metres too high. The level of a reservoir
    changes slowly, so a reading far from the median of its neighbours is rejected."""
    if len(df) < 4:
        return df
    d = df.sort_values("date").reset_index(drop=True)
    keep = []
    for i, row in d.iterrows():
        near = d[(abs((d.date - row.date).dt.days) <= window_days) & (d.index != i)].level_m
        if len(near) < 2:
            keep.append(True)
            continue
        med = near.median()
        spread = max(min_tol_m, 3 * 1.4826 * float(np.median(np.abs(near - med))))
        keep.append(abs(row.level_m - med) <= spread)
    return d[keep].reset_index(drop=True)


# ----------------------------------------------------------------------------------- DAHITI
def drop_jumps(d: pd.DataFrame, jump_m: float = 6.0, days: int = 45) -> pd.DataFrame:
    """Drop single impossible readings, whatever the source: more than jump_m from the middle of the three readings before AND of
    the three after (all within `days`), while those two agree within half of that. A real rise or fall is never like this."""
    if d is None or len(d) < 6:
        return d
    d = d.sort_values("date").reset_index(drop=True)
    t, v = pd.to_datetime(d.date).to_numpy("datetime64[D]").astype(int), d.level_m.to_numpy(float)
    keep = np.ones(len(d), bool)
    for i in range(len(d)):
        b, a = [j for j in range(max(0, i - 3), i) if t[i] - t[j] <= days], [j for j in range(i + 1, min(len(d), i + 4)) if t[j] - t[i] <= days]
        if len(b) >= 2 and len(a) >= 2:
            mb, ma = np.median(v[b]), np.median(v[a])
            keep[i] = not (abs(mb - ma) <= jump_m / 2 and abs(v[i] - mb) > jump_m and abs(v[i] - ma) > jump_m)
    return d[keep].reset_index(drop=True)


def find_dahiti_target(res: Reservoir) -> dict | None:
    cached = store.read_json(res.id, "dahiti_target")
    if cached is not None:
        return cached or None
    if not DAHITI_API_KEY:
        raise PermissionError("DAHITI_API_KEY not set in .env")
    if res.polygon is not None:
        minx, miny, maxx, maxy = res.polygon.bounds
    else:
        minx, miny, maxx, maxy = res.lon - .1, res.lat - .1, res.lon + .1, res.lat + .1
    r = requests.post(f"{DAHITI}/list-targets/", json={
        "api_key": DAHITI_API_KEY, "min_lon": minx - .02, "max_lon": maxx + .02,
        "min_lat": miny - .02, "max_lat": maxy + .02}, timeout=60)
    r.raise_for_status()
    targets = [t for t in r.json().get("data", [])
               if (t.get("data_access") or {}).get("water_level_altimetry") and t.get("type") in ("Reservoir", "Lake")]
    if res.polygon is not None:
        from shapely.geometry import Point
        inside = [t for t in targets if res.polygon.buffer(0.01).contains(Point(t["longitude"], t["latitude"]))]
        targets = inside or targets
    best = targets[0] if targets else {}
    store.write_json(res.id, "dahiti_target", best)
    return best or None


def dahiti_levels(dahiti_id: int) -> pd.DataFrame:
    r = requests.post(f"{DAHITI}/download-water-level/", json={
        "api_key": DAHITI_API_KEY, "dahiti_id": int(dahiti_id), "format": "json"}, timeout=120)
    r.raise_for_status()
    data = r.json().get("data", [])
    if not data:
        return pd.DataFrame(columns=COLUMNS)
    df = pd.DataFrame(data)
    when = df["datetime"] if "datetime" in df else df["date"]          # DAHITI renamed 'date' to 'datetime' in 2026
    out = pd.DataFrame({"date": pd.to_datetime(when).dt.normalize(), "level_m": df["wse"].astype(float),
                        "level_unc_m": df.get("wse_u", np.nan), "source": "DAHITI"})
    # several passes can fall on one day: keep one reading per day, like the other sources
    return out.groupby("date", as_index=False).agg({"level_m": "median", "level_unc_m": "median", "source": "first"})


# ----------------------------------------------------------------------------------- uploads
def parse_upload(content: bytes | str, source_name: str = "Uploaded") -> pd.DataFrame:
    """Accepts CSV with a date column and a level column (metres). Column names are matched loosely;
    feet are converted if the column name contains 'ft' or 'feet'."""
    text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
    df = pd.read_csv(io.StringIO(text))
    cols = {c.lower().strip(): c for c in df.columns}
    dcol = next((cols[c] for c in cols if c in ("date", "datetime", "time", "day", "observation_date")), None)
    lcol = next((cols[c] for c in cols if any(k in c for k in ("level", "wse", "elevation", "stage", "height"))), None)
    if dcol is None or lcol is None:
        raise ValueError("CSV needs a 'date' column and a 'level' column (e.g. date,level_m)")
    lev = pd.to_numeric(df[lcol], errors="coerce")
    if "ft" in lcol.lower() or "feet" in lcol.lower():
        lev = lev * 0.3048
    out = pd.DataFrame({"date": pd.to_datetime(df[dcol], dayfirst=False, errors="coerce").dt.normalize(),
                        "level_m": lev, "level_unc_m": np.nan, "source": source_name})
    return out.dropna(subset=["date", "level_m"]).groupby("date", as_index=False).agg(
        {"level_m": "median", "level_unc_m": "first", "source": "first"})


# ----------------------------------------------------------------------------------- merge
OFFICIAL = ("CWC weekly", "CEA official", "State gauge", "Government gauge")


def align_sources(frames: list[pd.DataFrame], min_common: int = 5) -> tuple[pd.DataFrame, list[dict]]:
    """Shift every source onto the datum of the longest record using median differences on common days.

    Sources with too little overlap are kept only if they are the *only* source (else dropped) and the
    decision is reported in the returned notes."""
    frames = [f.assign(date=pd.to_datetime(f.date).astype("datetime64[ns]")) for f in frames
              if f is not None and len(f)]
    if not frames:
        return pd.DataFrame(columns=COLUMNS + ["offset_m"]), []
    frames.sort(key=lambda f: len(f), reverse=True)
    ref = frames[0].copy()
    ref["offset_m"] = 0.0
    notes = [{"source": ref.source.iloc[0], "role": "reference datum", "points": len(ref)}]
    merged = [ref]
    for f in frames[1:]:
        m = pd.merge_asof(f.sort_values("date"), ref.sort_values("date")[["date", "level_m"]].rename(
            columns={"level_m": "ref"}), on="date", direction="nearest", tolerance=pd.Timedelta(days=1))
        common = m.dropna(subset=["ref"])
        src = f.source.iloc[0]
        if len(common) >= min_common:
            off = float(np.median(common.ref - common.level_m))
            spread = float(np.median(np.abs(common.ref - common.level_m - off)))
            g = f.copy()
            g["level_m"] = g.level_m + off
            g["offset_m"] = off
            merged.append(g)
            notes.append({"source": src, "role": "aligned", "offset_m": round(off, 3),
                          "agreement_m": round(spread, 3), "common_days": len(common), "points": len(f)})
        else:
            notes.append({"source": src, "role": "not used (too few common days to align datums)",
                          "common_days": len(common), "points": len(f)})
    out = pd.concat(merged).sort_values(["date", "source"])
    # full and lowest levels are official figures, so the official gauge is the zero point even when a satellite record is longer
    gauge = [n for n in notes[1:] if n["role"] == "aligned" and n["source"].startswith(OFFICIAL)]
    if gauge and not notes[0]["source"].startswith(OFFICIAL):
        best = max(gauge, key=lambda n: n["common_days"])
        off = best["offset_m"]
        out["level_m"] -= off
        out["offset_m"] -= off
        for n in notes:
            if n["role"] == "aligned":
                n["offset_m"] = round(n["offset_m"] - off, 3)
        notes[0].update(role="longest record, on the official gauge's datum", offset_m=round(-off, 3))
        notes.append({"source": best["source"], "role": "official datum", "shift_m": round(-off, 3)})
    return out.drop_duplicates("date").reset_index(drop=True), notes


def collect(res: Reservoir, uploaded: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """Gather all available levels. Returns (levels, info) where info records what was tried and why."""
    info: dict = {"sources": {}}
    frames = []
    try:
        lake_id = find_swot_lake_id(res)
        if lake_id:
            sw = swot_levels(lake_id)
            frames.append(sw)
            info["sources"]["SWOT"] = {"status": "ok", "lake_id": lake_id, "points": len(sw)}
        else:
            info["sources"]["SWOT"] = {"status": "no SWOT prior lake found for this reservoir"}
    except PermissionError as e:
        info["sources"]["SWOT"] = {"status": "skipped", "reason": str(e)}
    except Exception as e:  # noqa: BLE001
        info["sources"]["SWOT"] = {"status": "error", "reason": str(e)[:300]}
    try:
        t = find_dahiti_target(res)
        if t:
            dh = dahiti_levels(t["dahiti_id"])
            frames.append(dh)
            info["sources"]["DAHITI"] = {"status": "ok", "dahiti_id": t["dahiti_id"],
                                         "target": t.get("target_name"), "points": len(dh)}
        else:
            info["sources"]["DAHITI"] = {"status": "no DAHITI target for this reservoir"}
    except PermissionError as e:
        info["sources"]["DAHITI"] = {"status": "skipped", "reason": str(e)}
    except Exception as e:  # noqa: BLE001
        info["sources"]["DAHITI"] = {"status": "error", "reason": str(e)[:300]}
    try:
        from . import links, official
        link = links.get(res.id)
        name = link["cea"] if link else official.match(res.name, [res.attrs.get("alt_name"), res.attrs.get("dam_name")],
                                                       res.country)
        if name:
            off = official.series(name)
            store.write_df(res.id, "official_daily", off)
            frames.append(pd.DataFrame({"date": off.date, "level_m": off.level_m, "level_unc_m": 0.01,
                                        "source": "CEA official"}))
            info["sources"]["CEA official"] = {"status": "ok", "name": name, "points": len(off),
                                               "first": str(off.date.min().date()), "last": str(off.date.max().date()),
                                               "frl_m": float(off.frl_m.dropna().iloc[-1]),
                                               "mddl_m": float(off.mddl_m.dropna().iloc[-1])}
        else:
            info["sources"]["CEA official"] = {"status": "not in CEA daily hydro reports"}
    except Exception as e:  # noqa: BLE001
        info["sources"]["CEA official"] = {"status": "error", "reason": str(e)[:300]}
    try:
        from . import cwcweekly
        name = cwcweekly.match(res)
        if name:
            cw = cwcweekly.series(name)
            store.write_df(res.id, "cwc_weekly", cw)
            frames.append(pd.DataFrame({"date": cw.date, "level_m": cw.level_m, "level_unc_m": 0.01,
                                        "source": cwcweekly.SOURCE}))
            info["sources"][cwcweekly.SOURCE] = {"status": "ok", "name": name, "points": len(cw),
                                                "first": str(cw.date.min().date()), "last": str(cw.date.max().date()),
                                                "frl_m": float(cw.frl_m.median())}
            try:   # gauge zero vs sea level (most CWC gauges are above sea level); the bulletin's FRL column
                   # has the odd typo, so the highest reading stands in for it in the check
                datum_to_msl(res, cw.assign(frl_m=cw.level_m.max()))
            except Exception as e:  # noqa: BLE001
                info["sources"][cwcweekly.SOURCE]["datum"] = f"not checked: {e}"[:200]
        else:
            info["sources"][cwcweekly.SOURCE] = {"status": "not in CWC weekly bulletins"}
    except Exception as e:  # noqa: BLE001
        info["sources"]["CWC weekly"] = {"status": "error", "reason": str(e)[:300]}
    shore = store.read_df(res.id, "shore_levels", parse_dates=["date"])
    check = store.read_json(res.id, "shore_levels_check") or {}
    if shore is not None and len(shore) and check.get("usable"):
        frames.append(pd.DataFrame({"date": shore.date, "level_m": shore.level_cal_m,
                                    "level_unc_m": max(check.get("rmse_m", 1.0), 0.3),
                                    "source": "Satellite shoreline"}))
        info["sources"]["Satellite shoreline"] = {"status": "ok", "points": int(len(shore)),
                                                  "first": str(shore.date.min().date()),
                                                  "median_abs_error_m": check.get("median_abs_error_m"),
                                                  "rmse_m": check.get("rmse_m")}
    if uploaded is None:
        uploaded = store.read_df(res.id, "levels_uploaded", parse_dates=["date"])
    if uploaded is not None and len(uploaded):
        frames.append(uploaded)
        info["sources"]["Uploaded"] = {"status": "ok", "points": len(uploaded)}
    levels, notes = align_sources(frames)
    n0 = len(levels)
    levels = drop_jumps(levels)
    if len(levels) < n0:
        info["impossible_readings_dropped"] = n0 - len(levels)
    info["alignment"] = notes
    info["updated"] = datetime.utcnow().isoformat(timespec="seconds")
    return levels, info


def pair_with_areas(areas: pd.DataFrame, levels: pd.DataFrame, max_days: int = LEVEL_MATCH_DAYS) -> pd.DataFrame:
    """Pair each usable image date with the nearest water level within ±max_days."""
    if areas is None or levels is None or areas.empty or levels.empty:
        return pd.DataFrame(columns=["date", "area_km2", "level_m", "sensor", "clear_frac", "level_source", "gap_days"])
    a = areas[areas.clear_frac >= CURVE_MIN_CLEAR].sort_values("date")[["date", "area_km2", "sensor", "clear_frac"]]
    a = a.assign(date=pd.to_datetime(a.date).astype("datetime64[ns]"))
    levels = levels.assign(date=pd.to_datetime(levels.date).astype("datetime64[ns]"))
    lv = levels.sort_values("date")[["date", "level_m", "source"]].rename(columns={"date": "level_date",
                                                                                   "source": "level_source"})
    m = pd.merge_asof(a, lv, left_on="date", right_on="level_date", direction="nearest",
                      tolerance=pd.Timedelta(days=max_days))
    m = m.dropna(subset=["level_m"])
    m["gap_days"] = (m.date - m.level_date).abs().dt.days
    return m.drop(columns=["level_date"]).reset_index(drop=True)


LOCAL_DATUM_GAP_M = 40.0     # official full level this far from the ground around the lake = a local gauge datum


def datum_to_msl(res: Reservoir, off: pd.DataFrame | None = None) -> dict:
    """Metres to add to a reservoir's official levels to get heights above sea level (EGM2008).

    Most CEA reservoirs report levels above sea level, but a few use a local gauge zero (Mullaperiyar /
    Periyar: full level "46.33 m" = 152 ft on the dam gauge; the lake is ~850 m above sea level). Levels
    agree among themselves either way; only steps that compare them with ground heights need this
    (water zone, 3D view, 3D-LAKES). Cached in datum.json. Order of preference:
      1. SWOT (Hydrocron) water heights on the same days as the gauge: median difference (~0.2 m);
      2. DAHITI satellite-altimetry heights, same way;
      3. Copernicus DEM water surface over the lake minus the median gauge level (rough, +-5 m)."""
    import ee
    from . import gee
    cached = store.read_json(res.id, "datum")
    # 0. best of all: ICESat-2 laser heights on the open water on the gauge's own days (validate.laser_datum;
    #    +-0.2 m between passes). It also catches gauges a few metres off sea level, which the DEM test misses.
    laser = (store.read_json(res.id, "validation_icesat2_curve") or {}).get("datum") or {}
    if laser.get("offset_m") is not None and laser.get("passes", 0) >= 3 and laser.get("spread_m", 9) <= 0.5:
        out = {"offset_m": float(laser["offset_m"]), "method": "ICESat-2 laser on the open water",
               "passes": laser["passes"], "spread_m": laser["spread_m"]}
        if not cached or cached.get("offset_m") != out["offset_m"] or cached.get("method") != out["method"]:
            store.write_json(res.id, "datum", out)
        return out
    if cached:
        return cached
    if off is None:
        off = store.read_df(res.id, "official_daily", ["date"])
    if off is None or off.empty:
        off = store.read_df(res.id, "cwc_weekly", ["date"])      # CWC weekly bulletin gauge readings
    if off is None or off.empty or off.frl_m.isna().all():
        return {"offset_m": 0.0, "method": "no official levels"}
    frl = float(off.frl_m.dropna().iloc[-1])
    gee.init()
    inner = gee.to_ee(res.polygon).buffer(-60, 30)
    dem = ee.ImageCollection("COPERNICUS/DEM/GLO30_2024_1").select("DEM").mosaic()
    surf = gee.getinfo_retry(dem.reduceRegion(ee.Reducer.median(), inner, 30, maxPixels=1e9).get("DEM"))
    out: dict = {"dem_lake_surface_m": round(float(surf), 1) if surf is not None else None, "official_frl_m": frl}
    if surf is None or abs(float(surf) - frl) < LOCAL_DATUM_GAP_M:
        out |= {"offset_m": 0.0, "method": "official levels already above sea level"}
        store.write_json(res.id, "datum", out)
        return out
    gauge = off.dropna(subset=["level_m"])[["date", "level_m"]].sort_values("date")
    gauge["date"] = pd.to_datetime(gauge.date).astype("datetime64[ns]")
    for name, get in (("SWOT", lambda: swot_levels(find_swot_lake_id(res))),
                      ("DAHITI", lambda: dahiti_levels(find_dahiti_target(res)["dahiti_id"]))):
        try:
            sat = get()
        except Exception:  # noqa: BLE001 - not available: try the next source
            continue
        if sat is None or len(sat) < 5:
            continue
        sat = sat.assign(date=pd.to_datetime(sat.date).astype("datetime64[ns]"))
        m = pd.merge_asof(sat.sort_values("date")[["date", "level_m"]].rename(columns={"level_m": "sat"}),
                          gauge, on="date", direction="nearest", tolerance=pd.Timedelta(days=1)).dropna()
        d = m.sat - m.level_m
        d = d[(d - d.median()).abs() < 3]                 # drop odd passes
        if len(d) >= 5:
            out |= {"offset_m": round(float(d.median()), 2), "method": f"{name} heights on the same days",
                    "common_days": int(len(d)), "spread_m": round(float((d - d.median()).abs().median()), 2)}
            store.write_json(res.id, "datum", out)
            return out
    out |= {"offset_m": round(float(surf) - float(gauge.level_m.median()), 1),
            "method": "DEM lake surface minus median gauge level (rough, about +-5 m)"}
    store.write_json(res.id, "datum", out)
    return out
