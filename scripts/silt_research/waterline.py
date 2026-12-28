"""Feasibility: water level from the shoreline. On each clear Landsat scene, find the lake's edge and read the
ground height there from SRTM (Feb 2000; only the bank above the 2000 water level is real ground). The median edge
height is the water level that day. Compared against the dam gauge (CEA daily) to see if it is usable."""
import gzip
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import rasterio
from rasterio.windows import from_bounds
from rasterio.warp import transform as wtransform

sys.path.insert(0, r"D:\ris-tools\silt_research")
import ssc_sample as S  # noqa: E402

ROOT = Path(r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence")
sys.path.insert(0, str(ROOT))
from ris import depthmap, store  # noqa: E402

DEM_DIR = ROOT / "data" / "raw" / "srtm_skadi"


def srtm_tile(lat, lon):
    name = f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}"
    p = DEM_DIR / f"{name}.hgt"
    if not p.exists():
        DEM_DIR.mkdir(parents=True, exist_ok=True)
        r = requests.get(f"https://elevation-tiles-prod.s3.amazonaws.com/skadi/{name[:3]}/{name}.hgt.gz", timeout=300)
        r.raise_for_status()
        p.write_bytes(gzip.decompress(r.content))
    a = np.frombuffer(p.read_bytes(), ">i2").reshape(3601, 3601).astype(float)
    a[a < -1000] = np.nan
    return a


def dem_slope_at(lon, lat):
    """Ground slope (rise per metre) around each point, from SRTM cells 2 apart (~60 m)."""
    out = np.full(lon.shape, np.nan)
    for la in np.unique(np.floor(lat).astype(int)):
        for lo in np.unique(np.floor(lon).astype(int)):
            m = (np.floor(lat) == la) & (np.floor(lon) == lo)
            if not m.any():
                continue
            t = srtm_tile(la, lo)
            r = np.clip(np.round((la + 1 - lat[m]) * 3600).astype(int), 2, 3598)
            c = np.clip(np.round((lon[m] - lo) * 3600).astype(int), 2, 3598)
            dx = 4 * 30.87 * np.cos(np.radians(lat[m]))
            gx = (t[r, c + 2] - t[r, c - 2]) / dx
            gy = (t[r - 2, c] - t[r + 2, c]) / (4 * 30.87)
            out[m] = np.hypot(gx, gy)
    return out


def dem_flat_at(lon, lat):
    """True where SRTM shows a perfectly flat 5x5 patch (all cells the same height): the water surface of Feb 2000,
    not real ground. Shoreline pixels there would read the 2000 water level instead of today's."""
    out = np.zeros(lon.shape, bool)
    for la in np.unique(np.floor(lat).astype(int)):
        for lo in np.unique(np.floor(lon).astype(int)):
            m = (np.floor(lat) == la) & (np.floor(lon) == lo)
            if not m.any():
                continue
            t = srtm_tile(la, lo)
            r = np.clip(np.round((la + 1 - lat[m]) * 3600).astype(int), 2, 3598)
            c = np.clip(np.round((lon[m] - lo) * 3600).astype(int), 2, 3598)
            win = np.stack([t[r + i, c + j] for i in range(-2, 3) for j in range(-2, 3)])
            out[m] = (np.nanmax(win, axis=0) - np.nanmin(win, axis=0)) == 0
    return out


def dem_at(lon, lat):
    out = np.full(lon.shape, np.nan)
    for la in np.unique(np.floor(lat).astype(int)):
        for lo in np.unique(np.floor(lon).astype(int)):
            m = (np.floor(lat) == la) & (np.floor(lon) == lo)
            if not m.any():
                continue
            t = srtm_tile(la, lo)
            r = np.round((la + 1 - lat[m]) * 3600).astype(int)
            c = np.round((lon[m] - lo) * 3600).astype(int)
            out[m] = t[np.clip(r, 0, 3600), np.clip(c, 0, 3600)]
    return out


FLAT = {}


