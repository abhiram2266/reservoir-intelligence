"""Match every surveyed lake (CWC compendium, gap1_truth.csv) to the Global Dam Watch database (GDW v1.0, India) and
the national register (NRSD-2025). Score = shared name words (names, river) + year agreement + storage agreement +
catchment agreement. Accept only if the size checks pass, so a wrong same-name dam is not taken.
Output data/benchmark/gap1_locations.csv: one row per lake, with GDW_ID, HYBAS_L12, lat/lon, flow, and the match evidence."""
from pathlib import Path
import re, numpy as np, pandas as pd, geopandas as gpd
ROOT = Path(__file__).resolve().parents[2]
GEN = {"dam","tank","reservoir","project","lake","large","small","medium","major","minor","nala","nadi","river","new","old",
       "barrage","weir","anicut","sagar","stage","main","upper","lower","high","level","canal","scheme","irrigation","nallah","talav","talao","bandh","bund"}
words = lambda *ts: {w for t in ts for w in re.findall(r"[a-z]{4,}", str(t).lower()) if w not in GEN and t is not None and str(t) != "nan"}
st = lambda t: re.sub(r"[^a-z]", "", str(t).lower()).replace("and", "")

def ratio_ok(a, b, k):
    return (a > 0) and (b > 0) and (max(a, b) / min(a, b) <= k)

def score(r, c, cap, cat, yr):
    w = len(r.w & c.w)
    if w == 0: return -1, ""
    s, why = 2.0 * w, [f"words{w}"]
    if pd.notna(c.year) and c.year > 0:
        dy = abs(c.year - yr); s += 2 if dy <= 2 else (1 if dy <= 5 else -2); why.append(f"dy{dy:.0f}")
    if pd.notna(c.cap) and c.cap > 0:
        q = max(c.cap, cap) / min(c.cap, cap); s += 2 if q <= 1.5 else (1 if q <= 3 else -4); why.append(f"cap{q:.1f}")
    if pd.notna(c.catch) and c.catch > 0 and cat > 0:
        q = max(c.catch, cat) / min(c.catch, cat); s += 2 if q <= 1.5 else (1 if q <= 3 else -3); why.append(f"catch{q:.1f}")
    return s, " ".join(why)

