"""'How full is the lake kept?' for every training lake, from the JRC Global Surface Water occurrence map
(1984-2021, % of time each 30 m pixel was water; Pekel et al. 2016, via Microsoft Planetary Computer). No survey,
no gauge. Clues inside the GDW lake outline (buffered 300 m), over pixels ever wet:
  occ_mean : mean occurrence            (high = the lake is kept near full)
  core     : share of pixels wet >= 90 % of the time
  occ_p25  : 25th percentile of occurrence
Writes data/benchmark/gap1_fullness.csv (lake, gdw_id, clues). Resumable."""
import sys, time
from pathlib import Path
import numpy as np, pandas as pd, geopandas as gpd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltplace import _pc  # noqa: E402
import rasterio  # noqa: E402
from rasterio.mask import mask  # noqa: E402

OUT = ROOT / "data/benchmark/gap1_fullness.csv"
d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
sh = pd.read_csv(ROOT / "data/benchmark/gap1_dam_shape.csv").drop_duplicates("lake")[["lake", "GDW_ID"]]
L = d[["lake"]].drop_duplicates().merge(sh, on="lake", how="left").dropna(subset=["GDW_ID"])
X = ROOT / "data/benchmark/gap1_lake_gdw_extra.csv"   # lakes placed via the dam register (lake_gdw_extra.py)
if X.exists():
    L = pd.concat([L, pd.read_csv(X)[["lake", "GDW_ID"]]], ignore_index=True).drop_duplicates("lake")
P = gpd.read_parquet(ROOT / "data/reservoir_polygons.parquet").set_index("gdw_id")
done = set(pd.read_csv(OUT).lake) if OUT.exists() else set()
rows = []
for i, r in enumerate(L.itertuples()):
    gid = int(r.GDW_ID)
    if r.lake in done or gid not in P.index:
        continue
    geom = P.loc[gid, "geometry"]
    geom = geom.iloc[0] if hasattr(geom, "iloc") else geom
    lat = geom.centroid.y
    buf = geom.buffer(300 / (111320 * np.cos(np.radians(lat))))
    b = list(buf.bounds); vals = []
    for k in range(3):
        try:
            feats, tok = _pc("jrc-gsw", b)
            for it in feats:
                with rasterio.open(f"{it['assets']['occurrence']['href']}?{tok}") as src:
                    try:
                        a, _ = mask(src, [buf.__geo_interface__], crop=True, filled=True, nodata=255)
                    except ValueError:
                        continue
                    v = a[0].ravel(); vals.append(v[(v > 0) & (v <= 100)])
            break
        except Exception as e:  # noqa: BLE001
            print("retry", gid, type(e).__name__); time.sleep(10 * (k + 1)); vals = []
    v = np.concatenate(vals) if vals else np.array([])
    if len(v) < 20:
        print(f"{i} {r.lake}: no water pixels"); continue
    row = {"lake": r.lake, "gdw_id": gid, "occ_mean": float(v.mean()), "core": float(np.mean(v >= 90)),
           "occ_p25": float(np.percentile(v, 25)), "pixels": int(len(v))}
    rows.append(row); print(f"{i} {r.lake}: mean {row['occ_mean']:.0f}%  core {row['core']:.2f}")
    if len(rows) % 10 == 0:
        old = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame()
        pd.concat([old, pd.DataFrame(rows)], ignore_index=True).to_csv(OUT, index=False); rows = []
old = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame()
pd.concat([old, pd.DataFrame(rows)], ignore_index=True).to_csv(OUT, index=False)
print("DONE", len(pd.read_csv(OUT)))