def srtm_lake_level(bounds):
    """Height of SRTM's Feb-2000 lake surface: the most common height in the lake's box (the lake is the largest
    single-height patch)."""
    lo0, la0, lo1, la1 = bounds
    lon, lat = np.meshgrid(np.arange(lo0, lo1, 1 / 1200), np.arange(la0, la1, 1 / 1200))
    z = dem_at(lon.ravel(), lat.ravel())
    z = z[np.isfinite(z)].astype(int)
    v, c = np.unique(z, return_counts=True)
    return float(v[np.argmax(c)])


def edge_level(rid, it, bounds):
    qa, tr, crs = S.read(it["assets"]["qa_pixel"]["href"], bounds)
    g, _, _ = S.read(it["assets"]["green"]["href"], bounds)
    s1, _, _ = S.read(it["assets"]["swir16"]["href"], bounds)
    bad = ((qa & 1) | (qa & (1 << 2)) | (qa & (1 << 3)) | (qa & (1 << 4))) > 0
    gf, sf = g * 0.0000275 - 0.2, s1 * 0.0000275 - 0.2
    water = ((gf - sf) / (gf + sf + 1e-9) > 0.0) & ~bad
    land = ~water & ~bad & (g > 0)
    if bad.mean() > 0.2:
        return None
    # keep the main lake: largest connected water body
    from scipy import ndimage
    lab, n = ndimage.label(water)
    if n == 0:
        return None
    big = lab == (np.argmax(np.bincount(lab.ravel())[1:]) + 1)
    # land pixels touching the lake (first dry ring)
    ring = land & ndimage.binary_dilation(big) & ~big
    ring &= ~ndimage.binary_dilation(bad, iterations=2)
    if ring.sum() < 200:
        return None
    rows, cols = np.nonzero(ring)
    x, y = rasterio.transform.xy(tr, rows, cols)
    lon, lat = wtransform(crs, "EPSG:4326", x, y)
    lon, lat = np.array(lon), np.array(lat)
    z = dem_at(lon, lat)
    sl = dem_slope_at(lon, lat)
    ok = np.isfinite(z)
    z, sl = z[ok], sl[ok]
    # SRTM's Feb-2000 lake surface (FLAT[rid]): shoreline points at or below it + 1 m read the 2000 water, not ground
    low = z <= FLAT.get(rid, -1e9) + 1.0
    zn = z[~low]
    nf = ({"z_nf_b10": float(zn[(zn >= np.percentile(zn, 5)) & (zn <= np.percentile(zn, 15))].mean()),
           "z_nf_b20": float(zn[(zn >= np.percentile(zn, 10)) & (zn <= np.percentile(zn, 30))].mean()),
           "z_nf_med": float(np.median(zn)), "n_nf": int(len(zn))} if len(zn) >= 100 else
          {"z_nf_b10": np.nan, "z_nf_b20": np.nan, "z_nf_med": np.nan, "n_nf": int(len(zn))})
    nf["frac_low"] = float(low.mean()) if len(z) else np.nan
    nf["srtm_flat"] = FLAT.get(rid, np.nan)
    # steep banks only (>= 8%): mud does not settle there, so the bank height is the same in 1990 and 2026
    st = z[sl >= 0.08]
    steep = {"z_steep_b10": float(st[(st >= np.percentile(st, 5)) & (st <= np.percentile(st, 15))].mean()) if len(st) >= 50 else np.nan,
             "z_steep_med": float(np.median(st)) if len(st) >= 50 else np.nan, "n_steep": int(len(st))}
    return {"date": it["properties"]["datetime"][:10], "sat": it["properties"]["platform"], "n_edge": int(len(z)),
            "z_med": float(np.median(z)), "z_p25": float(np.percentile(z, 25)), "z_p10": float(np.percentile(z, 10)),
            "z_b10": float(z[(z >= np.percentile(z, 5)) & (z <= np.percentile(z, 15))].mean()),
            "z_b20": float(z[(z >= np.percentile(z, 10)) & (z <= np.percentile(z, 30))].mean()),
            "area_km2": float(big.sum() * 900 / 1e6), **steep, **nf}


def _token_retry():
    """The token call had no retry: one timeout lost the scene. Retry with backoff (and wait out outages)."""
    import time
    for k in range(6):
        try:
            if time.time() > S._tok["until"]:
                j = requests.get(S.TOKEN, headers=S.H, timeout=60).json()
                S._tok["t"], S._tok["until"] = j["token"], time.time() + 600
            return S._tok["t"]
        except (requests.RequestException, ValueError, KeyError):
            net_wait()
            time.sleep(10 * (k + 1))
    raise RuntimeError("token: no answer")


