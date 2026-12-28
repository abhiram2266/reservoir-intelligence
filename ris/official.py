"""Official reservoir records (India).

CEA "Daily Report of Hydro Reservoir" (Sub-Report-6), one PDF per day since late 2017:
    https://npp.gov.in/public-reports/cea/daily/dgr/DD-MM-YYYY/dgr6-YYYY-MM-DD.pdf
Each row: reservoir, state, then 16 numbers:
     0 FRL m          1 FRL ft         2 present level m   3 present level ft
     4 level same day last year m      5 ... ft            6 annual design potential (MU)
     7 MDDL m         8 MDDL ft        9 energy at FRL (MU) 10 energy at present level (MU)
    11 effective capacity at FRL (MCM) 12 ... MAFT
    13 effective capacity at present level (MCM)           14 ... MAFT
    15 cumulative energy generated since 1 April (MU)
"Effective capacity" is live storage. Levels are gauge levels in metres above mean sea level.

Downloaded PDFs are cached in data/raw/cea/; the parsed table for all reservoirs is saved to
data/official/cea_daily.parquet (small, safe to commit).
"""
from __future__ import annotations

import io
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from .config import DATA_DIR, USER_AGENT

CEA_URL = "https://npp.gov.in/public-reports/cea/daily/dgr/{dmy}/dgr6-{ymd}.pdf"
CEA_START = date(2017, 10, 1)
RAW_DIR = DATA_DIR / "raw" / "cea"
TABLE = DATA_DIR / "official" / "cea_daily.parquet"
FIELDS = ["frl_m", "frl_ft", "level_m", "level_ft", "level_last_year_m", "level_last_year_ft", "design_mu",
          "mddl_m", "mddl_ft", "energy_frl_mu", "energy_now_mu", "live_cap_frl_mcm", "live_cap_frl_maft",
          "live_storage_mcm", "live_storage_maft", "cum_energy_mu"]
_NUM = re.compile(r"^-?\d+(\.\d+)?$")


# ------------------------------------------------------------------------------------- download
def _path(d: date) -> Path:
    return RAW_DIR / f"dgr6-{d.isoformat()}.pdf"


def _fetch(d: date, session: requests.Session) -> str:
    p = _path(d)
    miss = p.with_suffix(".missing")
    if p.exists() or miss.exists():
        return "cached"
    url = CEA_URL.format(dmy=d.strftime("%d-%m-%Y"), ymd=d.isoformat())
    for attempt in range(3):
        try:
            r = session.get(url, timeout=60)
        except requests.RequestException:
            time.sleep(2 + 3 * attempt)
            continue
        if r.status_code == 404 or (r.ok and not r.content.startswith(b"%PDF")):
            if d < date.today() - timedelta(days=3):
                miss.touch()          # never published; do not ask again
            return "missing"
        if r.ok:
            p.write_bytes(r.content)
            return "ok"
        time.sleep(2 + 3 * attempt)
    return "error"


