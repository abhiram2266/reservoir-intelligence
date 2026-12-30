"""Pull the newest data for every dam, then check the model on it. usage: check_latest.py <out.csv> [--ids 334,1931] [--workers 2]
1. newest satellite images, water levels and silt answer for each dam (ris.monitor.check);
2. how old the data behind each dam is now, with every failure listed;
3. the score against the surveys (scripts/gap1/score_snapshot.py). Surveys are only ever the check.
To compare two versions of a model, run this once and then score both on the same pulled data."""
import subprocess, sys, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from ris import catalog, gee, monitor, store  # noqa: E402
arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d  # noqa: E731
ids = [f"gdw-{g}" for g in arg("--ids", "").split(",") if g] or [r for r in store.processed_ids() if r.startswith("gdw-") and store.read_json(r, "summary")]


def one(rid):
    try:
        s = monitor.check(catalog.get_reservoir(int(rid[4:])))
        bad = [str(s[k]) for k in ("levels", "silt") if "error" in str(s.get(k))]
        r = (rid, s.get("newest_data"), s.get("message"), "; ".join(bad))
    except Exception as e:  # noqa: BLE001 - one failure must not stop the round, but it is reported
        r = (rid, None, None, f"{type(e).__name__}: {str(e)[:160]}")
    print(*r, flush=True)
    return r


gee.init()
with ThreadPoolExecutor(int(arg("--workers", 2))) as ex:
    out = list(ex.map(one, ids))
bad = [r for r in out if r[3]]; age = sorted((date.today() - date.fromisoformat(r[1])).days for r in out if r[1])
print(f"PULLED {len(out)} dams, {len(bad)} with problems; newest image with a level: median {age[len(age) // 2] if age else None} days old, oldest {age[-1] if age else None}")
for r in bad:
    print("PROBLEM", r[0], r[3])
subprocess.run([sys.executable, str(ROOT / "scripts/gap1/score_snapshot.py"), sys.argv[1]], check=True)
print("CHECK DONE", sys.argv[1])
