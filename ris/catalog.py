"""Reservoir search: fuzzy name search over Global Dam Watch, OpenStreetMap as fallback."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import requests
from rapidfuzz import fuzz, process
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry

from .config import CATALOG_PATH, POLYGONS_PATH, USER_AGENT


@dataclass
class Reservoir:
    id: str                      # "gdw-367" or "osm-<osm id>"
    name: str
    lon: float                   # dam location (or reservoir centre when the dam is unknown)
    lat: float
    polygon: BaseGeometry | None
    country: str | None = None
    river: str | None = None
    source: str = "Global Dam Watch v1.0"
    attrs: dict[str, Any] = field(default_factory=dict)

    @property
    def dam_point(self) -> Point:
        return Point(self.lon, self.lat)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "lon": self.lon, "lat": self.lat,
            "country": self.country, "river": self.river, "source": self.source,
            "attrs": {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in self.attrs.items()},
            "polygon": self.polygon.__geo_interface__ if self.polygon is not None else None,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Reservoir":
        return cls(id=d["id"], name=d["name"], lon=d["lon"], lat=d["lat"],
                   polygon=shape(d["polygon"]) if d.get("polygon") else None,
                   country=d.get("country"), river=d.get("river"), source=d.get("source", ""),
                   attrs=d.get("attrs", {}))


@lru_cache(maxsize=1)
def load_catalog() -> pd.DataFrame:
    if not CATALOG_PATH.exists():
        raise FileNotFoundError(f"{CATALOG_PATH} missing - run scripts/build_catalog.py first")
    return _with_official_names(_with_dam_facts(pd.read_parquet(CATALOG_PATH)))


@lru_cache(maxsize=1)
def dam_facts() -> dict[int, dict[str, Any]]:
    """Build year, original capacity and live share checked against India's dam register and the satellite-measured
    volume (scripts/build_dam_facts.py). Empty when the file is absent."""
    p = Path(__file__).resolve().parent.parent / "data" / "official" / "dam_facts.csv"
    return {int(r["gdw_id"]): r for r in pd.read_csv(p).to_dict("records")} if p.exists() else {}


def _with_dam_facts(cat: pd.DataFrame) -> pd.DataFrame:
    f = dam_facts()
    if not f:
        return cat
    cat = cat.copy()
    for col, key in (("cap_mcm", "cap_mcm"), ("year_dam", "year")):
        new = cat.gdw_id.map({g: r[key] for g, r in f.items() if r[key] == r[key]})
        cat[col] = new.astype(float).fillna(cat[col].astype(float))
    return cat


def _with_official_names(cat: pd.DataFrame) -> pd.DataFrame:
    """Add the official Indian names from ris.links (e.g. Rengali, Idamalayar, which are unnamed in the
    catalogue, or Machkund, which it calls Jalaput) so they can be searched and are displayed properly."""
    from .links import LINKS
    idx = cat.index[cat.gdw_id.isin(list(LINKS))]
    for i in idx:
        link = LINKS[int(cat.at[i, "gdw_id"])]
        names = [n for n in (link.get("cea"), link.get("cwc")) if n]
        official = names[0].title() if names else None
        if not official:
            continue
        if pd.isna(cat.at[i, "alt_name"]) or not str(cat.at[i, "alt_name"]).strip():
            cat.at[i, "alt_name"] = official
        else:
            cat.at[i, "alt_name"] = f"{cat.at[i, 'alt_name']} {official}"
        if str(cat.at[i, "display_name"]).startswith("Unnamed"):
            cat.at[i, "display_name"] = official + str(cat.at[i, "display_name"])[len("Unnamed dam"):]
        cat.at[i, "search_text"] = f"{cat.at[i, 'search_text']} {' '.join(names).lower()}"
    # Names proved by an official station: same place, same full level, same capacity (data/official/dam_names.csv holds the proof)
    from .config import ROOT as _root
    f = _root / "data" / "official" / "dam_names.csv"
    if f.exists():
        proved = pd.read_csv(f).set_index("gdw_id").name.to_dict()
        for i in cat.index[cat.gdw_id.isin(list(proved)) & cat.display_name.astype(str).str.startswith("Unnamed")]:
            nm = proved[int(cat.at[i, "gdw_id"])]
            cat.at[i, "display_name"] = nm + str(cat.at[i, "display_name"])[len("Unnamed dam"):]
            cat.at[i, "alt_name"] = nm if pd.isna(cat.at[i, "alt_name"]) else f"{cat.at[i, 'alt_name']} {nm}"
            cat.at[i, "search_text"] = f"{cat.at[i, 'search_text']} {nm.lower()}"
    # OpenStreetMap names for dams the catalogue leaves unnamed (scripts/build_osm_layers.py)
    import json, os
    from .config import ROOT
    f = ROOT / "web" / "geo" / "osm_dams.json"
    if f.exists() and not os.environ.get("RIS_NO_DAM_LABELS"):
        osm_names = {int(k): v for k, v in json.loads(f.read_text(encoding="utf-8")).get("names", {}).items()}
        idx = cat.index[cat.gdw_id.isin(list(osm_names)) & cat.display_name.astype(str).str.startswith("Unnamed")]
        for i in idx:
            nm = osm_names[int(cat.at[i, "gdw_id"])]
            cat.at[i, "display_name"] = nm + str(cat.at[i, "display_name"])[len("Unnamed dam"):]
            cat.at[i, "alt_name"] = nm if pd.isna(cat.at[i, "alt_name"]) else f"{cat.at[i, 'alt_name']} {nm}"
            cat.at[i, "search_text"] = f"{cat.at[i, 'search_text']} {nm.lower()}"
    # Still unnamed: label from the named OSM reservoir it sits on, or "Dam near <village>" (scripts/build_dam_labels.py)
    f = ROOT / "web" / "geo" / "dam_labels.json"
    if f.exists() and not os.environ.get("RIS_NO_DAM_LABELS"):
        labels = {int(k): v for k, v in json.loads(f.read_text(encoding="utf-8")).get("gdw", {}).items()}
        idx = cat.index[cat.gdw_id.isin(list(labels)) & cat.display_name.astype(str).str.startswith("Unnamed")]
        for i in idx:
            label, kind, _, district = labels[int(cat.at[i, "gdw_id"])]
            if not label:
                continue
            nm = label if kind == "lake" else f"Dam near {label}"
            cat.at[i, "display_name"] = nm + str(cat.at[i, "display_name"])[len("Unnamed dam"):]
            cat.at[i, "search_text"] = f"{cat.at[i, 'search_text']} {label.lower()} {str(district).lower()}"
    return cat


@lru_cache(maxsize=1)
def _named_catalog() -> pd.DataFrame:
    cat = load_catalog()
    named = cat[cat.dam_name.notna() | cat.res_name.notna() | cat.alt_name.notna()].copy()
    named["name_text"] = (named[["dam_name", "res_name", "alt_name"]].fillna("").astype(str)
                          .agg(" ".join, axis=1).str.lower().str.strip())
    named["name_core"] = named.name_text.map(_strip_generic)
    return named.reset_index(drop=True)


_GENERIC = {"dam", "dams", "reservoir", "reservoirs", "lake", "barrage", "the", "project", "main", "of",
            "res", "res.", "weir"}


def _strip_generic(text: str) -> str:
    words = [w for w in text.replace("(", " ").replace(")", " ").split() if w not in _GENERIC]
    return " ".join(words) or text


def search(query: str, limit: int = 10, country: str | None = None) -> pd.DataFrame:
    """Fuzzy search by dam/reservoir name, optionally with a river/state/country word in the query.

    Ranking: name similarity first, then whole-text similarity, then a small bonus for bigger
    reservoirs so "Mettur" finds the big Indian dam before a small namesake.
    """
    q = _strip_generic(query.strip().lower())
    if len(q) < 2:
        return _named_catalog().iloc[0:0]
    cat = _named_catalog()
    if country:
        cat = cat[cat.country.str.lower() == country.lower()]
    name_hits = process.extract(q, cat.name_core, scorer=fuzz.WRatio, limit=limit * 5)
    name_hits += process.extract(q, cat.name_core, scorer=fuzz.token_sort_ratio, limit=limit * 5)
    full_hits = process.extract(q, cat.search_text, scorer=fuzz.token_set_ratio, limit=limit * 5)
    scores: dict[int, float] = {}
    for _, s, i in name_hits:
        scores[i] = max(scores.get(i, 0), s)
    for _, s, i in full_hits:
        scores[i] = max(scores.get(i, 0), s * 0.95)
    if not scores:
        return cat.iloc[0:0]
    out = cat.loc[list(scores)].copy()
    out["score"] = [scores[i] for i in out.index]
    exact = out.name_core.str.contains(rf"\b{re.escape(q)}\b", regex=True)
    out["score"] += exact * 10 + out.cap_mcm.fillna(0).clip(lower=1).map(math.log10).clip(upper=5)
    return out.sort_values("score", ascending=False).head(limit)


@lru_cache(maxsize=1)
def _polygons() -> gpd.GeoDataFrame:
    return gpd.read_parquet(POLYGONS_PATH)


REGISTER_MATCH_PATH = Path(__file__).resolve().parent.parent / "data" / "official" / "nrld_gdw_match.csv"
REGISTER_TRUSTED = {"high", "name", "location_storage"}   # "location"-only matches are too loose to use


@lru_cache(maxsize=1)
def _register_match() -> dict[int, dict[str, Any]]:
    """India's dam register (CWC NRSD-2025) matched to the catalogue: fills missing dam heights and gives dam type.
    Only trusted matches (names agree, or < 1 km with similar storage). Empty when the file is absent."""
    if not REGISTER_MATCH_PATH.exists():
        return {}
    m = pd.read_csv(REGISTER_MATCH_PATH)
    m = m[m.confidence.isin(REGISTER_TRUSTED)]
    return {int(r.gdw_id): {"height_m": r.height_m, "dam_type": r.dam_type} for r in m.itertuples()}


def get_reservoir(gdw_id: int) -> Reservoir:
    cat = load_catalog()
    row = cat[cat.gdw_id == int(gdw_id)]
    if row.empty:
        raise KeyError(f"GDW id {gdw_id} not in catalog")
    r = row.iloc[0]
    polys = _polygons()
    poly = polys.loc[polys.gdw_id == int(gdw_id), "geometry"]
    attrs = {k: (None if pd.isna(r[k]) else (r[k].item() if hasattr(r[k], "item") else r[k]))
             for k in ["dam_name", "res_name", "alt_name", "admin_unit", "near_city", "year_dam", "area_skm",
                       "cap_mcm", "catch_skm", "elev_masl", "depth_m", "dam_hgt_m", "main_use", "dis_avg_ls",
                       "grand_id", "hylak_id", "hybas_l12"]}
    fact = dam_facts().get(int(gdw_id))
    if fact:
        for flag, key in ((fact["cap_reason"] != "gdw", "cap_source"), (fact["year_source"] == "register", "year_source")):
            if flag:
                own = fact.get("cap_source") if key == "cap_source" else None
                attrs[key] = own if isinstance(own, str) else "National Register of Specified Dams 2025"
    reg = _register_match().get(int(gdw_id))
    if reg is not None:
        attrs["dam_type"] = reg["dam_type"]
        if attrs.get("dam_hgt_m") is None and reg["height_m"] == reg["height_m"] and reg["height_m"] > 0:
            attrs["dam_hgt_m"] = float(reg["height_m"])
            attrs["dam_hgt_source"] = "National Register of Specified Dams 2025"
    return Reservoir(
        id=f"gdw-{int(gdw_id)}", name=r.display_name.split(" - ")[0], lon=float(r.lon), lat=float(r.lat),
        polygon=poly.iloc[0] if len(poly) else None, country=r.country, river=r.river, attrs=attrs,
    )


# --------------------------------------------------------------------------------------------
# OpenStreetMap fallback (Nominatim). Usage policy: max 1 request/second, no autocomplete,
# identify the application. We only call it when the user presses "Search OpenStreetMap".
# --------------------------------------------------------------------------------------------
def search_osm(query: str, limit: int = 5) -> list[dict[str, Any]]:
    resp = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": query, "format": "jsonv2", "polygon_geojson": 1, "limit": 20, "polygon_threshold": 0.0005},
        headers={"User-Agent": USER_AGENT}, timeout=30,
    )
    resp.raise_for_status()
    hits = []
    for h in resp.json():
        is_water = (h.get("category") in {"natural", "water", "waterway", "landuse"}
                    and h.get("type") in {"water", "reservoir", "dam", "lake", "basin"})
        if not is_water:
            continue
        geom = shape(h["geojson"]) if h.get("geojson") else None
        hits.append({"osm_id": f"{h['osm_type'][0]}{h['osm_id']}", "name": h.get("display_name", ""),
                     "lon": float(h["lon"]), "lat": float(h["lat"]),
                     "polygon": geom if geom is not None and geom.geom_type in {"Polygon", "MultiPolygon"} else None})
        if len(hits) >= limit:
            break
    return hits


def reservoir_from_osm(hit: dict[str, Any]) -> Reservoir:
    """Prefer the matching GDW reservoir (richer attributes); otherwise use the OSM outline."""
    polys = _polygons()
    pt = Point(hit["lon"], hit["lat"])
    cand = polys[polys.geometry.intersects(pt.buffer(0.01))]
    if len(cand):
        return get_reservoir(int(cand.iloc[0].gdw_id))
    if hit["polygon"] is None:
        raise ValueError("OpenStreetMap result has no water outline; try a different search.")
    parts = hit["name"].split(", ")
    return Reservoir(id=f"osm-{hit['osm_id']}", name=parts[0], lon=hit["lon"], lat=hit["lat"],
                     polygon=hit["polygon"], country=parts[-1] if len(parts) > 1 else None,
                     source="OpenStreetMap (ODbL)")
