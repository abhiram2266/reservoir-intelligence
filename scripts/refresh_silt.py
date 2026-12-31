"""Redo the saved silt answer and silt map of every analysed dam from what is already on disk (no download). usage: refresh_silt.py [gdw ids]"""
import sys, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))


def one(rid):
    from ris import catalog, inflow, scene, store
    a = (store.read_json(rid, "sediment") or {}).get("loss_now_mcm")
    try:
        m = scene.model(catalog.get_reservoir(int(rid[4:])), refresh=True); inflow.rescale(rid)      # the mud follows the silt answer
        return rid, a, m and m["loss_now_mcm"], ""
    except Exception as e:  # noqa: BLE001
        return rid, a, None, f"PROBLEM {type(e).__name__}: {str(e)[:120]}"


if __name__ == "__main__":
    from ris import store
    ids = [f"gdw-{a}" for a in sys.argv[1:]] or [r for r in store.processed_ids() if r.startswith("gdw-") and store.read_json(r, "summary")]
    with ProcessPoolExecutor(4) as ex: R = list(ex.map(one, ids, chunksize=4))
    for r in R:
        if r[3] or (r[1] or 0) != (r[2] or 0): print(*r)
    print("SILT DONE", len(R), "dams,", sum(1 for r in R if r[2]), "with an answer,", sum(1 for r in R if (r[1] or 0) != (r[2] or 0)), "changed,", sum(1 for r in R if r[3]), "problems")
