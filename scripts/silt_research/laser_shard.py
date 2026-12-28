"""Run laser_silt on a fixed list of lakes (one shard). usage: laser_shard.py <ids.txt> <shard> <nshards> <out.jsonl>"""
import sys, json
from pathlib import Path
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE))
ROOT = Path(r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence")
import laser_silt
ids = [l.strip() for l in open(sys.argv[1]) if l.strip()]
k, n, out = int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
done = {json.loads(l)["rid"] for l in open(out)} if out.exists() else set()
for rid in ids[k::n]:
    if rid in done: continue
    s = json.load(open(ROOT / "data" / "results" / rid / "sediment.json"))
    try:
        r = laser_silt.run(rid) or {"rid": rid, "skipped": "too few points"}
    except Exception as e:  # noqa: BLE001
        r = {"rid": rid, "error": f"{type(e).__name__}: {str(e)[:120]}"}
    r["survey_rate"] = s.get("rate_mcm_yr"); r["survey_src"] = s.get("source")
    with open(out, "a") as fh: fh.write(json.dumps(r, default=float) + "\n")
    print("done", rid, flush=True)
print("SHARD FINISHED", flush=True)
