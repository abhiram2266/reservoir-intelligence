"""Picture to check by eye: photo with the saved boundary (yellow) and joined water outside it seen in 2+ image sets (red). usage: zone_picture.py <out dir> <gdw id> ..."""
import sys, urllib.request, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import ee
sys.path.insert(0, str(Path(__file__).resolve().parent))
import zone_check as Z
Z.gee.init()
for g in sys.argv[2:]:
    rid = f"gdw-{g}"; res = Z.catalog.Reservoir.from_dict(Z.store.read_json(rid, "reservoir")); z, shp, near, ims, days, top = Z.setup(res); d = days[0]
    c = ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(near).filterDate(str((d - Z.pd.Timedelta(days=4)).date()), str((d + Z.pd.Timedelta(days=5)).date())).filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 8)).median()
    two = ims[0][1].add(ims[1][1]).add(ims[2][1]).gte(2) if len(ims) == 3 else ims[0][1]
    rgb = c.select(["B4", "B3", "B2"]).visualize(min=0, max=2500); edge = ee.Image(0).paint(Z.gee.to_ee(shp), 1, 2).selfMask().visualize(palette=["ffff00"])
    u = ee.ImageCollection([rgb, two.selfMask().visualize(palette=["ff0000"]), edge]).mosaic().getThumbURL(dict(region=near.bounds(), dimensions=900, format="png"))
    f = Path(sys.argv[1]) / f"{rid}.png"; f.write_bytes(urllib.request.urlopen(u, timeout=170).read()); print(f, flush=True)
