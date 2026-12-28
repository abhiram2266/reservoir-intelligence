"""Official capacity-survey results: CWC "Compendium on Sedimentation of Reservoirs in India" (2024, Vol. I).

Two appendix tables are read:
* gross storage (all surveyed reservoirs): initial gross storage, loss up to the last survey;
* live storage: initial live storage, loss up to the last survey.
These are the reference answers used to score the satellite method.

PDF: https://cwc.gov.in/sites/default/files/vol-i-compendium-2024.pdf (8.5 MB), cached in data/raw/cwc/.
Parsed table: data/official/cwc_surveys.parquet.
"""
from __future__ import annotations

import re

import pandas as pd
import requests

from .config import DATA_DIR, USER_AGENT

URL = "https://cwc.gov.in/sites/default/files/vol-i-compendium-2024.pdf"
PDF = DATA_DIR / "raw" / "cwc" / "compendium-2024-vol1.pdf"
TABLE = DATA_DIR / "official" / "cwc_surveys.parquet"
GROSS_PAGES = range(54, 76)      # 0-based page indices of the full gross-storage appendix
LIVE_PAGES = range(89, 110)      # full live-storage appendix
_ROW = re.compile(r"^(\d+)\s+(.+?)\s+([\d,]+(?:\.\d+)?)\s+(\d{4})\s+(\d{4})\s+([\d,]+(?:\.\d+)?)\s+([\d,]+(?:\.\d+)?|ND)\s+"
                  r"([\d.]+|-)")
STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
          "Himachal Pradesh", "Jammu & Kashmir", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra",
          "Maharashta", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim",
          "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "Uttrakhand", "West Bengal"]


def _num(s: str) -> float | None:
    return None if s in ("ND", "-") else float(s.replace(",", ""))


def build() -> pd.DataFrame:
    from pypdf import PdfReader
    if not PDF.exists():
        PDF.parent.mkdir(parents=True, exist_ok=True)
        PDF.write_bytes(requests.get(URL, headers={"User-Agent": USER_AGENT}, timeout=120).content)
    reader = PdfReader(str(PDF))
    rows = []
    for kind, pages in (("gross", GROSS_PAGES), ("live", LIVE_PAGES)):
        for i in pages:
            for line in (reader.pages[i].extract_text() or "").splitlines():
                m = _ROW.match(line.strip())
                if not m:
                    continue
                text = m.group(2)
                state = next((s for s in sorted(STATES, key=len, reverse=True) if text.startswith(s)), "")
                rows.append({"kind": kind, "state": state, "name_river": text[len(state):].strip(),
                             "catchment_km2": _num(m.group(3)), "year_built": int(m.group(4)),
                             "year_survey": int(m.group(5)), "initial_mcm": _num(m.group(6)),
                             "loss_mcm": _num(m.group(7)), "loss_pct": _num(m.group(8))})
    df = pd.DataFrame(rows).drop_duplicates(["kind", "state", "name_river", "year_survey"])
    TABLE.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(TABLE, index=False)
    return df


def load() -> pd.DataFrame | None:
    return pd.read_parquet(TABLE) if TABLE.exists() else None


def match(res_name: str, alt_names: list[str] | None = None, admin: str | None = None) -> dict | None:
    """Gross and live survey rows for a reservoir, or None."""
    t = load()
    if t is None:
        return None
    from rapidfuzz import fuzz
    best, score = None, 0
    for q in [res_name, *(alt_names or [])]:
        if not q:
            continue
        q = q.lower().replace(" dam", "").replace(" reservoir", "").strip()
        for nr in t.name_river.unique():
            first = nr.lower().split()[0] if nr else ""
            sc = fuzz.ratio(q, first) if " " not in q else fuzz.partial_ratio(q, nr.lower())
            if sc > score:
                best, score = nr, sc
    if score < 90:
        return None
    rows = t[t.name_river == best]
    if admin and rows.state.str.len().gt(0).any():
        st = rows[rows.state.str.lower() == admin.lower()]
        rows = st if len(st) else rows
    out = {"name": best, "state": rows.state.iloc[0]}
    for kind in ("gross", "live"):
        r = rows[rows.kind == kind].sort_values("year_survey").tail(1)
        if len(r):
            out[kind] = r.iloc[0][["year_built", "year_survey", "initial_mcm", "loss_mcm", "loss_pct"]].to_dict()
    return out
