"""Hand-checked links between the global dam catalogue (GDW id) and official Indian records.

Automatic name matching works for most reservoirs, but some catalogue entries are unnamed or carry a
different name from the official reports (e.g. CEA "BHIRA" is Mulshi lake, "MACHKUND" is Jalaput).
Each link here was checked against the dam's coordinates.

    cea:  reservoir name in the CEA daily hydro reports (ris.official)
    cwc:  first words of the name in the CWC sedimentation compendium (ris.surveys)
"""
from __future__ import annotations

LINKS: dict[int, dict[str, str | None]] = {
    352: {"cea": "ALMATTI", "cwc": "Almatti"},
    344: {"cea": "BALIMELA", "cwc": "Balimela"},
    1666: {"cea": "BHAKRA", "cwc": "Bhakra"},
    1883: {"cea": "BHIRA", "cwc": None},                 # Mulshi lake
    325: {"cea": "GANDHI SAGAR", "cwc": "Gandhi Sagar"},
    336: {"cea": "HIRAKUD", "cwc": "Hirakud"},
    7673: {"cea": "IDAMALAYAR", "cwc": "Idamalayar"},     # unnamed in the catalogue
    1959: {"cea": "IDUKKI", "cwc": "Idukki"},
    1961: {"cea": "PERIYAR", "cwc": None},               # Mullaperiyar; gauge in ft above a local zero (datum.json)
    6951: {"cea": "INDIRA SAGAR", "cwc": None},
    340: {"cea": "INDRAVATI", "cwc": None},
    1921: {"cea": "KALINDI SUPA", "cwc": None},
    1895: {"cea": "KOYNA", "cwc": "Koyna"},
    1885: {"cea": "MACHKUND", "cwc": "Machhkund"},        # Jalaput
    367: {"cea": "METTUR", "cwc": "Mettur"},
    351: {"cea": "NAGARJUN SAGAR", "cwc": "Nagarjuna Sagar"},
    315: {"cea": "PONG", "cwc": "Pong"},
    323: {"cea": "R.P. SAGAR", "cwc": None},
    1705: {"cea": "RAM GANGA", "cwc": "Ramganga"},
    1643: {"cea": "RANJIT SAGAR", "cwc": None},           # Thein dam
    7434: {"cea": "RENGALI", "cwc": "Rengali"},          # unnamed in the catalogue
    326: {"cea": "RIHAND", "cwc": "Rihand"},
    334: {"cea": "SARDAR SAROVAR", "cwc": "Sardar Sarovar"},
    363: {"cea": "SHARAVATHY", "cwc": None},              # Linganamakki
    355: {"cea": "SRISAILAM", "cwc": "Srisailam"},
    1687: {"cea": "TEHRI", "cwc": "Tehri"},
    337: {"cea": "UKAI", "cwc": "Ukai"},
    1880: {"cea": "UPPER KOLAB", "cwc": "Upper Kolab"},
}


# CWC weekly bulletin names (ris.cwcweekly) where automatic matching fails: a different name, or the
# bulletin files the dam under another state. Checked against the dam's coordinates.
CWC_WEEKLY: dict[int, str | None] = {
    1952: "LOWER BHAWANI",        # Bhavanisagar dam on the Bhavani
    1914: "GHATAPRABHA",          # Hidkal dam
    1922: "SALAULIM DAM",
    341: "SRIRAMSAGAR",           # the next 13: checked against satellite levels in scripts/cwc_links_check.py
    1956: "PARAMBIKULAM",         # Kerala dam listed under Tamil Nadu
    39584: "LOWER MANAR",
    1798: "MAITHON",              # on the Jharkhand / West Bengal border
    345: "BHIMA",                 # Ujani
    339: "JAYAKWADI",
    7666: "KANDALERU",
    1816: "KANGSABATI",
    1852: "MAHANADI",             # Ravishankar Sagar
    1838: "PENCH",                # Totladoh
    1822: "SANJAY SAROVAR",       # Bhimgarh / Upper Wainganga
    1846: "UPPER TAPI",           # Hatnur
    1666: "GOBIND SAGAR",         # Bhakra
    1802: "MAHI BAJAJ SAGAR",
    7277: "ATAL SAGAR",           # Madikheda dam
    1790: "MAYURAKSHI",           # Massanjore dam
    7623: "SABARMATI",            # Dharoi dam on the Sabarmati
    1780: "RAJGHAT DAM",          # on the UP / MP border; listed under MP
    1806: "GETALSUD",             # Rukka
}


def gdw_of(res_id: str) -> int | None:
    if res_id and res_id.startswith("gdw-"):
        try:
            return int(res_id.split("-", 1)[1])
        except ValueError:
            return None
    return None


def get(res_id: str) -> dict | None:
    g = gdw_of(res_id)
    return LINKS.get(g) if g is not None else None
