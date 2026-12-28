"""Catchment physics for every located survey lake (input: gap1_locations.csv).
1. Basin: among HydroBASINS lev-12 basins within 5 km of the dam point, the one whose upstream area best matches the
   surveyed catchment (accepted if within x2; flagged otherwise).
2. HydroATLAS upstream attributes of that basin (Linke et al. 2019): flow, rain, slope, soil erosion, land cover ...
3. Upstream dams (GDW v1.0, India): share of the lake's catchment that sits behind an older dam, averaged over the
   years between filling and survey (a dam only shields the lake after it was built).
4. Brune-type trap share from capacity / yearly inflow, and one physics index:
   expected filled share = erosion x area^0.875 x trap x (1 - shielded) x age / capacity  (relative units).
Output: data/benchmark/gap1_catch_feats.csv (one row per lake)."""
from pathlib import Path
from collections import defaultdict
import numpy as np, pandas as pd, geopandas as gpd
from shapely.geometry import Point
ROOT = Path(__file__).resolve().parents[2]
B = pd.read_parquet(ROOT/"data/raw/hydroatlas/basinatlas_india.parquet"); B["HYBAS_ID"] = B.HYBAS_ID.astype("int64"); B["NEXT_DOWN"] = B.NEXT_DOWN.astype("int64")
B = B.set_index("HYBAS_ID")
geo = gpd.read_file(ROOT/"data/raw/hydrobasins12/basins_india.gpkg", columns=["HYBAS_ID"]); geo["HYBAS_ID"] = geo.HYBAS_ID.astype("int64")
up = defaultdict(list)
for h, nd in B.NEXT_DOWN.items():
    if nd: up[nd].append(h)
def upstream(h):
    seen, st = {h}, [h]
    while st:
        for u in up.get(st.pop(), ()):
            if u not in seen: seen.add(u); st.append(u)
    return seen

loc = pd.read_csv(ROOT/"data/benchmark/gap1_locations.csv")
t = pd.read_csv(ROOT/"data/benchmark/gap1_truth.csv")
t["lake"] = (t.state.fillna("").str.lower()+"|"+t.name_river.fillna("").str.lower()).str.strip()
facts = t.sort_values("year_survey").groupby("lake").agg(catch=("catchment_km2","first"), built=("year_built","first"), gross0=("gross0","first"),
                                                          last_survey=("year_survey","max"))
g = gpd.read_file(ROOT/"data/raw/gdw/GDW_v1_0_shp/GDW_barriers_v1_0.shp", where="COUNTRY='India'")
g = g[g.HYBAS_L12.isin(B.index)]
dams_in = defaultdict(list)
for _, d in g.iterrows(): dams_in[int(d.HYBAS_L12)].append((d.GDW_ID, d.YEAR_DAM if d.YEAR_DAM > 0 else np.nan, d.CAP_MCM if d.CAP_MCM > 0 else 0.0))
sidx = geo.sindex
rows = []
for _, r in loc[loc.lat.notna()].iterrows():
    f = facts.loc[r.lake]; p = Point(r.lon, r.lat)
    cand = geo.iloc[sidx.query(p.buffer(0.045))].HYBAS_ID.values          # ~5 km
    cand = [c for c in cand if c in B.index]
    if not cand: continue
    q = np.array([abs(np.log(max(B.at[c, "UP_AREA"], .1) / max(f["catch"], .1))) for c in cand])
    h = int(cand[int(q.argmin())]); ratio = float(np.exp(q.min()))
    A = B.loc[h]; U = upstream(h)
    own = str(r.GDW_id) if pd.notna(r.get("GDW_id")) else None
    # upstream dams (not this one), with build year and capacity; shielded area by year
    ups = [(hb, gid, yr, cap) for hb in U for gid, yr, cap in dams_in.get(hb, ()) if str(gid) != own and hb != h]
    years = np.linspace(f.built, f.last_survey, 6)
    shield = []
    for y in years:
        active = {hb for hb, gid, yr, cap in ups if pd.notna(yr) and yr <= y and cap >= 1.0}
        if not active: shield.append(0.0); continue
        cov = set().union(*(upstream(hb) for hb in active))
        shield.append(min(1.0, B.loc[list(cov), "SUB_AREA"].sum() / A.UP_AREA))
    inflow_mcm = A.dis_m3_pyr * 31.536
    ci = f.gross0 / inflow_mcm if inflow_mcm > 0 else np.nan
    te = 1 - 0.05 / np.sqrt(ci) if ci and ci > 0 else np.nan          # Brune curve, median-curve approximation
    te = float(np.clip(te, 0.05, 1)) if pd.notna(te) else np.nan
    rows.append(dict(lake=r.lake, hybas=h, area_ratio=ratio, up_area=A.UP_AREA, inflow_mcm=inflow_mcm, c_over_i=ci, trap=te,
        shield=float(np.mean(shield)), shield_now=shield[-1], n_up_dams=len(ups), up_cap_mcm=sum(c for *_, c in ups),
        **{k: A[k] for k in B.columns if k not in ("NEXT_DOWN", "SUB_AREA", "UP_AREA")}))
o = pd.DataFrame(rows)
for c in [c for c in o.columns if c.endswith(("_uav", "_sav"))]: o.loc[o[c] <= -999, c] = np.nan
o.to_csv(ROOT/"data/benchmark/gap1_catch_feats.csv", index=False)
print("lakes with catchment physics", len(o), "| basin area within x1.5 of survey", (o.area_ratio <= 1.5).sum(), "| within x2", (o.area_ratio <= 2).sum())
print(o[["area_ratio","c_over_i","trap","shield","n_up_dams","ero_kh_uav","slp_dg_uav","pre_mm_uyr"]].describe().round(3).to_string())
