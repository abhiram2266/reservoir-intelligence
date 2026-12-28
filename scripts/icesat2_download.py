"""Download ICESat-2 ATL08 ground heights over exposed reservoir beds (laser profiles of the bed).

Only what is useful is kept:
  * passes over each reservoir's water zone (NASA Harmony cuts each file to the zone's box);
  * only on dates when the water was low (official level at or below MDDL + LOW_SHARE x (FRL - MDDL)),
    so part of the bed was dry and the laser hit ground, not water; with no gauge, only April-July passes;
  * each file is reduced at once to a small table (20 m ground heights + quality fields) and deleted.

Output: data/icesat2/<rid>.parquet (lon, lat, time, h_te_m ellipsoidal, uncertainty, slope, photons, flags).
Resumable: each granule is saved and listed in data/icesat2/<rid>.done.json as soon as it arrives; files
left on disk by a stopped run are used on the next start, so nothing finished is downloaded twice.

    python scripts/icesat2_download.py                 # all linked reservoirs
    python scripts/icesat2_download.py --ids 336 1666
    python scripts/icesat2_download.py --india-min-km2 10   # every other Indian reservoir >= 10 km2
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

LOW_SHARE = 0.6
DRY_MONTHS = (4, 5, 6, 7)   # no gauge: pre-monsoon months; on gauged Indian reservoirs 69-84% of these days are low
COLLECTION = "C3565574177-NSIDC_CPRD"      # ATL08 v007 (cloud)
OUT = ROOT / "data" / "icesat2"
TMP = ROOT / "data" / "raw" / "icesat2"
EPOCH = pd.Timestamp("2018-01-01")          # ATLAS standard data product epoch (GPS, leap seconds ignored)
BATCH = 40
WORKERS = 6


def low_water_granules(rid: str, bbox: list[float]) -> list[tuple[str, str]]:
    import earthaccess
    from ris import store
    gr = earthaccess.search_data(short_name="ATL08", version="007", bounding_box=tuple(bbox),
                                 temporal=("2018-10-01", "2026-12-31"))
    rows = [(x["umm"]["GranuleUR"], x["umm"]["TemporalExtent"]["RangeDateTime"]["BeginningDateTime"][:10])
            for x in gr]
    off = store.read_df(rid, "official_daily", ["date"])
    if off is None or not len(off) or off.frl_m.isna().all():
        return [(ur, d) for ur, d in rows if int(d[5:7]) in DRY_MONTHS]   # no gauge: dry season only
    frl, mddl = off.frl_m.dropna().iloc[-1], off.mddl_m.dropna().iloc[-1]
    lv = off.dropna(subset=["level_m"]).drop_duplicates("date").set_index("date").level_m.sort_index()
    keep = []
    for ur, d in rows:
        near = lv.reindex([pd.Timestamp(d)], method="nearest", tolerance=pd.Timedelta(days=3)).iloc[0]
        if pd.notna(near) and near <= mddl + LOW_SHARE * (frl - mddl):
            keep.append((ur, d))
    return keep


def extract(path: Path) -> pd.DataFrame:
    import h5py
    rows = []
    with h5py.File(path, "r") as f:
        for b in [k for k in f.keys() if k.startswith("gt")]:
            ls = f[b].get("land_segments")
            if ls is None or "latitude_20m" not in ls:
                continue
            n = ls["latitude"].shape[0]
            if n == 0:
                continue
            lat20, lon20 = ls["latitude_20m"][:], ls["longitude_20m"][:]
            h20 = ls["terrain/h_te_best_fit_20m"][:]
            seg = {k: np.repeat(ls[k][:], lat20.shape[1]) for k in ("delta_time", "night_flag",
                                                                  "segment_watermask", "cloud_flag_atm")}
            seg["h_te_uncertainty"] = np.repeat(ls["terrain/h_te_uncertainty"][:], lat20.shape[1])
            seg["terrain_slope"] = np.repeat(ls["terrain/terrain_slope"][:], lat20.shape[1])
            seg["n_te_photons"] = np.repeat(ls["terrain/n_te_photons"][:], lat20.shape[1])
            d = pd.DataFrame({"lat": lat20.ravel(), "lon": lon20.ravel(), "h_te_m": h20.ravel(), **seg})
            d["beam"] = b
            rows.append(d)
    if not rows:
        return pd.DataFrame()
    d = pd.concat(rows, ignore_index=True)
    d = d[(d.h_te_m < 1e30) & (d.h_te_m > -500) & d.lat.between(-90, 90)]
    d["time"] = EPOCH + pd.to_timedelta(d.delta_time, unit="s")
    d["granule"] = path.name
    return d.drop(columns="delta_time")


def _fetch(client, url: str, tmp: Path, tries: int = 5) -> str | None:
    """Download one result file; a broken transfer only repeats this file, not the whole batch."""
    for attempt in range(tries):
        try:
            return client.download(url, directory=str(tmp), overwrite=True).result()
        except Exception as e:  # noqa: BLE001
            print(f"  retry {attempt + 1}: {url.rsplit('/', 1)[-1][:60]} ({type(e).__name__})", flush=True)
            time.sleep(10 * (attempt + 1))
    return None


_LOCK = threading.Lock()


def _save(rid: str, path: Path, ur: str | None, done: set[str]) -> float:
    """Reduce one downloaded file to ground heights, add them to <rid>.parquet, mark the granule done,
    delete the file. Done straight after each file arrives, so a stop loses at most the files in flight.
    Writes go to a temp file first and are then swapped in, so a kill never leaves a broken table."""
    out_p, done_p = OUT / f"{rid}.parquet", OUT / f"{rid}.done.json"
    mb = path.stat().st_size / 1e6
    try:
        new = extract(path)
    except Exception as e:  # noqa: BLE001  (half-written file from an interrupted run: fetch again later)
        print(f"  {path.name}: unreadable ({type(e).__name__}), will fetch again", flush=True)
        path.unlink(missing_ok=True)
        return 0.0
    with _LOCK:
        if len(new):
            old = pd.read_parquet(out_p) if out_p.exists() else None
            d = pd.concat([old, new] if old is not None else [new], ignore_index=True)
            d = d.drop_duplicates(["granule", "beam", "lat", "lon"])
            tmp = out_p.with_suffix(".tmp")
            d.to_parquet(tmp, index=False)
            os.replace(tmp, out_p)
        if ur is None:          # leftover file: find its granule from the name
            ur = path.name.split("_", 1)[1].replace("_subsetted.h5", ".h5")
        done.add(ur)
        tmp = done_p.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(done)))
        os.replace(tmp, done_p)
    path.unlink(missing_ok=True)
    return mb


def run_one(gid: int, client) -> str:
    from harmony import BBox, Collection, Request
    from ris import catalog, store, water
    rid = f"gdw-{gid}"
    done_p = OUT / f"{rid}.done.json"
    done = set(json.loads(done_p.read_text())) if done_p.exists() else set()
    tmp = TMP / rid
    tmp.mkdir(parents=True, exist_ok=True)
    mb = sum(_save(rid, f, None, done) for f in sorted(tmp.glob("*.h5")))   # files left by a stopped run
    z = store.read_json(rid, "zone")
    if not z or not z.get("bbox"):
        res = catalog.get_reservoir(gid)
        z = water.zone_info(res, res.polygon)
    keep = low_water_granules(rid, z["bbox"])
    todo = [ur for ur, _ in keep if ur not in done]
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        req = Request(collection=Collection(id=COLLECTION), spatial=BBox(*z["bbox"]), granule_name=batch)
        try:
            jid = client.submit(req)
            client.wait_for_processing(jid, show_progress=False)
            urls = list(client.result_urls(jid))
        except Exception as e:  # noqa: BLE001
            print(f"  {rid} batch {i // BATCH}: job failed {type(e).__name__}: {str(e)[:120]}", flush=True)
            continue

        def one(u: str) -> float:
            f = _fetch(client, u, tmp)
            if not f:
                return 0.0
            name = Path(f).name
            ur = next((g for g in batch if g.rsplit(".", 1)[0] in name), None)
            return _save(rid, Path(f), ur, done)

        with ThreadPoolExecutor(WORKERS) as ex:                      # parallel: NASA limits each stream
            mb += sum(ex.map(one, urls))
    out_p = OUT / f"{rid}.parquet"
    n = len(pd.read_parquet(out_p)) if out_p.exists() else 0
    check = ""
    try:                                                              # use the new points straight away
        from ris import validate
        res = catalog.get_reservoir(gid)
        c = validate.icesat2_curve(res) or {}
        validate.laser_fix(res)
        validate.icesat2_bed(res)
        if c.get("usable"):
            check = f"; curve check {c['median_abs_error_m']} m, bias {c['bias_m']:+} m"
    except Exception as e:  # noqa: BLE001
        check = f"; check failed {type(e).__name__}"
    return f"{rid}: {len(keep)} low-water passes, {len(todo)} fetched now ({mb:,.0f} MB), {n:,} ground points{check}"


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    import earthaccess
    from harmony import Client
    from ris import gee, links
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*", type=int)
    ap.add_argument("--india-min-km2", type=float, help="all other Indian reservoirs at least this big, largest first")
    ap.add_argument("--worker", type=int, default=0, help="with --workers n: take every n-th reservoir from this one")
    ap.add_argument("--workers", type=int, default=1, help="split the list between this many side-by-side runs")
    a = ap.parse_args()
    earthaccess.login(strategy="environment")
    gee.init()
    client = Client(auth=(os.environ["EARTHDATA_USERNAME"], os.environ["EARTHDATA_PASSWORD"]))
    OUT.mkdir(parents=True, exist_ok=True)
    ids = a.ids or list(links.LINKS)
    if a.india_min_km2:
        from ris import catalog
        c = catalog.load_catalog()
        c = c[(c.country == "India") & (c.area_skm >= a.india_min_km2) & c.has_polygon
              & ~c.gdw_id.isin(list(links.LINKS))].sort_values("area_skm", ascending=False)
        ids = [int(g) for g in c.gdw_id]
    ids = ids[a.worker::a.workers]           # NASA Harmony queue waits dominate, so side-by-side runs help
    for gid in ids:
        try:
            print(run_one(gid, client), flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"gdw-{gid}: FAILED {type(e).__name__}: {e}", flush=True)


if __name__ == "__main__":
    main()
