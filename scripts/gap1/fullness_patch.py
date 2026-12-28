"""Fullness clue for small training lakes with NO lake outline anywhere: dam register (NRLD) point -> JRC occurrence
in a box around it -> the connected patch of ever-wet pixels touching (within 600 m of) the dam point = the lake.
Guard: patch area (max water extent) must be plausible for the book capacity (mean depth 1-60 m). Appends to
data/benchmark/gap1_fullness.csv with gdw_id = -1."""
import sys, time
from pathlib import Path
import numpy as np, pandas as pd
from rapidfuzz import fuzz, process
from scipy import ndimage
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris.siltplace import _pc  # noqa: E402
import rasterio  # noqa: E402
from rasterio.windows import from_bounds  # noqa: E402

OUT = ROOT / "data/benchmark/gap1_fullness.csv"
d = pd.read_csv(ROOT / "data/benchmark/gap1_dead_split.csv")
have = set(pd.read_csv(OUT).lake)
sh = pd.read_csv(ROOT / "data/benchmark/gap1_dam_shape.csv").drop_duplicates("lake")[["lake", "GDW_ID"]]
ex = pd.read_csv(ROOT / "data/benchmark/gap1_lake_gdw_extra.csv")
placed = set(sh.dropna().lake) | set(ex.lake)
miss = d.drop_duplicates("lake"); miss = miss[~miss.lake.isin(placed | have)]
nr = pd.read_parquet(ROOT / "data/official/nrld.parquet"); nr = nr[nr.coord_ok.fillna(False).astype(bool)]
rows = []
for r in miss.itertuples():
    c = nr[nr.state.str.lower() == str(r.state).lower()]
    words = str(r.name_river).split(); best = None
    for q in {words[0], " ".join(words[: max(1, len(words) // 2)])}:
        m = process.extractOne(q, c.name.tolist(), scorer=fuzz.WRatio) if len(c) else None
        if m and m[1] >= 90 and (best is None or m[1] > best[1]):
            best = m
    if not best:
        continue
    row = c[c.name == best[0]].iloc[0]; lon, lat = row.longitude, row.latitude
    half = .12; b = [lon - half, lat - half, lon + half, lat + half]
    arr = None
    for k in range(3):
        try:
            feats, tok = _pc("jrc-gsw", b)
            for it in feats:
                with rasterio.open(f"{it['assets']['occurrence']['href']}?{tok}") as src:
                    w = from_bounds(*b, src.transform); a = src.read(1, window=w, boundless=True, fill_value=0)
                    tr = src.window_transform(w)
                    arr = a if arr is None else np.where(a > 0, a, arr)
            break
        except Exception:  # noqa: BLE001
            time.sleep(10 * (k + 1))
    if arr is None:
        continue
    arr = np.where(arr > 100, 0, arr)
    lab, n = ndimage.label(arr > 0)
    col, rw = ~tr * (lon, lat); rw, col = int(rw), int(col)
    rad = int(600 / 30)
    win = lab[max(rw - rad, 0): rw + rad, max(col - rad, 0): col + rad]
    ids, cnt = np.unique(win[win > 0], return_counts=True)
    if not len(ids):
        print(f"{r.lake}: no water near dam point"); continue
    # biggest patch touching the dam neighbourhood
    sizes = ndimage.sum(np.ones_like(lab), lab, ids); k = ids[np.argmax(sizes)]
    v = arr[lab == k].astype(float)
    area_km2 = len(v) * (30 * 30) / 1e6
    depth = r.gross0 / area_km2 if area_km2 else np.inf
    if not (1 <= depth <= 60) or len(v) < 20:
        print(f"{r.lake}: patch {area_km2:.1f} km2 implausible for {r.gross0} MCM"); continue
    rows.append({"lake": r.lake, "gdw_id": -1, "occ_mean": float(v.mean()), "core": float(np.mean(v >= 90)),
                 "occ_p25": float(np.percentile(v, 25)), "pixels": int(len(v))})
    print(f"{r.lake}: {area_km2:.1f} km2, mean {v.mean():.0f}%")
pd.concat([pd.read_csv(OUT), pd.DataFrame(rows)], ignore_index=True).drop_duplicates("lake").to_csv(OUT, index=False)
print("added", len(rows))
