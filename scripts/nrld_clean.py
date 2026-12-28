"""Clean the cells parsed by scripts/nrld_parse.py into data/official/nrld.parquet,
run quality checks, and link NRSD/NRLD dams to the Global Dam Watch catalogue.

Outputs
  data/official/nrld.parquet          one row per dam in the register
  data/official/nrld_gdw_match.csv    NRLD <-> GDW (India) matches

Units: the register already gives storage in million cubic metres (MCM), height
and length in metres and spillway capacity in m3/s, so no conversion is needed.

Run:  .venv/Scripts/python.exe scripts/nrld_clean.py
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/official/nrld_raw_cells.parquet"
OUT = ROOT / "data/official/nrld.parquet"
MATCH = ROOT / "data/official/nrld_gdw_match.csv"
EDITION = "NRSD-2025 (National Register of Specified Dams 2025, CWC/NDSA; successor of NRLD-2023)"

INDIA_BOX = (6.0, 37.6, 68.0, 97.6)  # lat min, lat max, lon min, lon max

TYPE_MAP = {
    "earthen": "earthen",
    "composite": "composite",
    "concrete gravity": "concrete",
    "arch": "concrete",
    "buttress": "concrete",
    "cfrd": "other",          # concrete-face rockfill: an embankment, not earth
    "rockfill": "other",
    "masonry gravity": "masonry",
    "masonry arch-buttress": "masonry",
    "barrage": "other",
    "weir": "other",
}


def fix_breaks(series: pd.Series) -> pd.Series:
    """Undo line-wrap damage: 'Chhattis-garh' -> 'Chhattisgarh', 'Develop ment' ->
    'Development' when the right piece starts lower-case and the joined word is
    seen elsewhere (or the piece is not a word on its own)."""
    s = series.fillna("").str.replace(r"(?<=[a-z])-(?=[a-z])", "", regex=True)
    vocab = Counter(w.lower() for v in s for w in re.findall(r"[A-Za-z]+", v))

    def fix(v: str) -> str:
        toks = v.split(" ")
        out: list[str] = []
        for t in toks:
            if out and t[:1].islower() and re.search(r"[A-Za-z]$", out[-1]) and t.isalpha():
                joined = out[-1] + t
                if vocab.get(joined.lower(), 0) >= 1 or vocab.get(t.lower(), 0) <= 1:
                    out[-1] = joined
                    continue
            out.append(t)
        return " ".join(out)

    return s.map(fix)


def num(v: str):
    v = (v or "").strip().replace(",", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\*?", v)
    return float(m.group(1)) if m else np.nan


def dms(part: str):
    """'23°20'10.5"' -> decimal degrees, plus a list of doubts."""
    notes = []
    nums = re.findall(r"\d+(?:\.\d*)?|\.\d+", part)
    if not nums:
        return np.nan, ["no number"]
    vals = [float(x) for x in nums[:3]]
    if len(nums) > 3:
        notes.append("extra numbers")
    d = vals[0]
    if d >= 1000:  # e.g. 74012'45" : the degree sign typed as 0
        d = float(nums[0][:2])
        notes.append("degree typo")
    m = vals[1] if len(vals) > 1 else 0.0
    s = vals[2] if len(vals) > 2 else 0.0
    if d != int(d) and (m or s):
        notes.append("decimal degrees with minutes (fraction dropped)")
        d = float(int(d))
    if m != int(m) and s:
        notes.append("decimal minutes with seconds")
    if m >= 60 or s > 60:
        notes.append("minutes/seconds >= 60")
    return d + m / 60 + s / 3600, notes


def parse_latlon(v: str):
    v = (v or "").replace("º", "°").replace("”", '"').replace("''", '"')
    m = re.match(r"(.*?)([NS])\s*(.*?)([EW])\s*$", v.strip())
    if not m:
        return np.nan, np.nan, "lat/lon unreadable"
    lat, n1 = dms(m.group(1))
    lon, n2 = dms(m.group(3))
    notes = [f"lat {x}" for x in n1] + [f"lon {x}" for x in n2]
    return lat, lon, "; ".join(notes)