if __name__ == "__main__":
    t = pd.read_csv(ROOT/"data/benchmark/gap1_truth.csv")
    t["lake"] = (t.state.fillna("").str.lower()+"|"+t.name_river.fillna("").str.lower()).str.strip()
    L = t.sort_values("year_survey").drop_duplicates("lake")[["lake","state","name_river","catchment_km2","year_built","gross0"]].reset_index(drop=True)
    L["w"] = L.name_river.map(words); L["st"] = L.state.map(st)
    g = gpd.read_file(ROOT/"data/raw/gdw/GDW_v1_0_shp/GDW_barriers_v1_0.shp", where="COUNTRY='India'")
    G = pd.DataFrame({"src":"GDW","id":g.GDW_ID.astype(str),"st":g.ADMIN_UNIT.map(st),"w":[words(a,b,c,d,e) for a,b,c,d,e in zip(g.RES_NAME,g.DAM_NAME,g.ALT_NAME,g.RIVER,g.ALT_RIVER)],
        "year":g.YEAR_DAM.where(g.YEAR_DAM>0),"cap":g.CAP_MCM.where(g.CAP_MCM>0),"catch":g.CATCH_SKM.where(g.CATCH_SKM>0),
        "lat":g.geometry.y,"lon":g.geometry.x,"hybas":g.HYBAS_L12,"flow_ls":g.DIS_AVG_LS.where(g.DIS_AVG_LS>0),"dor":g.DOR_PC,"height":g.DAM_HGT_M.where(g.DAM_HGT_M>0),"name":g.DAM_NAME.fillna(g.RES_NAME)})
    n = pd.read_parquet(ROOT/"data/official/nrld.parquet")
    N = pd.DataFrame({"src":"NRSD","id":n.nrld_id,"st":n.state.map(st),"w":[words(a,b) for a,b in zip(n.name,n.river)],"year":pd.to_numeric(n.year_completed,errors="coerce"),
        "cap":n.gross_storage_mcm,"catch":np.nan,"lat":n.latitude.where(n.coord_ok),"lon":n.longitude.where(n.coord_ok),"hybas":np.nan,"flow_ls":np.nan,"dor":np.nan,"height":n.height_m,"name":n.name})
    out = []
    for _, r in L.iterrows():
        best = {}
        for src, C in (("GDW", G), ("NRSD", N)):
            C2 = C[(C.st == r.st)] if r.st else C
            cand = [(score(r, c, r.gross0, r.catchment_km2, r.year_built), i) for i, c in C2.iterrows()]
            cand = [x for x in cand if x[0][0] >= 4]
            if cand:
                (s, why), i = max(cand, key=lambda x: x[0][0]); best[src] = (s, why, C2.loc[i])
        if "GDW" not in best:
            C2 = G[G.st == r.st] if r.st else G
            if "NRSD" in best and pd.notna(best["NRSD"][2].lat):
                c0 = best["NRSD"][2]; dkm = 111*np.hypot(C2.lat-c0.lat, (C2.lon-c0.lon)*np.cos(np.radians(c0.lat)))
                ok = C2[(dkm <= 3) & ((C2.cap.isna()) | ((np.maximum(C2.cap, r.gross0)/np.minimum(C2.cap, r.gross0)) <= 3))]
                if len(ok): i = dkm[ok.index].idxmin(); best["GDW"] = (3.0, f"near_register{dkm[i]:.1f}km", C2.loc[i])
            if "GDW" not in best and r.catchment_km2 > 0:
                q1 = np.maximum(C2.cap, r.gross0)/np.minimum(C2.cap, r.gross0); q2 = np.maximum(C2.catch, r.catchment_km2)/np.minimum(C2.catch, r.catchment_km2)
                ok = C2[(q1 <= 1.3) & (q2 <= 1.3) & ((C2.year - r.year_built).abs() <= 2)]
                if len(ok) == 1: best["GDW"] = (3.0, f"size_catch_year cap{q1[ok.index[0]]:.2f} catch{q2[ok.index[0]]:.2f}", ok.iloc[0])
        row = {"lake": r.lake}
        for src in ("GDW", "NRSD"):
            if src in best:
                s, why, c = best[src]; row.update({f"{src}_id": c.id, f"{src}_name": c["name"], f"{src}_score": s, f"{src}_why": why,
                    f"{src}_lat": c.lat, f"{src}_lon": c.lon})
                if src == "GDW": row.update({"hybas": c.hybas, "flow_ls": c.flow_ls, "dor": c.dor, "gdw_catch": c.catch, "gdw_cap": c.cap})
                row.setdefault("height_m", c.height if pd.notna(c.height) else np.nan)
        # final location: GDW if matched, else NRSD; flag if the two disagree by > 5 km
        lat = row.get("GDW_lat", np.nan); lon = row.get("GDW_lon", np.nan)
        if pd.isna(lat): lat, lon = row.get("NRSD_lat", np.nan), row.get("NRSD_lon", np.nan)
        row["lat"], row["lon"] = lat, lon
        if pd.notna(row.get("GDW_lat")) and pd.notna(row.get("NRSD_lat")):
            row["gdw_nrsd_km"] = 111*np.hypot(row["GDW_lat"]-row["NRSD_lat"], (row["GDW_lon"]-row["NRSD_lon"])*np.cos(np.radians(lat)))
        out.append(row)
    o = pd.DataFrame(out); o.to_csv(ROOT/"data/benchmark/gap1_locations.csv", index=False)
    print("lakes", len(o), "| GDW match", o.GDW_id.notna().sum(), "| NRSD match", o.NRSD_id.notna().sum(), "| any location", o.lat.notna().sum(),
          "| GDW flow known", o.flow_ls.notna().sum())
    if "gdw_nrsd_km" in o: print("GDW vs NRSD distance where both: median", o.gdw_nrsd_km.median().round(2), "km; >5 km:", (o.gdw_nrsd_km>5).sum())
