"""Collect water levels again for every dam (newest readings, repairs in ris.levels / ris.cwcweekly applied) and redo storage and silt.
usage: refresh_levels.py [gdw ids]"""
import sys, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from ris import catalog, monitor, store  # noqa: E402
ids = [f"gdw-{a}" for a in sys.argv[1:]] or [r for r in store.processed_ids() if r.startswith("gdw-") and store.read_json(r, "summary")]


def one(rid):
    st = store.read_json(rid, "monitor") or {}
    try:
        n0 = len(store.read_df(rid, "pairs", ["date"])); monitor.refresh_answer(catalog.get_reservoir(int(rid[4:])), st); store.write_json(rid, "monitor", st)
        out = f"pairs {n0} -> {len(store.read_df(rid, 'pairs', ['date']))}, dropped {(store.read_json(rid, 'levels_info') or {}).get('impossible_readings_dropped', 0)}"
        bad = [str(st[k])[:150] for k in ("levels", "silt") if "error" in str(st.get(k))]
        out += " PROBLEM " + "; ".join(bad) if bad else ""
    except Exception as e:  # noqa: BLE001
        out = f"PROBLEM {type(e).__name__}: {str(e)[:150]}"
    print(rid, out, flush=True)


with ThreadPoolExecutor(4) as ex: list(ex.map(one, ids))
print("REFRESH DONE", len(ids))