S.token = _token_retry
SLC_OFF = "2003-05-31"
PART_COLS = ["date", "sat", "n_edge", "z_med", "z_p25", "z_p10", "z_b10", "z_b20", "area_km2", "z_steep_b10",
             "z_steep_med", "n_steep", "z_nf_b10", "z_nf_b20", "z_nf_med", "n_nf", "frac_low", "srtm_flat", "id", "skipped_id"]     # Landsat 7 scan-line corrector failed: striped scenes chop the lake into pieces


def usable(it):
    p = it["properties"]
    return not (p.get("platform") == "landsat-7" and p["datetime"][:10] > SLC_OFF)


def net_wait():
    """Wi-Fi rule: pause over the nightly outage (01:45-03:00) and whenever the internet is down."""
    import time, datetime
    while True:
        h = int(datetime.datetime.now().strftime("%H%M"))
        if not (145 <= h < 300):
            try:
                requests.get("https://planetarycomputer.microsoft.com/api/stac/v1", timeout=15)
                return
            except requests.RequestException:
                pass
        time.sleep(300)


def run(rid, start="2016-01-01", end="2026-12-31", only_ids=None, part=None):
    gm = depthmap.load(rid)
    b = gm["bbox"]
    pad = 0.01
    bounds = (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)
    lon, lat = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    FLAT[rid] = srtm_lake_level(bounds)
    print(f"{rid}: SRTM Feb-2000 lake surface at {FLAT[rid]:.0f} m", flush=True)
    body_items = S.items(lon, lat, start, end)
    rows, done = [], set()
    old_part = part
    if part is not None:                            # v2 rows (with flat-water masking) go to their own file
        part = part.with_name(part.name.replace(".part.csv", ".nf.part.csv"))
    for pf in [old_part, part]:                     # resume: skip scenes already measured in either file
        if pf is not None and pf.exists() and pf != part:   # old file may mix row widths: just collect scene ids
            import re as _re
            done |= set(_re.findall(r"\b(L[CTE]0\d_\S+?)(?=[,\s]|$)", pf.read_text(encoding="utf-8", errors="ignore")))
            continue
        if pf is not None and pf.exists():
            prev = pd.read_csv(pf, dtype=str)
            prev = prev[prev["date"].astype(str).str.match(r"\d{4}-")] if "date" in prev else prev.iloc[:0]
            done |= set(prev.get("id", pd.Series(dtype=str)).dropna())
            if pf == part:
                pr = pd.read_csv(pf)
                pr = pr[pr["date"].astype(str).str.match(r"\d{4}-") & pr["id"].notna()]
                rows += pr.drop(columns=["skipped_id"], errors="ignore").to_dict("records")
                done |= set(pd.read_csv(pf, dtype=str).get("skipped_id", pd.Series(dtype=str)).dropna())
    todo = [it for it in body_items if it["properties"].get("eo:cloud_cover", 100) <= 20 and it["id"] not in done
            and usable(it) and (only_ids is None or it["id"] in only_ids)]
    cap = int(__import__("os").environ.get("WL_PER_YEAR", "0"))
    if cap:   # big lakes: at most `cap` photos a year (already-measured ones count), clearest first, spread over months
        from collections import defaultdict
        have = defaultdict(int)
        for it in body_items:
            if it["id"] in done:
                have[it["properties"]["datetime"][:4]] += 1
        by_year = defaultdict(list)
        for it in todo:
            by_year[it["properties"]["datetime"][:4]].append(it)
        keep = []
        for y, its in by_year.items():
            room = cap - have[y]
            if room <= 0:
                continue
            its.sort(key=lambda i: i["properties"].get("eo:cloud_cover", 100))
            seen_m, picked = set(), []
            for it in its:                           # first pass: one per month
                mth = it["properties"]["datetime"][5:7]
                if mth not in seen_m and len(picked) < room:
                    picked.append(it); seen_m.add(mth)
            for it in its:                           # then fill with the clearest left
                if len(picked) >= room:
                    break
                if it not in picked:
                    picked.append(it)
            keep += picked
        print(f"{rid}: capped at {cap} photos a year: {len(keep)} of {len(todo)} left", flush=True)
        todo = keep
    print(f"{rid}: {len(todo)} scenes to measure", flush=True)
    import threading
    from concurrent.futures import ThreadPoolExecutor
    lock = threading.Lock()

    def one(it):
        for k in range(3):
            net_wait()
            try:
                r = edge_level(rid, it, bounds)
                rec = {**r, "id": it["id"]} if r else {"id": it["id"], "skipped_id": it["id"]}
                with lock:
                    if r:
                        rows.append(rec)
                    if part is not None:
                        pd.DataFrame([rec]).reindex(columns=PART_COLS).to_csv(part, mode="a", header=not part.exists(), index=False)
                return
            except Exception as e:  # noqa: BLE001
                err = e
                import time
                time.sleep(15 * (k + 1))
        print(" ", it["id"], type(err).__name__, str(err)[:80], flush=True)

    with ThreadPoolExecutor(int(__import__("os").environ.get("WL_THREADS", "4"))) as ex:
        list(ex.map(one, todo))
    rows = [r for r in rows if not (r.get("sat") == "landsat-7" and str(r.get("date"))[:10] > SLC_OFF)]
    d = pd.DataFrame(rows)
    off = store.read_df(rid, "official_daily", ["date"])
    if off is None:
        off = store.read_df(rid, "cwc_weekly", ["date"])
    d["date"] = pd.to_datetime(d.date)
    if off is not None and len(d):
        d = pd.merge_asof(d.sort_values("date"), off[["date", "level_m"]].dropna().sort_values("date"), on="date",
                          direction="nearest", tolerance=pd.Timedelta(days=0 if "live_storage_mcm" in off else 3))
    else:
        d["level_m"] = np.nan
    return d


