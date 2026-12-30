"""Is there lake water outside the saved boundary (zone)? No survey. Sentinel-2 water on the three highest-level clear image sets since 2017, inside the zone and joined to it within 3 km, on ground
between the app's own limits (lowest level - 10 m, full level + 3 m) and never past another dam, so the river below the dam and neighbour lakes stay out, as in ris/water.py.
Saves D:/ris-tools/zone_check.csv, skips dams already there. usage: zone_check.py [gdw ids] (none = every dam with areas and levels)"""
import sys, time, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import ee, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from shapely.geometry import Point, shape
from shapely.ops import unary_union
from ris import catalog, gee, satsilt, store, water
OUT = Path("D:/ris-tools/zone_check.csv"); CAT = catalog.load_catalog(); EXTRA = pd.read_csv(ROOT / "data/official/missing_dams.csv")


def limits(rid, z):
    dz = (store.read_json(rid, "datum") or {}).get("offset_m") or 0; full = satsilt.levels(rid)[0]
    return max(z["top_m"], full + dz) if full else z["top_m"], z.get("low_m")


def other_dams(res, shp):
    own = Point(res.lon, res.lat); b = shp.buffer(.03).bounds; near = CAT[CAT.lon.between(b[0], b[2]) & CAT.lat.between(b[1], b[3]) & (CAT.gdw_id.astype(int) != int(res.id[4:]))]
    pts = [Point(r.lon, r.lat) for r in near.itertuples()] + [Point(r.lon, r.lat) for r in EXTRA.itertuples() if b[0] < r.lon < b[2] and b[1] < r.lat < b[3]]
    pts = [p.buffer(water.CUT_RADIUS_DEG) for p in pts if p.distance(own) * 111 >= water.OWN_DAM_KEEP_KM]
    return unary_union(pts) if pts else None


def setup(res):
    """(zone shape, masks and image dates) shared with the repair"""
    rid = res.id; z = store.read_json(rid, "zone"); shp = shape(z["geojson"]).buffer(0); poly = gee.to_ee(shp); top, low = limits(rid, z); near = poly.buffer(3000, 60)
    inz = ee.Image(0).paint(poly, 1); dem = ee.ImageCollection(water.DEM_ID).select("DEM").mosaic(); ok = dem.lte(top + water.ZONE_MARGIN_M)
    if low is not None: ok = ok.And(dem.gte(low - water.ZONE_BELOW_M))
    cut = other_dams(res, shp)
    if cut is not None: ok = ok.And(ee.Image(0).paint(gee.to_ee(cut), 1).Not())
    p = store.read_df(rid, "pairs", ["date"]); p = p[p.date >= "2017-01-01"].sort_values("level_m", ascending=False).drop_duplicates("date"); ims, days = [], []
    for d in p.date.head(25):
        if len(ims) == 3: break
        if any(abs((d - x).days) < 9 for x in days): continue      # three separate image sets, not one counted three times
        c = ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(near).filterDate(str((d - pd.Timedelta(days=4)).date()), str((d + pd.Timedelta(days=5)).date())).filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 8))
        if gee.getinfo_retry(c.size()) == 0: continue
        nd = c.median().normalizedDifference(["B3", "B11"]); seen = gee.getinfo_retry(nd.mask().gt(0).unmask(0).updateMask(inz).rename("s").reduceRegion(ee.Reducer.mean(), poly, 100, maxPixels=1e9))["s"] or 0
        if seen < .97: continue      # the images must show the whole lake (Hatnur: the part at the dam was off the picture)
        w = nd.gt(0).unmask(0); pas = w.And(ok).Or(inz)
        out = ee.Image(1).updateMask(pas).cumulativeCost(inz.selfMask(), 3000).lt(3000).unmask(0).And(inz.Not())
        out = out.reproject("EPSG:3857", None, 30).focalMin(1.5, "square", "pixels").focalMax(1.5, "square", "pixels").And(inz.Not())      # patches 3+ pixels wide only: a thin rim is edge pixels, not lake
        ims.append((w.And(inz), out)); days.append(d)
    return z, shp, near, ims, days, top


def one(rid):
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); z, _, near, ims, days, top = setup(res); r = dict(rid=rid, name=res.name[:24], zone_km2=z["zone_km2"], old_top=z["top_m"], top=top, sets=len(ims))
    if ims:
        km = ee.Image.pixelArea().divide(1e6); im = [km.updateMask(m) for a in ims for m in a]; n = [f"{k}{i}" for i in range(len(ims)) for k in ("in", "out")]
        r.update(gee.getinfo_retry(ee.Image.cat(im).rename(n).reduceRegion(ee.Reducer.sum(), near, 30, maxPixels=1e9, tileScale=4))); r["out_pct"] = pd.Series([r[f"out{i}"] / max(r[f"in{i}"], .01) * 100 for i in range(len(ims))]).median(); r["days"] = " ".join(str(d.date()) for d in days)
    return r


if __name__ == "__main__":
    done = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame(columns=["rid"]); ids = [f"gdw-{g}" for g in sys.argv[1:]] or ["gdw-" + g for g in Path("D:/ris-tools/zone_ids.txt").read_text().split()]
    for t in range(40):
        try: gee.init(); break
        except Exception: time.sleep(20)
    for rid in ids:
        if rid in set(done.rid): continue
        for t in range(6):
            try:
                r = one(rid); done = pd.concat([done, pd.DataFrame([r])], ignore_index=True); done.to_csv(OUT, index=False); print(rid, r["name"], r["sets"], "sets, outside", round(r.get("out_pct") or 0, 1), "%", flush=True); break
            except Exception as e:
                msg = f"{type(e).__name__}: {str(e)[:140]}"
                if not any(k in msg for k in ("Too Many", "concurrency", "429", "timed out", "Capacity", "capacity")): print(rid, "failed", msg, flush=True); break
                time.sleep(15 * (t + 1))
        else: print(rid, "gave up", msg, flush=True)
    print("SCAN DONE", len(done))
