"""Bring analysed dams up to date with data/official/dam_facts.csv: capacity, build year, silt model.
Only dams whose facts changed, or that have a depth map but no silt answer. Usage: apply_dam_facts.py [--ids a,b] [--force]"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))

FORCE = "--force" in sys.argv      # rebuild even when the dam facts are unchanged (after a change of method)


def one(rid):
    from ris import catalog, scene, store
    try:
        old = store.read_json(rid, "reservoir"); a0 = dict(old["attrs"])
        new = catalog.get_reservoir(int(rid[4:])).attrs
        keys = ("cap_mcm", "year_dam", "cap_source", "year_source")
        sed = store.read_json(rid, "sediment") or {}
        res = catalog.Reservoir.from_dict(old)
        if not FORCE and all(a0.get(k) == new.get(k) for k in keys) and sed and sed.get("original_source") == new.get("cap_source"):
            dead0 = (sed.get("dead_zone") or {}).get("dead0_mcm"); live = scene._design_live(res)
            want = None if live is None else res.attrs["cap_mcm"] - live
            if (dead0 is None) == (want is None) and (want is None or abs(dead0 - want) < 0.02 * max(want, 1)):
                return rid, "same", None, None
        for k in keys:
            if new.get(k) is None: old["attrs"].pop(k, None) if "source" in k else old["attrs"].__setitem__(k, None)
            else: old["attrs"][k] = new[k]
        store.write_json(rid, "reservoir", old); res = catalog.Reservoir.from_dict(old)
        m = scene.model(res, refresh=True)
        fc = store.read_json(rid, "forecast")          # only the two dam facts; the forecast lines do not use them
        if fc:
            store.write_json(rid, "forecast", {**fc, "original_capacity_mcm": new.get("cap_mcm"), "year_built": new.get("year_dam")})
        return rid, "updated" if m else "still no silt answer", (a0.get("cap_mcm"), new.get("cap_mcm")), m and (sed.get("loss_now_mcm"), m["loss_now_mcm"])
    except Exception as e:  # noqa: BLE001
        return rid, f"ERROR {type(e).__name__}: {e}", None, None


if __name__ == "__main__":
    from ris import store
    ids = sys.argv[2].split(",") if "--ids" in sys.argv else [r for r in store.processed_ids() if r.startswith("gdw-")]
    with ProcessPoolExecutor(8) as ex:
        out = list(ex.map(one, ids))
    for r in out:
        if r[1] != "same":
            print(*r)
    print({k: sum(r[1].split()[0] == k for r in out) for k in {r[1].split()[0] for r in out}})