if __name__ == "__main__":
    # usage: waterline.py <rid> <start> <end> [tag] [--retry-log <log>]   (checkpoints to <rid>_waterline<tag>.part.csv)
    import re
    args = [a for a in sys.argv[1:]]
    retry_log = None
    if "--retry-log" in args:
        i = args.index("--retry-log"); retry_log = args[i + 1]; del args[i:i + 2]
    rid = args[0]
    tag = args[3] if len(args) > 3 else ""
    SP = Path(r"D:\ris-tools\silt_research")
    out = SP / f"{rid}_waterline{tag}.csv"
    if retry_log:                                   # redo only the scenes that failed (e.g. during a Wi-Fi outage)
        ids = set(re.findall(r"^\s+(L[CTE]0\S+)\s", open(retry_log, encoding="utf-8", errors="ignore").read(), re.M))
        print(f"retrying {len(ids)} failed scenes", flush=True)
        d_new = run(rid, args[1], args[2], only_ids=ids, part=SP / f"{rid}_waterline{tag}.retry.part.csv")
        old_d = pd.read_csv(out, parse_dates=["date"]) if out.exists() else pd.DataFrame()
        d = pd.concat([old_d, d_new.drop(columns=["id"], errors="ignore")]).drop_duplicates(["date", "sat"]).sort_values("date")
        d = d[~((d.sat == "landsat-7") & (d.date.astype(str).str[:10] > SLC_OFF))]
    else:
        d = run(rid, *args[1:3], part=SP / f"{rid}_waterline{tag}.part.csv")
    d.to_csv(out, index=False)
    q = d.dropna(subset=["level_m"])
    import warnings; warnings.filterwarnings('ignore')
    for k in ("z_med", "z_p25", "z_p10", "z_b10", "z_b20", "z_steep_b10", "z_steep_med"):
        e = (q[k] - q.level_m).dropna() if k in q else pd.Series(dtype=float)
        if len(e) == 0:
            print(f"{k}: no gauge days in this window"); continue
        off = e.median()
        print(f"{k}: n={len(q)} offset {off:+.2f} m, scatter after offset: median |err| {np.median(abs(e - off)):.2f} m, "
              f"90% within {np.percentile(abs(e - off), 90):.2f} m, corr {q[k].corr(q.level_m):.3f}")
    print(q[["date", "level_m", "z_med", "z_p25", "n_edge", "area_km2"]].round(2).to_string(index=False))