def download(start: date = CEA_START, end: date | None = None, workers: int = 4) -> dict[str, int]:
    """Fetch every daily report not yet cached. Polite: a few parallel requests at most."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    end = end or date.today()
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    with ThreadPoolExecutor(max_workers=workers) as pool:
        res = list(pool.map(lambda d: _fetch(d, s), days))
    return {k: res.count(k) for k in set(res)}


# ------------------------------------------------------------------------------------- parse
def parse_pdf(content: bytes, day: date) -> pd.DataFrame:
    from pypdf import PdfReader
    text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(content)).pages)
    rows = []
    for line in text.splitlines():
        tok = line.split()
        nums = []
        while tok and _NUM.match(tok[-1]):
            nums.insert(0, float(tok.pop()))
        if len(nums) != 16 or len(tok) < 2:
            continue
        label = " ".join(tok)
        rows.append({"date": pd.Timestamp(day), "label": label, **dict(zip(FIELDS, nums))})
    return pd.DataFrame(rows)


def build_table() -> pd.DataFrame:
    """Parse all cached PDFs into one table (all reservoirs, all days). Incremental."""
    old = pd.read_parquet(TABLE) if TABLE.exists() else pd.DataFrame()
    seen = set(old.date.dt.date) if len(old) else set()
    frames = [old] if len(old) else []
    for p in sorted(RAW_DIR.glob("dgr6-*.pdf")):
        d = date.fromisoformat(p.stem[5:])
        if d in seen:
            continue
        try:
            frames.append(parse_pdf(p.read_bytes(), d))
        except Exception:  # noqa: BLE001 - a corrupt PDF should not stop the rest
            continue
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if len(df):
        df["name"] = df.label.map(_name_of)
        TABLE.parent.mkdir(parents=True, exist_ok=True)
        df.sort_values(["name", "date"]).to_parquet(TABLE, index=False)
    return df


_STATES = ["Himachal", "Punjab", "Rajasthan", "Uttarakhand", "Uttar Pradesh", "Gujarat", "Madhya", "Maharashtra",
           "Andhra", "Telangana", "Karnataka", "Kerala", "Tamil Nadu", "Odisha", "Orissa", "Jharkhand", "West Bengal",
           "Bihar", "Chhattisgarh", "Meghalaya", "Tripura", "Manipur", "Nagaland", "Assam", "Sikkim", "Jammu",
           "Arunachal", "Goa", "Mizoram"]


def _name_of(label: str) -> str:
    for s in sorted(_STATES, key=len, reverse=True):
        i = label.find(" " + s)
        if i > 0:
            return label[:i].strip().upper()
    return label.strip().upper()


# ------------------------------------------------------------------------------------- lookup
MCFT_PER_MCM = 35.3147
MAX_LIVE_MCM = 30_000      # no Indian reservoir holds more live storage (largest, Indira Sagar, ~9,700)


def _fix_units(t: pd.DataFrame) -> pd.DataFrame:
    """Some bulletin rows give storage in million cubic feet under the MCM heading (Kalindi Supa: 133,260
    "MCM" for a ~3,770 MCM reservoir, the acre-feet column inflated the same way). Any reservoir whose
    capacity is beyond what any Indian reservoir holds is converted back, all its storage columns together."""
    if t is None or not len(t) or "live_cap_frl_mcm" not in t:
        return t
    bad = t.groupby("name").live_cap_frl_mcm.transform("median") > MAX_LIVE_MCM
    if bad.any():
        t = t.copy()
        for c in ("live_cap_frl_mcm", "live_storage_mcm"):
            t.loc[bad, c] = t.loc[bad, c] / MCFT_PER_MCM
        for c in ("live_cap_frl_maft", "live_storage_maft"):
            if c in t:
                t.loc[bad, c] = t.loc[bad, c] / MCFT_PER_MCM
    return t


def load_table() -> pd.DataFrame | None:
    return _fix_units(pd.read_parquet(TABLE)) if TABLE.exists() else None


def names() -> list[str]:
    t = load_table()
    return sorted(t.name.unique()) if t is not None else []


def match(res_name: str, alt_names: list[str] | None = None, country: str | None = None) -> str | None:
    """CEA reservoir name for a catalogue reservoir (India only), or None."""
    if country and country.lower() not in ("india", ""):
        return None
    from rapidfuzz import fuzz, process
    cands = names()
    if not cands:
        return None
    best = None
    for q in [res_name, *(alt_names or [])]:
        if not q:
            continue
        hit = process.extractOne(q.upper(), cands, scorer=fuzz.WRatio)
        if hit and hit[1] >= 90 and (best is None or hit[1] > best[1]):
            best = hit
    return best[0] if best else None


def series(cea_name: str) -> pd.DataFrame:
    """Daily official level and live storage for one reservoir. Adds the 'same day last year' level
    for days not otherwise covered (extends the record back one year)."""
    t = load_table()
    if t is None:
        return pd.DataFrame()
    d = t[t.name == cea_name].copy()
    d = d[(d.level_m > 0)]
    out = d[["date", "level_m", "live_storage_mcm", "frl_m", "mddl_m", "live_cap_frl_mcm"]].copy()
    ly = d[d.level_last_year_m > 0][["date", "level_last_year_m"]].copy()
    ly["date"] = ly.date - pd.DateOffset(years=1)
    ly = ly[~ly.date.isin(out.date)].rename(columns={"level_last_year_m": "level_m"})
    out = pd.concat([out, ly], ignore_index=True).sort_values("date")
    out = out.drop_duplicates("date").reset_index(drop=True)
    return clean(out)


def clean(d: pd.DataFrame) -> pd.DataFrame:
    """Remove typing/format errors in the daily reports:
    * levels outside [MDDL - 3 m, FRL + 1 m] (e.g. a value in feet in the metre column);
    * storage that disagrees with the reservoir's own level-storage relation (> 3 % of full capacity);
    * levels that jump away from the readings of the surrounding fortnight (> 1.5 m)."""
    if d.empty:
        return d
    frl, mddl = d.frl_m.median(), d.mddl_m.median()
    d = d[(d.level_m >= mddl - 3) & (d.level_m <= frl + 1)].copy()
    cap = d.live_cap_frl_mcm.median()
    st = d.dropna(subset=["live_storage_mcm"])
    if len(st) > 50 and cap and cap > 0:
        rel = st.sort_values("level_m")
        smooth = rel.live_storage_mcm.rolling(41, center=True, min_periods=5).median()
        bad = (rel.live_storage_mcm - smooth).abs() > 0.03 * cap
        d.loc[bad[bad].index, "live_storage_mcm"] = np.nan
    from .levels import consistent
    keep = consistent(d[["date", "level_m"]].assign(level_unc_m=0.0, source="CEA"), window_days=10,
                      min_tol_m=1.5).date
    return d[d.date.isin(keep)].reset_index(drop=True)
