"""Place training lakes that have no GDW match: national dam register (NRLD) name + state -> coordinates -> nearest
GDW lake outline within 3 km whose capacity is within x3 of the book capacity (guard against wrong matches).
Writes data/benchmark/gap1_lake_gdw_extra.csv (lake, GDW_ID, how)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd, geopandas as gpd
from rapidfuzz import fuzz, process
from shapely.geometry import Point
ROOT = Path(__file__).resolve().parents[2]
d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
sh = pd.read_csv(ROOT / "data/benchmark/gap1_dam_shape.csv").drop_duplicates("lake")[["lake", "GDW_ID"]]
L = d.drop_duplicates("lake").merge(sh, on="lake", how="left"); miss = L[L.GDW_ID.isna()]
nr = pd.read_parquet(ROOT / "data/official/nrld.parquet"); nr = nr[nr.coord_ok.fillna(False).astype(bool)]
cat = pd.read_parquet(ROOT / "data/catalog.parquet", columns=["gdw_id", "cap_mcm", "country"])
cat = cat[cat.country.str.lower().eq("india")].set_index("gdw_id")
P = gpd.read_parquet(ROOT / "data/reservoir_polygons.parquet"); P = P[P.gdw_id.isin(cat.index)].reset_index(drop=True)
P = P.to_crs(3857); sidx = P.sindex
out = []
for r in miss.itertuples():
    c = nr[nr.state.str.lower() == str(r.state).lower()]
    if not len(c):
        continue
    words = str(r.name_river).split(); best = None
    for q in {words[0], " ".join(words[: max(1, len(words) // 2)])}:
        m = process.extractOne(q, c.name.tolist(), scorer=fuzz.WRatio)
        if m and m[1] >= 90 and (best is None or m[1] > best[1]):
            best = m
    if not best:
        continue
    row = c[c.name == best[0]].iloc[0]
    pt = gpd.GeoSeries([Point(row.longitude, row.latitude)], crs=4326).to_crs(3857).iloc[0]
    cand = P.iloc[list(sidx.query(pt.buffer(3000)))]
    if not len(cand):
        continue
    cand = cand.assign(dist=cand.distance(pt)).sort_values("dist")
    for c2 in cand.itertuples():
        cap = cat.loc[c2.gdw_id, "cap_mcm"]
        if cap == cap and cap > 0 and 1 / 3 <= cap / r.gross0 <= 3:
            out.append({"lake": r.lake, "GDW_ID": c2.gdw_id, "how": f"NRLD '{best[0]}' {c2.dist:.0f} m"}); break
o = pd.DataFrame(out); o.to_csv(ROOT / "data/benchmark/gap1_lake_gdw_extra.csv", index=False)
print(f"unmatched {len(miss)} -> placed {len(o)}")
