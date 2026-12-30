"""Build year and original capacity for Indian dams, corrected with real records -> data/official/dam_facts.csv.

The world database (Global Dam Watch, GDW) has no build year for many Indian dams, and its capacity is then often only
an estimate. India's dam register (NRSD-2025) has recorded figures. Nothing is guessed and NO silt survey is used here:
  year      GDW, else the register.
  capacity  GDW, except when the register is better supported:
              - "impossible": GDW holds less than 0.9 x the space the satellites measured between the lowest and highest
                water seen, or less than 0.9 x the official live capacity (CWC weekly bulletin); the register does not.
              - "estimated": GDW has no build year for the dam (its capacity is then mostly derived from lake area).
              - "too large": GDW is at least 1.5 x a register figure that fits the measurements.
Register entries typed in BCM instead of MCM are fixed when x1000 lands within a factor 3 of GDW.
Checked against sonar surveys by scripts/gap1/dam_facts_test.py.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from ris import store  # noqa: E402
from ris.config import CATALOG_PATH  # noqa: E402

OFF = ROOT / "data/official"
TRUSTED = {"high", "name", "location_storage"}
# Matches the automatic step missed, each checked by hand: name, distance, height and satellite-measured volume.
HAND = {1928: "AP01HH0062",   # Somasila: same name, height 39 m, 2,208 vs GDW 2,210 MCM
        347: "Singur",        # Singur: same name, 33 m, 847 vs 850 MCM (register coordinates are wrong)
        7623: "GJ208MH0835",  # Dharoi, 1.3 km, same name
        9474: "MP08MH0074",  # Pagara: same name, 1927, 120 MCM (register place is wrong)
        7657: "AP01HH0057",   # Donkarayi / Donkarai, same river system
        7666: "AP01HH0133",   # Kandaleru: satellites measure 1,274 MCM, GDW says 455, register 1,926
        7665: "AP01MH0018",   # Bhairavanitippa, 1.1 km
        7671: "TN68LH0128",   # Veeranam, 3.4 km
        7637: "MH09HH0454",   # Karanjwan, 1.6 km
        7640: "MH295LH3557",  # Tansa, 1.3 km (register has the year only)
        7641: "MH09HH1011",   # Bhatsa, 0.3 km
        25748: "TN12LH0010",  # Poondi, 0.5 km: satellites 91.9, register 91.5 MCM
        7621: "UP13MH0016",   # Dhandhraul on the Ghaghar, 1.5 km
        27059: "RA11LH0036",  # Sareri, 1.1 km
        27062: "RA11LH0177",  # Nahar Sagar, 0.7 km: satellites 25.6, register 24.7 MCM
        27068: "RA11MH0038",  # Arwar, 1.0 km: satellites 47.0, register 47.9 MCM
        27092: "RA11MH0020",  # Dheel, 0.1 km
        7634: "MH09MH0228",   # Sirpur, 0.8 km
        7636: "CG03MH0007",   # Tandula, 0.6 km: satellites 258, register 312 MCM
        26113: "Cumbhum",     # Cumbum Tank, 0.5 km
        40154: "Lower Dudhana"}   # 0.1 km


def pick(gdw, has_year, reg, measured, live):
    """(capacity MCM, reason). All MCM; None / NaN = unknown."""
    ok = lambda v: v is not None and v == v and v > 0
    if not ok(reg):
        return (gdw if ok(gdw) else None), "gdw"
    if not ok(gdw):
        return reg, "register only"
    m, b = (measured if ok(measured) else 0), (live if ok(live) else 0)
    slack = 0.9 if has_year else 0.75
    lim = max(m, b)
    fits = lambda c, s: c >= s * lim
    if not fits(gdw, .9) and not fits(reg, slack):   # the measured volume itself is suspect: trust the bulletin only
        lim = b
    if fits(reg, slack):
        if not fits(gdw, .9):
            return reg, "impossible"
        if not has_year:
            return reg, "estimated"
        if gdw >= 1.5 * reg:
            return reg, "too large"
    return gdw, "gdw"


def fix_units(reg, gdw):
    return reg * 1000 if reg == reg and gdw == gdw and 0 < reg < gdw / 300 and 1 / 3 < reg * 1000 / gdw < 3 else reg


def build() -> pd.DataFrame:
    n = pd.read_parquet(OFF / "nrld.parquet")
    byid = n.drop_duplicates("nrld_id").set_index("nrld_id")
    m = pd.read_csv(OFF / "nrld_gdw_match.csv")
    link = {int(r.gdw_id): r.nrld_id for r in m[m.confidence.isin(TRUSTED)].itertuples()}
    how = {int(r.gdw_id): r.confidence for r in m.itertuples()}
    for g, k in HAND.items():
        if k not in byid.index:
            c = n[n.name.str.contains(k, case=False, na=False) & (n.gross_storage_mcm > 50)]
            if len(c) != 1:
                print("hand link not unique:", g, k, len(c)); continue
            k = c.nrld_id.iloc[0]
        link[g] = k; how[g] = "checked by hand"
    cat = pd.read_parquet(CATALOG_PATH).drop_duplicates("gdw_id").set_index("gdw_id")
    out = []
    for g, k in link.items():
        if g not in cat.index:
            continue
        r, c, rid = byid.loc[k], cat.loc[g], f"gdw-{g}"
        gdw, yr = float(c.cap_mcm) if pd.notna(c.cap_mcm) else np.nan, c.year_dam
        reg = fix_units(float(r.gross_storage_mcm), gdw)
        info = store.read_json(rid, "depth_info") if (store.RESULTS_DIR / rid).exists() else None
        w = store.read_df(rid, "cwc_weekly") if info else None
        col = next((x for x in w.columns if "live_cap" in x), None) if w is not None and len(w) else None
        live = float(w[col].dropna().iloc[-1]) * 1000 if col and w[col].notna().any() else np.nan
        cap, why = pick(gdw, pd.notna(yr), reg, (info or {}).get("curve_volume_above_lowest_mcm"), live)
        rg, rl = r.gross_storage_mcm, r.live_storage_mcm
        year = yr if pd.notna(yr) else r.year_completed
        out.append({"gdw_id": g, "nrld_id": k, "register_name": r["name"], "match": how[g],
                    "year": year, "year_source": "GDW" if pd.notna(yr) else "register",
                    "cap_mcm": None if cap is None else round(cap, 3), "cap_reason": why, "gdw_cap_mcm": gdw, "register_cap_mcm": reg,
                    "live_share": round(rl / rg, 4) if rg == rg and rl == rl and 0 < rl < rg else None})
    return with_design(confirm_with_cwc(pd.DataFrame(out))).sort_values("gdw_id")


def with_design(d: pd.DataFrame) -> pd.DataFrame:
    """Official design capacity where GDW's cannot fit in the lake (area near full x depth, scripts/gap1/new_levels_measure.py).
    Each case is listed with its proof in docs/paper/gap1_results.md; no survey."""
    p = OFF / "design_capacity.csv"
    for r in pd.read_csv(p).itertuples() if p.exists() else ():
        new = {"cap_mcm": r.cap_mcm, "cap_reason": "does not fit the lake", "live_share": r.live_share, "cap_source": r.source}
        i = d.index[d.gdw_id == r.gdw_id]
        if len(i):
            for k, v in new.items():
                d.loc[i, k] = v
        else:
            d = pd.concat([d, pd.DataFrame([{"gdw_id": r.gdw_id, "register_name": r.name, "match": "design list", "year_source": "GDW", **new}])], ignore_index=True)
    return d


def confirm_with_cwc(d: pd.DataFrame) -> pd.DataFrame:
    """Raise a total capacity that is really only the usable part, or plainly impossible. Needs two proofs, never a sonar survey:
    CWC's list (data/official/cwc_rsms_registry.json) gives a USABLE capacity of at least 99 % of our TOTAL and a total over 15 % larger;
    and either the register's total is within 10 % of CWC's, or the satellite already sees over 90 % of our total.
    CWC's list is never used to lower a figure: several of its totals are already reduced after sonar surveys.
    Inputs: data/benchmark/cap_referee.csv (scripts/gap1/dsl_check.py, cap_referee.py)."""
    p = OFF.parent / "benchmark" / "cap_referee.csv"
    if not p.exists():
        return d
    for r in pd.read_csv(p).itertuples():
        g = int(r.rid[4:]) if r.rid.startswith("gdw-") else None
        row = d[d.gdw_id == g]; ours = float(row.cap_mcm.iloc[0]) if len(row) else r.ours
        if g is None or r.km > 2 or not (r.cwc_live >= .99 * ours and r.cwc > 1.15 * ours):
            continue
        reg = float(row.register_cap_mcm.iloc[0]) if len(row) else np.nan
        agree = reg == reg and abs(reg / r.cwc - 1) < .1
        if not (agree or (r.seen_mcm > .9 * ours and r.rho >= .8)):
            continue
        new = {"cap_mcm": round(reg if agree else r.cwc, 3), "cap_reason": "usable only"}
        if len(row):
            d.loc[row.index, list(new)] = list(new.values())
        else:
            d = pd.concat([d, pd.DataFrame([{"gdw_id": g, "register_name": r.rsms, "match": "CWC list", "gdw_cap_mcm": ours, **new}])], ignore_index=True)
        print("capacity raised:", r.name, ours, "->", new["cap_mcm"])
    return d


if __name__ == "__main__":
    d = build(); d.to_csv(OFF / "dam_facts.csv", index=False)
    print(len(d), "dams;", (d.year_source == "register").sum(), "years added;", d.cap_reason.value_counts().to_dict())
