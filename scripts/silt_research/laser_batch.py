"""Run laser_silt on every lake with ICESat-2 points and a CWC survey (survey used only to score). Resumable."""
import sys, json, glob, os
from pathlib import Path
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE))
ROOT = Path(r"C:\\Users\\abhik\\Desktop\\ASCII\\reservoir-intelligence")
import laser_silt
out = HERE / os.environ.get("LASER_OUT", "laser_batch_rim.jsonl")
done = {json.loads(l)["rid"] for l in open(out)} if out.exists() else set()
for p in sorted(glob.glob(str(ROOT / "data" / "icesat2" / "*.parquet"))):
    rid = os.path.basename(p)[:-8]
    f = ROOT / "data" / "results" / rid / "sediment.json"
    if rid in done or not f.exists():
        continue
    s = json.load(open(f))
    if s.get("kind") != "observed":                 # a real CWC survey (not the national-yield model)
        continue
    try:
        r = laser_silt.run(rid) or {"rid": rid, "skipped": "too few points"}
    except Exception as e:  # noqa: BLE001
        r = {"rid": rid, "error": f"{type(e).__name__}: {str(e)[:120]}"}
    r["survey_rate"] = s.get("rate_mcm_yr"); r["survey_src"] = s.get("source")
    with open(out, "a") as fh:
        fh.write(json.dumps(r, default=float) + "\n")
