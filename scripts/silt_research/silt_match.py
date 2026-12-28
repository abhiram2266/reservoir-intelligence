"""Match each surveyed lake (CWC compendium) to the national dam register (NRSD-2025) for location and basin.
Rule: same state; a register name word (>=4 letters, not generic) appears in the survey's name; year built within
3 years if both known; storage within a factor of 3. Best = most shared words, then closest storage."""
import re, numpy as np, pandas as pd
s = pd.read_csv("docs/paper/results/silt_split.csv")
n = pd.read_parquet("data/official/nrld.parquet")
GEN = {"dam", "tank", "reservoir", "project", "lake", "large", "small", "medium", "major", "minor", "nala", "river", "new", "old", "barrage", "weir", "anicut", "sagar"}
words = lambda t: {w for w in re.findall(r"[a-z]{4,}", str(t).lower()) if w not in GEN}
st = lambda t: re.sub(r"[^a-z]", "", str(t).lower())
n["st"], n["w"] = n.state.map(st), n.name.map(words)
out = []
for i, r in s.iterrows():
    c = n[n.st == st(r.state)]
    sw = words(r.name_river)
    best = None
    for _, m in c.iterrows():
        k = len(m.w & sw)
        if not k: continue
        if pd.notna(m.year_completed) and abs(int(m.year_completed) - r.year_built) > 3: continue
        if pd.notna(m.gross_storage_mcm) and m.gross_storage_mcm > 0 and not (1/3 < m.gross_storage_mcm / r.initial_mcm < 3): continue
        gs = m.gross_storage_mcm if pd.notna(m.gross_storage_mcm) and m.gross_storage_mcm > 0 else r.initial_mcm
        key = (k, -abs(np.log(gs / r.initial_mcm)))
        if best is None or key > best[0]: best = (key, m)
    if best is not None:
        m = best[1]
        out.append(dict(i=i, nrld_id=m.nrld_id, reg_name=m["name"], reg_year=m.year_completed, reg_mcm=m.gross_storage_mcm, lat=m.latitude, lon=m.longitude, basin=m.basin,
                        height_m=m.height_m, dam_type=m.dam_type, coord_ok=m.coord_ok))
o = pd.DataFrame(out).set_index("i")
s = s.join(o)
s.to_csv("docs/paper/results/silt_split_matched.csv", index=False)
ok = s.nrld_id.notna()
print(f"matched {ok.sum()} of {len(s)}; with good coordinates {(ok & s.coord_ok.fillna(False).astype(bool)).sum()}")
print(s.groupby("part").nrld_id.apply(lambda x: x.notna().mean()).round(2).to_dict())
print(s.loc[ok, ["name_river", "reg_name", "year_built", "reg_year", "initial_mcm", "reg_mcm"]].sample(12, random_state=3).to_string())
print("register ids used twice:", s.nrld_id.dropna().duplicated().sum())
