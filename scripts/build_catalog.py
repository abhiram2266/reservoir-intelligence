"""Build the searchable reservoir catalog from Global Dam Watch v1.0 (GDW).

Download (70 MB, CC BY 4.0) from https://figshare.com/articles/dataset/25988293
and unzip into data/raw/gdw/ so that data/raw/gdw/GDW_v1_0_shp/ exists. Then:

    python scripts/build_catalog.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ris.config import CATALOG_PATH, GDW_DIR, POLYGONS_PATH  # noqa: E402

NUMERIC = ["YEAR_DAM", "AREA_SKM", "AREA_MAX", "CAP_MCM", "CATCH_SKM", "ELEV_MASL",
           "DEPTH_M", "DAM_HGT_M", "DIS_AVG_LS", "POWER_MW"]


def clean_text(s: pd.Series) -> pd.Series:
    s = s.astype("string").str.strip()
    return s.mask(s.isin(["", "None", "nan", "-99"]))


def main() -> None:
    barriers = gpd.read_file(GDW_DIR / "GDW_barriers_v1_0.shp")
    for c in ["RES_NAME", "DAM_NAME", "ALT_NAME", "RIVER", "COUNTRY", "ADMIN_UNIT", "MAIN_USE", "NEAR_CITY"]:
        barriers[c] = clean_text(barriers[c])
    for c in NUMERIC:
        barriers[c] = pd.to_numeric(barriers[c], errors="coerce")
        barriers.loc[barriers[c] < 0, c] = np.nan  # GDW uses -99 / -1 for "unknown"

    def display(r) -> str:
        name = r.RES_NAME or r.DAM_NAME or r.ALT_NAME
        if name and r.DAM_NAME and r.RES_NAME and r.DAM_NAME != r.RES_NAME:
            name = f"{r.DAM_NAME} ({r.RES_NAME})"
        if not name:
            name = f"Unnamed dam on {r.RIVER}" if r.RIVER else "Unnamed dam"
        place = ", ".join(x for x in [r.RIVER if (r.RES_NAME or r.DAM_NAME) else None, r.ADMIN_UNIT, r.COUNTRY] if x)
        return f"{name} - {place}" if place else name

    barriers = barriers.replace({pd.NA: None})
    cat = pd.DataFrame({
        "gdw_id": barriers.GDW_ID.astype(int),
        "dam_name": barriers.DAM_NAME,
        "res_name": barriers.RES_NAME,
        "alt_name": barriers.ALT_NAME,
        "river": barriers.RIVER,
        "country": barriers.COUNTRY,
        "admin_unit": barriers.ADMIN_UNIT,
        "near_city": barriers.NEAR_CITY,
        "year_dam": barriers.YEAR_DAM,
        "area_skm": barriers.AREA_SKM,
        "cap_mcm": barriers.CAP_MCM,
        "catch_skm": barriers.CATCH_SKM,
        "elev_masl": barriers.ELEV_MASL,
        "depth_m": barriers.DEPTH_M,
        "dam_hgt_m": barriers.DAM_HGT_M,
        "main_use": barriers.MAIN_USE,
        "dis_avg_ls": barriers.DIS_AVG_LS,
        "grand_id": pd.to_numeric(barriers.GRAND_ID, errors="coerce"),
        "hylak_id": pd.to_numeric(barriers.HYLAK_ID, errors="coerce"),
        "hybas_l12": pd.to_numeric(barriers.HYBAS_L12, errors="coerce"),
        "lon": barriers.geometry.x.round(6),
        "lat": barriers.geometry.y.round(6),
    })
    cat["display_name"] = [display(r) for r in barriers.itertuples()]
    cat["search_text"] = (
        cat[["dam_name", "res_name", "alt_name", "river", "admin_unit", "country", "near_city"]]
        .fillna("").astype(str).agg(" ".join, axis=1).str.lower().str.replace(r"\s+", " ", regex=True).str.strip()
    )
    res = gpd.read_file(GDW_DIR / "GDW_reservoirs_v1_0.shp", columns=["GDW_ID"])
    cat["has_polygon"] = cat.gdw_id.isin(res.GDW_ID.astype(int))
    cat.to_parquet(CATALOG_PATH, index=False)
    print(f"catalog: {len(cat)} dams -> {CATALOG_PATH}")

    res["gdw_id"] = res.GDW_ID.astype(int)
    res = res[["gdw_id", "geometry"]]
    res["geometry"] = res.geometry.simplify(0.0005, preserve_topology=True)  # ~50 m; outline is buffered later anyway
    res.to_parquet(POLYGONS_PATH, index=False)
    print(f"polygons: {len(res)} reservoirs -> {POLYGONS_PATH}")


if __name__ == "__main__":
    main()
