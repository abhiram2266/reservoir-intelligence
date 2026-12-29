"""Sentinel-2 areas on gauge days for surveyed Chhattisgarh dams outside the app (rule in docs/paper/gap1_results.md). usage: cg_new_areas.py [images] [workers]"""
import sys, warnings; warnings.filterwarnings("ignore")
import fresh_areas as F
from cg_low_check import *
import requests, time
from concurrent.futures import ThreadPoolExecutor, as_completed
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, pc
NEW = {"baherakhar": "Beharakhar", "balar balar": "Ballar", "banki banki": "Banki", "chhirpani": "Chhirpani", "dudhawa": "Dudhawa", "gej gej": "Gej", "ghongha": "Ghongha", "ghunghutta": "Shyam", "jhumka": "Jhumka", "khamhar": "Khamarpakut", "kinkari": "Kinkari", "matiyamoti": "Matiyamoti", "saroda": "Saroda"}


def matched():
    c = pd.read_csv(ROOT / "data/benchmark/fresh_candidates_raw.csv").drop_duplicates("g"); out = {}
    for k, dam in NEW.items():
        r = c[c.lake.str.startswith("chhattisgarh|" + k)]
        if len(r): out[dam] = r.iloc[0].copy()
    if "Kinkari" in out: out["Kinkari"]["g"] = 9858      # was linked to Kumhari (gdw 5038, 11.6 MCM); 9858 has Kinkari's own 16.79 MCM
    return out


def dates(bb):                                             # as fresh_areas.dates, but from 2016
    out, body = [], {"collections": ["sentinel-2-l2a"], "bbox": bb, "datetime": "2016-01-01T00:00:00Z/2025-12-31T00:00:00Z", "limit": 500, "query": {"eo:cloud_cover": {"lt": 10}}}
    while body:
        for k in range(4):
            try: j = requests.post(pc.STAC, json=body, headers=pc.H, timeout=90).json(); j["features"]; break
            except Exception: time.sleep(4 * (k + 1))
        out += [i["properties"]["datetime"][:10] for i in j["features"]]; n = [l for l in j.get("links", []) if l["rel"] == "next"]; body = n[0].get("body") if n else None
    return pd.DataFrame({"date": pd.to_datetime(sorted(set(out))).astype("datetime64[ns]")})


if __name__ == "__main__":
    F.D = ROOT / "data/benchmark/cg_new"; F.D.mkdir(exist_ok=True); F.dates = dates; t = table(); M = matched(); print("matched", {k: (int(v.g), v.cap, v.gross0) for k, v in M.items()}, "missing", set(NEW.values()) - set(M), flush=True); G = []
    for dam, r in M.items():
        q, full, cap = clean(t, dam); q[["date", "level"]].rename(columns={"level": "level_m"}).to_csv(F.D / f"levels_{int(r.g)}.csv", index=False); G.append(int(r.g))
    t0 = time.time()
    with ThreadPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 4) as ex:
        for f in as_completed([ex.submit(F.dam, g, int(sys.argv[1]) if len(sys.argv) > 1 else 40) for g in G]): print(*f.result(), round(time.time() - t0), flush=True)
    print("AREAS DONE")
