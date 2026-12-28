"""Build the home map's extra layers from OpenStreetMap downloads in data/raw/osm/:
  web/geo/osm_dams.json   - dams and weirs missing from the GDW catalogue, plus OSM names for unnamed GDW dams
  web/geo/india_places.json - cities and towns, for labels when a state is opened
Inputs: dams_all.tsv (type, id, lat, lon, name, name:en, waterway) and places_all.tsv (lat, lon, name, name:en, place, population)."""
import csv, json, os, sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
os.environ["RIS_NO_DAM_LABELS"] = "1"  # start from the catalogue's own names, not ones this script added last time
sys.path.insert(0, str(ROOT))
from ris import catalog  # noqa: E402

OSM = ROOT / "data" / "raw" / "osm"
GEO = ROOT / "web" / "geo"
meta = json.loads((GEO / "india_terrain.json").read_text())
img = np.asarray(Image.open(GEO / "india_terrain.png"))
L0, B0, L1, B1 = meta["bbox"]


def state_of(lon, lat):
    x = int((lon - L0) / (L1 - L0) * meta["w"]); y = int((B1 - lat) / (B1 - B0) * meta["h"])
    if 0 <= x < meta["w"] and 0 <= y < meta["h"] and img[y, x, 3] > 250:
        return int(img[y, x, 1])
    return 0


def name_of(row):
    en, local = (row.get("name:en") or "").strip(), (row.get("name") or "").strip()
    return en or local


def km_grid(lons, lats):
    return np.c_[np.asarray(lons) * 111.32 * np.cos(np.radians(22)), np.asarray(lats) * 110.57]


# ---------------------------------------------------------------- dams
seen, osm = set(), []
with open(OSM / "dams_all.tsv", encoding="utf-8") as f:
    for r in csv.reader(f, delimiter="\t"):
        if len(r) < 7 or not r[2]:
            continue
        key = (r[0], r[1])
        if key in seen:
            continue
        seen.add(key)
        lon, lat = float(r[3]), float(r[2])
        sid = state_of(lon, lat)
        if sid:
            osm.append((lon, lat, name_of({"name": r[4], "name:en": r[5]}), 1 if r[6] == "weir" else 0, sid, r[0][0] + r[1]))

cat = catalog.load_catalog()
ind = cat[cat.country == "India"]
g_xy = km_grid(ind.lon, ind.lat)
o_xy = km_grid([d[0] for d in osm], [d[1] for d in osm])

# OSM names for GDW dams without one (nearest named OSM dam within 2 km)
names = {}
named = np.array([bool(d[2]) and not d[3] for d in osm])
if named.any():
    nx = o_xy[named]; nn = [d for d in osm if d[2] and not d[3]]
    for (gid, disp), p in zip(zip(ind.gdw_id, ind.display_name), g_xy):
        if str(disp).startswith("Unnamed"):
            dd = ((nx - p) ** 2).sum(1); j = int(dd.argmin())
            if dd[j] < 4:
                names[int(gid)] = nn[j][2]

# keep OSM features not already in GDW (nothing within 1.5 km), and thin near-duplicates
extra, kept = [], np.empty((0, 2))
for d, p in zip(osm, o_xy):
    # only real dams with a mapped wall: waterway=dam drawn as a line or area (no weirs, no bare points)
    if d[3] or d[5][0] == "n":
        continue
    if ((g_xy - p) ** 2).sum(1).min() < 2.25:
        continue
    if len(kept) and ((kept - p) ** 2).sum(1).min() < 0.09:
        continue
    kept = np.vstack([kept, p]) if len(kept) < 1 else np.vstack([kept, p])
    extra.append([round(d[0], 4), round(d[1], 4), d[2], d[3], d[4], d[5]])
(GEO / "osm_dams.json").write_text(json.dumps({"source": "OpenStreetMap contributors (ODbL)", "dams": extra, "names": names},
                                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"osm features {len(osm)}, extra dams {len(extra)}, named unnamed-GDW {len(names)}")

# ---------------------------------------------------------------- places
pf = OSM / "places_all.tsv"
if pf.exists():
    out, seenp = [], set()
    with open(pf, encoding="utf-8") as f:
        for r in csv.reader(f, delimiter="\t"):
            if len(r) < 6 or not r[0]:
                continue
            lon, lat = float(r[1]), float(r[0]); nm = name_of({"name": r[2], "name:en": r[3]})
            sid = state_of(lon, lat)
            if not nm or not sid or (nm, sid) in seenp:
                continue
            seenp.add((nm, sid))
            try:
                pop = int(str(r[5]).replace(",", "").split(".")[0] or 0)
            except ValueError:
                pop = 0
            out.append([round(lon, 4), round(lat, 4), nm, pop, 1 if r[4] == "city" else 0, sid])
    out.sort(key=lambda p: (-p[4], -p[3]))
    (GEO / "india_places.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"places {len(out)}")
