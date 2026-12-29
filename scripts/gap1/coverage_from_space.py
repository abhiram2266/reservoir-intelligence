"""How many app dams that keep the model alone today could be corrected with levels taken from space? Same checks as fresh_test.py. No survey used."""
import warnings; warnings.filterwarnings("ignore")
from range_from_space import *
from ris import catalog, scene  # noqa: E402
have = set((ROOT / "data/benchmark/satsilt_ids.txt").read_text().strip().split(",")); F = catalog.dam_facts()
def f(rid):
    if not rid.startswith("gdw-"): return rid, "not in the dam database", None
    if rid in have: return rid, "corrected already", None
    res = catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")); l0 = scene._design_live(res); p = store.read_df(rid, "pairs", ["date"])
    if not l0: return rid, "no usable-capacity record", None
    if (F.get(int(rid[4:])) or {}).get("cap_reason") == "too large": return rid, "capacity too large", None
    if p is None or len(p) < 15: return rid, "too few pairs", None
    x = seen(p[p.date.dt.year >= p.date.dt.year.max() - 9])
    if x is None: return rid, "too few pairs", None
    if x["rho"] < .8: return rid, "area and level do not agree", None
    if x["a_lo"] / x["a_hi"] >= .45: return rid, "never seen low", None
    h = x["hi"] - x["lo"]; now = x["v"] + .24 * h * x["a_lo"] * .7
    if l0 / (1.24 * h) > x["a_hi"]: return rid, "impossible area", None
    return rid, "more space than at the start" if now > 1.15 * l0 else "NEW: could be corrected", now / l0
d = pd.DataFrame(ThreadPoolExecutor(6).map(f, store.processed_ids()), columns=["rid", "why", "left"]); print(d.why.value_counts().to_string()); print(d.left.describe().round(2).to_dict())
