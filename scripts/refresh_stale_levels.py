"""Rebuild levels, pairs and curves for dams whose satellite lake link changed after their levels were made.
usage: refresh_stale_levels.py <gdw ids ...>   SWOT is left out where it is clearly another lake (rule: docs/paper/gap1_results.md)."""
import sys, warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); warnings.filterwarnings("ignore")


def bad(lv, info, rid):
    from ris import satsilt, store
    import pandas as pd
    n = next((x for x in info["alignment"] if x["source"] == "SWOT"), None)
    if n is None: return None
    if n.get("agreement_m") is not None and n["agreement_m"] > 1: return f"disagrees with the other source by {n['agreement_m']} m"
    if n.get("common_days") is None:                      # SWOT is the only or the longest record
        full, low = satsilt.levels(rid)
        r = pd.read_csv(satsilt.ROOT / "data/benchmark/rsms_match.csv").drop_duplicates("rid").set_index("rid")
        if not full and rid in r.index and r.km[rid] < 5: full = r.rfrl[rid]
        s = lv[lv.source == "SWOT"].level_m.median()
        if full and full == full and not (low if low is not None else full - 60) - 5 <= s <= full + 5: return f"median {s:.1f} m does not fit full level {full}"
        o = next((x for x in info["alignment"] if x["source"] != "SWOT" and (x.get("agreement_m") or 0) > 1), None)
        if o: return f"disagrees with {o['source']} by {o['agreement_m']} m"
    return None


def one(g):
    from ris import catalog, levels, pipeline
    res = catalog.get_reservoir(g); real = levels.collect; why = None
    lv, info = real(res); why = bad(lv, info, res.id)
    if why:
        find, levels.find_swot_lake_id = levels.find_swot_lake_id, lambda *_: None
        lv, info = real(res); levels.find_swot_lake_id = find; info["sources"]["SWOT"] = {"status": "left out: another lake", "reason": why}
    levels.collect = lambda *_: (lv, info); r = pipeline.Run(res, None, full=True)
    try:
        out = r.step_levels(); st = "ok"
        try: r.step_storage()
        except pipeline.SkipStep as e: st = f"no curve: {e}"
    finally: levels.collect = real
    n = next((x for x in info["alignment"] if x["source"] == "SWOT"), {})
    return f"{res.id} {res.name[:26]:26} pairs {out['pairs']:4d} terrain_only={info.get('terrain_only')} SWOT {why or (n.get('role','-'), n.get('agreement_m'), n.get('common_days'))} {st}"


if __name__ == "__main__":
    with ProcessPoolExecutor(6) as ex:
        F = {ex.submit(one, int(g)): g for g in sys.argv[1:]}
        for f in as_completed(F):
            try: print(f.result(), flush=True)
            except Exception as e: print("gdw-" + F[f], "FAILED", type(e).__name__, str(e)[:200], flush=True)
    print("REFRESH DONE", flush=True)
