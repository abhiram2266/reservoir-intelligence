"""Is there lake water outside the saved boundary (zone)? No survey. For a dam: JRC maximum water and Sentinel-2 water (3 clearest images on the highest-level days) inside the zone, and joined
to it within 3 km, split by ground height against the official full level. usage: zone_check.py <gdw id>"""
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import ee, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from shapely.geometry import shape
from ris import catalog, gee, satsilt, store, water
g = int(sys.argv[1]); rid = f"gdw-{g}"; res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); gee.init()
z = store.read_json(rid, "zone"); poly = gee.to_ee(shape(z["geojson"]).buffer(0)); dz = (store.read_json(rid, "datum") or {}).get("offset_m") or 0; full = satsilt.levels(rid)[0]; full = full + dz if full else z["top_m"]
near = poly.buffer(3000, 60); inz = ee.Image(0).paint(poly, 1); dem = ee.ImageCollection(water.DEM_ID).select("DEM").mosaic(); jrc = ee.Image(water.JRC).select("max_extent").unmask(0).eq(1)
low = dem.lte(full + 3); km = ee.Image.pixelArea().divide(1e6)


def joined(w):          # water connected to the zone's own water (within 3 km)
    c = ee.Image(1).updateMask(w.Or(inz)).cumulativeCost(inz.selfMask(), 3000); return c.lt(3000).unmask(0).And(inz.Not())


def parts(w):
    out = joined(w); return [km.updateMask(w.And(inz)), km.updateMask(out.And(low)), km.updateMask(out.And(low.Not()))]


p = store.read_df(rid, "pairs", ["date"]); p = p[(p.date >= "2017-01-01")].sort_values("level_m", ascending=False).drop_duplicates("date"); im = parts(jrc); names = ["jrc_in", "jrc_out_low", "jrc_out_high"]; days = []
for d in p.date.head(25):
    if len(days) == 3: break
    c = ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(near).filterDate(str((d - pd.Timedelta(days=4)).date()), str((d + pd.Timedelta(days=5)).date())).filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 8))
    if gee.getinfo_retry(c.size()) == 0: continue
    m = c.median(); w = m.normalizedDifference(["B3", "B11"]).gt(0).unmask(0); im += parts(w); names += [f"s2_{len(days)}_{k}" for k in ("in", "out_low", "out_high")]; days.append((str(d.date()), round(float(p[p.date == d].level_m.iloc[0]), 2)))
v = gee.getinfo_retry(ee.Image.cat(im).rename(names).reduceRegion(ee.Reducer.sum(), near, 30, maxPixels=1e9, tileScale=4))
print(rid, res.name[:20], "| zone", z["zone_km2"], "top", round(z["top_m"], 1), "full+datum", round(full, 1), "|", {k: round(v[k], 1) for k in names}, days, flush=True)
