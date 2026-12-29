"""Which starting capacity is right when official sources disagree? Referee: usable space the satellite measures today, between the lowest and highest level
SEEN (a lower bound of what the dam could ever hold). No sonar survey is used."""
import warnings; warnings.filterwarnings("ignore"); import sys; sys.path[:0] = ["scripts/gap1", "."]
from range_from_space import *
from ris import catalog
d = pd.read_csv(ROOT / "data/benchmark/rsms_match.csv"); F = catalog.dam_facts(); R = []
for r in d.itertuples():
    f = F.get(int(r.rid[4:])) or {}; p = store.read_df(r.rid, "pairs", ["date"]); x = None
    if p is not None and len(p) > 20: x = seen(p[p.date.dt.year >= p.date.dt.year.max() - 9])
    R.append(dict(rid=r.rid, name=r.name[:22], rsms=r.rsms, km=r.km, ours=r.cap, register=f.get("register_cap_mcm"), cwc=r.gross, cwc_live=r.live, seen_mcm=x and round(x["v"], 1), rho=x and round(x["rho"], 2), seen_m=x and round(x["hi"] - x["lo"], 1), top_km2=x and round(x["a_hi"], 1)))
x = pd.DataFrame(R); x["seen_over_ours"] = x.seen_mcm / x.ours; x["cwc_over_ours"] = x.cwc / x.ours; x.to_csv(ROOT / "data/benchmark/cap_referee.csv", index=False)
print("satellite already sees more than 95 % of our TOTAL capacity (impossible or nearly so):"); print(x[(x.seen_over_ours > .95) & (x.rho >= .8)].round(2).to_string()); print("\nofficial figure over 15 % larger than ours:"); print(x[x.cwc_over_ours > 1.15].round(2).to_string()); print("\nofficial figure at least 45 % smaller:"); print(x[x.cwc_over_ours < .55].round(2).to_string())