def norm_name(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    stop = {"dam", "tank", "reservoir", "project", "lake", "st", "s", "t", "mi", "m", "i", "barrage",
            "weir", "bandh", "bund", "pond", "talav", "talao", "storage", "medium", "minor",
            "irrigation", "scheme", "no", "the", "of", "major", "new", "old", "hep", "he", "pick",
            "up", "anicut", "lp", "sagar"}
    toks = [t for t in s.split() if t not in stop]
    return " ".join(toks)


def clean() -> pd.DataFrame:
    d = pd.read_parquet(RAW)
    # the PDF font maps the fi / fl ligatures to private-use code points
    for c in d.columns:
        if pd.api.types.is_string_dtype(d[c]):
            d[c] = d[c].str.replace("\uf001", "fi").str.replace("\uf002", "fl")
    for c in ["name", "sdso", "owner", "basin", "river", "district"]:
        d[c] = fix_breaks(d[c].str.strip())
    out = pd.DataFrame({
        "state": d.state,
        "sl_no": d.sl_no.astype(int),
        "nrld_id": d.nrld_id.str.replace(" ", ""),
        "name": d.name,
        "sdso": d.sdso,
        "owner": d.owner,
        "basin": d.basin,
        "river": d.river,
        "district": d.district,
    })
    yr = d.year_raw.str.replace(r"[\s-]", "", regex=True)
    out["status"] = np.where(yr.str.lower().str.startswith("under"), "under_construction", "completed")
    out["year_completed"] = pd.to_numeric(yr.where(yr.str.fullmatch(r"\d{4}")), errors="coerce").astype("Int64")
    raw_type = d.dam_type_raw.str.replace(" ", "").str.replace("Composite", "Composite")
    raw_type = d.dam_type_raw.str.replace("Composit e", "Composite").str.replace("Rockll", "Rockfill")
    out["dam_type_raw"] = raw_type
    out["dam_type"] = raw_type.str.lower().map(TYPE_MAP).fillna("other")
    out["height_m"] = d.height_raw.map(num)
    out["length_m"] = d.length_raw.map(num)
    out["gross_storage_mcm"] = d.gross_raw.map(num)
    out["live_storage_mcm"] = d.live_raw.map(num)
    out["spillway_cumecs"] = d.spillway_raw.map(num)
    out["shared_reservoir"] = d.gross_raw.str.endswith("*") | d.live_raw.str.endswith("*")
    p = d.purpose.str.replace(r"[\s-]", "", regex=True)
    out["purpose"] = p.replace({"Multipurpose": "Multipurpose", "": None, "": None}).where(p != "-", None)
    out["purpose"] = out["purpose"].replace({"Irrig.": "Irrigation", "Hydro.": "Hydropower",
                                             "WaterSupply": "Water Supply"})
    ll = d.latlon.map(parse_latlon)
    out["latitude"] = [x[0] for x in ll]
    out["longitude"] = [x[1] for x in ll]
    out["latlon_raw"] = d.latlon
    notes = [[x[2]] if x[2] else [] for x in ll]

    lat, lon = out.latitude.to_numpy(), out.longitude.to_numpy()
    # swapped lat/lon?
    sw = (lat > 60) & (lon < 40)
    out.loc[sw, ["latitude", "longitude"]] = out.loc[sw, ["longitude", "latitude"]].to_numpy()
    for i in np.where(sw)[0]:
        notes[i].append("lat/lon swapped in register")
    lat, lon = out.latitude.to_numpy(), out.longitude.to_numpy()
    inside = (lat >= INDIA_BOX[0]) & (lat <= INDIA_BOX[1]) & (lon >= INDIA_BOX[2]) & (lon <= INDIA_BOX[3])
    for i in np.where(~inside & ~np.isnan(lat))[0]:
        notes[i].append("coordinates outside India box")
    # state check against web/geo/india_states.geojson (simplified outlines, so a
    # 0.2 degree tolerance); dams run by NDSA can sit on a state border
    import json
    from shapely.geometry import shape, Point
    from shapely.ops import unary_union
    from shapely import prepared
    feats = json.loads((ROOT / "web/geo/india_states.geojson").read_text(encoding="utf-8"))["features"]
    alias = {"Andaman & Nicobar": "Andaman and Nicobar Islands", "Jammu & Kashmir": "Jammu and Kashmir"}
    polys = {alias.get(f["properties"]["name"], f["properties"]["name"]): shape(f["geometry"]).buffer(0) for f in feats}
    india = prepared.prep(unary_union(list(polys.values())).buffer(0.1))
    own = {k: prepared.prep(v.buffer(0.2)) for k, v in polys.items()}
    ok, outside = [], []
    for i, r in enumerate(out.itertuples()):
        outside.append(False)
        if np.isnan(r.latitude) or not inside[i]:
            ok.append(False)
            outside[-1] = not np.isnan(r.latitude)
            continue
        pt = Point(r.longitude, r.latitude)
        if not india.contains(pt):
            notes[i].append("coordinates outside India")
            ok.append(False)
            outside[-1] = True
            continue
        if r.state in own and not own[r.state].contains(pt):
            where = next((k for k, v in polys.items() if v.contains(pt)), "?")
            notes[i].append(f"coordinates fall in {where}, not {r.state}")
            ok.append(str(r.sdso).upper().startswith("NDSA"))
            continue
        ok.append(True)
    out["coord_ok"] = np.array(ok) & inside
    out.loc[np.array(outside), ["latitude", "longitude"]] = np.nan
    for i, h in enumerate(out.height_m):
        if np.isnan(h):
            notes[i].append("height missing")
        elif h > 300 or h < 5:
            notes[i].append("height implausible")
    for i, (yv, st) in enumerate(zip(out.year_completed, out.status)):
        if st == "completed" and (pd.isna(yv) or not 1000 <= yv <= 2026):
            notes[i].append("year doubtful")
    out["parse_note"] = ["; ".join(n) for n in notes]
    out["source"] = EDITION
    out["pdf_page"] = d.pdf_page
    return out


def qc(df: pd.DataFrame) -> None:
    print("rows:", len(df), "(register total 6628)")
    print("completed / under construction:", (df.status == "completed").sum(), (df.status == "under_construction").sum(), "(register: 6545 / 83)")
    print("with valid coordinates:", int(df.coord_ok.sum()), f"({df.coord_ok.mean():.1%})")
    print("rows with any parse_note:", int((df.parse_note != "").sum()))
    print("height > 300 m:", int((df.height_m > 300).sum()), " max height:", df.height_m.max(),
          df.loc[df.height_m.idxmax(), "name"])
    print("dam_type:", df.dam_type.value_counts().to_dict())
    sh = df[df.shared_reservoir].drop_duplicates(["state", "gross_storage_mcm"])
    tot = df.loc[~df.shared_reservoir, "gross_storage_mcm"].sum() + sh.gross_storage_mcm.sum()
    print("gross storage sum (BCM, shared reservoirs counted once):", round(tot / 1000, 3), "(register 330.022)")
    print(df.state.value_counts().to_string())


def match(df: pd.DataFrame) -> pd.DataFrame:
    cat = pd.read_parquet(ROOT / "data/catalog.parquet")
    g = cat[cat.country == "India"].reset_index(drop=True)
    n = df[df.coord_ok].reset_index(drop=True)
    R = 6371.0
    la1, lo1 = np.radians(n.latitude.to_numpy())[:, None], np.radians(n.longitude.to_numpy())[:, None]
    la2, lo2 = np.radians(g.lat.to_numpy())[None, :], np.radians(g.lon.to_numpy())[None, :]
    dist = 2 * R * np.arcsin(np.sqrt(np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2))
    nn = n.name.map(norm_name)
    gnames = [[norm_name(x) for x in (r.dam_name, r.res_name, r.alt_name) if isinstance(x, str) and x.strip()]
              for r in g.itertuples()]
    cands = []
    ii, jj = np.where(dist < 5.0)
    for i, j in zip(ii, jj):
        a = nn[i]
        sc = max([fuzz.token_set_ratio(a, b) for b in gnames[j] if a and b] or [0.0])
        dk = float(dist[i, j])
        if dk < 2.0 or sc >= 85:
            cands.append((i, j, dk, sc))
    c = pd.DataFrame(cands, columns=["i", "j", "distance_km", "name_score"])
    gnamed = np.array([bool(x) for x in gnames])[c.j]
    ratio = n.gross_storage_mcm.to_numpy()[c.i] / g.cap_mcm.to_numpy()[c.j]
    stor_ok = (ratio > 1 / 3) & (ratio < 3)
    conflict = gnamed & (c.name_score < 50)  # both have names and they disagree
    # high: names agree within 2 km; name: near-identical names within 5 km;
    # location_storage: < 1 km and storage within x3 (GDW has no usable name);
    # location: < 0.5 km, GDW unnamed, storage not confirming
    c["confidence"] = np.select(
        [(c.distance_km < 2) & (c.name_score >= 70),
         (c.name_score >= 90),
         (c.distance_km < 1) & stor_ok & (~conflict | (c.distance_km < 0.5)),
         (c.distance_km < 0.5) & ~gnamed],
        ["high", "name", "location_storage", "location"], "low")
    c["storage_ratio"] = ratio
    c = c[c.confidence != "low"].copy()
    c["rank"] = c.confidence.map({"high": 3, "name": 2, "location_storage": 1, "location": 0}) \
        + c.name_score / 100 - c.distance_km / 2
    c = c.sort_values("rank", ascending=False)
    used_i, used_j, keep = set(), set(), []
    for r in c.itertuples():
        if r.i in used_i or r.j in used_j:
            continue
        used_i.add(r.i); used_j.add(r.j); keep.append(r.Index)
    c = c.loc[keep]
    m = pd.DataFrame({
        "gdw_id": g.gdw_id.to_numpy()[c.j],
        "gdw_dam_name": g.dam_name.to_numpy()[c.j],
        "nrld_id": n.nrld_id.to_numpy()[c.i],
        "nrld_name": n.name.to_numpy()[c.i],
        "state": n.state.to_numpy()[c.i],
        "distance_km": c.distance_km.round(3).to_numpy(),
        "name_score": c.name_score.round(1).to_numpy(),
        "confidence": c.confidence.to_numpy(),
        "storage_ratio_nrld_over_gdw": c.storage_ratio.round(3).to_numpy(),
        "height_m": n.height_m.to_numpy()[c.i],
        "gdw_dam_hgt_m": g.dam_hgt_m.to_numpy()[c.j],
        "dam_type": n.dam_type.to_numpy()[c.i],
        "dam_type_raw": n.dam_type_raw.to_numpy()[c.i],
        "year_completed": n.year_completed.to_numpy()[c.i],
        "gross_storage_mcm": n.gross_storage_mcm.to_numpy()[c.i],
        "gdw_cap_mcm": g.cap_mcm.to_numpy()[c.j],
    }).sort_values("gdw_id")
    m.to_csv(MATCH, index=False)

    print("\n--- matching ---")
    print("GDW India rows:", len(g), " NRLD rows with coords:", len(n))
    print("matches:", len(m), m.confidence.value_counts().to_dict())
    both = m.dropna(subset=["gdw_dam_hgt_m"])
    if len(both):
        diff = (both.height_m - both.gdw_dam_hgt_m).abs()
        print(f"height check on {len(both)} pairs with both heights: median |diff| {diff.median():.1f} m, within 5 m: {(diff <= 5).mean():.0%}")
    res = sorted(int(p.name.split("-")[1]) for p in (ROOT / "data/results").glob("gdw-*") if p.name.split("-")[1].isdigit())
    resset = set(res)
    ana = g[g.gdw_id.isin(resset)]
    miss = ana[ana.dam_hgt_m.isna()]
    mm = m[m.gdw_id.isin(set(miss.gdw_id))]
    print("analysed reservoirs (data/results/gdw-*):", len(res), " of them India:", len(ana),
          " lacking catalogue dam height:", len(miss))
    print("  gain a height from NRLD:", len(mm), mm.confidence.value_counts().to_dict())
    print("  of which high/name/location_storage:", int(mm.confidence.isin(["high", "name", "location_storage"]).sum()))
    if len(both):
        for k, grp in both.groupby("confidence"):
            dd = (grp.height_m - grp.gdw_dam_hgt_m).abs()
            print(f"   height agreement [{k}] n={len(grp)} median |diff| {dd.median():.1f} m")
    print("  analysed reservoirs matched at all:", int(m.gdw_id.isin(resset).sum()))
    return m


if __name__ == "__main__":
    df = clean()
    df.to_parquet(OUT, index=False)
    qc(df)
    print("earthen dams in register:", int((df.dam_type == "earthen").sum()),
          " (+ composite/earth-cum-masonry:", int((df.dam_type == "composite").sum()), ")")
    match(df)
