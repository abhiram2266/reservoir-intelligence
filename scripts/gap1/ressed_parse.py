"""USGS RESSED (reservoir sedimentation survey database, JSON export 2013-04-04, public domain; Gray et al. 2010,
Development of a national, dynamic reservoir-sedimentation database) -> survey rows in the same form as our Indian
truth table: year built, year of survey, original capacity, storage lost, catchment. US data are used as extra
TRAINING rows only; Indian surveys stay the only test.
Run with python -I (downloaded file):  .venv/Scripts/python -I scripts/gap1/ressed_parse.py <json> <out.csv>"""
import json, sys, csv
AF, MI2 = 0.0012334818, 2.589988        # acre-foot -> MCM, square mile -> km2
d = json.load(open(sys.argv[1]))["ressed"]
L = lambda v: [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict)]     # single items are not wrapped in lists
st = lambda o: {s["stat_def_id"]: s.get("stat_value") for s in L(o.get("stat"))}
num = lambda v: float(v) if v not in (None, "") and str(v).strip() not in ("", "?") else None
rows = []
for r in d["reservoir"]:
    rs = st(r); catch = num(rs.get(8)) or num(rs.get(9))
    yb = (r.get("date_storage_began") or "")[:4]
    if not catch or not yb.isdigit():
        continue
    yb = int(yb); sv = []
    for s in L(r.get("survey")):
        ss = st(s); cap = num(ss.get(3)); y = (s.get("survey_date") or "")[:4]
        if cap and cap > 0 and y.isdigit():
            sv.append((int(y), cap, s.get("pool_type_cd")))
    if len(sv) < 2:
        continue
    sv.sort(key=lambda v: (v[0], -v[1])); y0, c0, pool = sv[0]
    if y0 > yb + 2:                     # first survey must be the original (at or near the start of storage)
        continue
    for y, c, p in sv[1:]:
        if p != pool or y <= yb or c >= c0:
            continue
        rows.append({"lake": f"us|{r['reservoir_id']}", "state": r.get("state_fips_alpha_cd"), "year_built": yb,
                     "year_survey": y, "gross0": c0 * AF, "gross_loss": (c0 - c) * AF, "catchment_km2": catch * MI2,
                     "precip_in": num(rs.get(14)), "lat": r.get("latitude"), "lon": r.get("longitude")})
w = csv.DictWriter(open(sys.argv[2], "w", newline=""), fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(len(rows), "surveys from", len({x["lake"] for x in rows}), "reservoirs")
