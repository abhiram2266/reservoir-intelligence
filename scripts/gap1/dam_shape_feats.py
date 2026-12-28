"""New dam and lake facts for the silt model (no survey data): lake shape from the Global Dam Watch reservoir polygons
and dam facts from the national register (NRSD-2025). Tested on EXPLORE lakes only (grouped CV by lake).

Lake shape (GDW reservoir polygon, equal-area metres):
  L_km   lake length = long side of the minimum rotated rectangle
  elong  L^2 / area (long, narrow lakes are large)
  sdi    shoreline development = perimeter / (2 sqrt(pi area)) (winding, many arms = large)
  depth  capacity / area (m)
  churchill  log(C^2 / (Q^2 L)): Churchill's (1948) sedimentation index, retention time / mean velocity, used here as a
             clue (Q = GDW long-term discharge)
Dam (register / GDW): height, crest length, spillway capacity / catchment, main use flags.

usage: python dam_shape_feats.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyogrio
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ris.siltmodel import total_X  # noqa: E402

t = pd.read_csv(ROOT / "data/benchmark/gap1_truth.csv")
t["lake"] = (t.state.fillna("").str.lower() + "|" + t.name_river.fillna("").str.lower()).str.strip()
split = pd.read_csv(ROOT / "data/benchmark/gap1_total_split.csv")
H = t[(t.method == "hydrographic") & t.gross0.gt(0) & t.gross_loss.gt(0) & t.year_survey.gt(t.year_built) & t.catchment_km2.gt(0)].copy()
H = H.merge(split[["lake", "part"]].drop_duplicates("lake").rename(columns={"part": "split"}), on="lake", how="left")
loc = pd.read_csv(ROOT / "data/benchmark/gap1_locations.csv").drop_duplicates("lake")
H = H.merge(loc[["lake", "GDW_id", "NRSD_id", "flow_ls"]], on="lake", how="left")

# --- lake shape from GDW polygons
res = pyogrio.read_dataframe(ROOT / "data/raw/gdw/GDW_v1_0_shp/GDW_reservoirs_v1_0.shp",
                             columns=["GDW_ID", "DAM_HGT_M", "DAM_LEN_M", "DIS_AVG_LS", "USE_IRRI", "USE_ELEC", "USE_FCON", "USE_SUPP", "COUNTRY"])
res = res[res.COUNTRY.astype(str).str.contains("India")].drop(columns="COUNTRY")
res = res.to_crs("ESRI:102028")                      # Asia South Albers equal-area
mrr = res.geometry.minimum_rotated_rectangle()
def long_side(g):
    x, y = g.exterior.coords.xy
    s = [np.hypot(x[i + 1] - x[i], y[i + 1] - y[i]) for i in range(4)]
    return max(s)
res["L_km"] = [long_side(g) / 1000 if g is not None and g.geom_type == "Polygon" else np.nan for g in mrr]
res["area_km2"] = res.geometry.area / 1e6
res["perim_km"] = res.geometry.length / 1000
shape = pd.DataFrame(res.drop(columns="geometry"))
shape["GDW_ID"] = shape.GDW_ID.astype(float)
print("shapes", len(shape), shape[["L_km", "area_km2"]].notna().sum().to_dict())
H = H.merge(shape, left_on="GDW_id", right_on="GDW_ID", how="left")
nr = pd.read_parquet(ROOT / "data/raw/nrld/nrld.parquet") if (ROOT / "data/raw/nrld/nrld.parquet").exists() else None
if nr is None:
    from ris.catalog import REGISTER_MATCH_PATH
    nr = pd.read_parquet(REGISTER_MATCH_PATH.parent / "nrld.parquet")
H = H.merge(nr[["nrld_id", "height_m", "length_m", "spillway_cumecs", "dam_type", "purpose"]], left_on="NRSD_id", right_on="nrld_id", how="left")

H["elong"] = H.L_km ** 2 / H.area_km2
H["sdi"] = H.perim_km / (2 * np.sqrt(np.pi * H.area_km2))
H["depth"] = H.gross0 / H.area_km2                    # MCM / km2 = m
Q = (H.DIS_AVG_LS.fillna(H.flow_ls)) / 1000 * 3.156e7 / 1e6     # MCM / yr
H["log_ci"] = np.log(H.gross0 / Q)
H["churchill"] = np.log(H.gross0 ** 2 / (Q ** 2 * H.L_km))
H["hgt"] = H.height_m.fillna(H.DAM_HGT_M)
H["dlen"] = np.log(H.length_m.fillna(H.DAM_LEN_M))
H["spill"] = np.log(H.spillway_cumecs / H.catchment_km2)
H["embank"] = H.dam_type.astype(str).str.contains("earth|embank|rock", case=False).astype(float)
H["irri"] = H.USE_IRRI.notna().astype(float); H["hydro"] = H.USE_ELEC.notna().astype(float)
H["age"] = H.year_survey - H.year_built
H["f"] = H.gross_loss / H.gross0
H.to_csv(ROOT / "data/benchmark/gap1_dam_shape.csv", index=False)
E = H[H.split == "EXPLORE"].reset_index(drop=True)
print(f"EXPLORE {len(E)} surveys; with lake shape {E.L_km.notna().sum()}, spillway {E.spill.notna().sum()}")

base = total_X(E.age, E.gross0, E.catchment_km2, E.year_built)
sets = {"base": [], "+shape": ["L_km", "elong", "sdi", "depth"], "+trap": ["log_ci", "churchill"],
        "+dam": ["hgt", "dlen", "spill", "embank", "irri", "hydro"],
        "+shape+trap": ["L_km", "elong", "sdi", "depth", "log_ci", "churchill"],
        "+all": ["L_km", "elong", "sdi", "depth", "log_ci", "churchill", "hgt", "dlen", "spill", "embank", "irri", "hydro"]}


def mk():
    return HistGradientBoostingRegressor(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300,
                                         min_samples_leaf=15, random_state=0)


y = np.log(E.f.values)
for name, extra in sets.items():
    X = pd.concat([base, E[extra].reset_index(drop=True)], axis=1) if extra else base
    P = np.zeros((5, len(E)))
    for rep in range(5):
        g = E.lake.map({l: i for i, l in enumerate(np.random.default_rng(rep).permutation(E.lake.unique()))})
        for tr, te in GroupKFold(5).split(X, groups=g):
            P[rep, te] = mk().fit(X.iloc[tr], y[tr]).predict(X.iloc[te])
    p = np.exp(P.mean(0))
    err = np.abs(p / E.f.values - 1) * 100
    cap_err = np.abs((1 - p) / (1 - E.f.values) - 1) * 100
    has = E.L_km.notna().to_numpy()
    print(f"{name:12s} silt median {np.median(err):5.1f}%  (lakes with shape {np.median(err[has]):5.1f}%)   capacity-today median {np.median(cap_err):4.1f}%")
