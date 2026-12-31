"""CWC weekly reservoir bulletins: measured water levels of ~90-160 important Indian reservoirs.

The Central Water Commission publishes a weekly "Live storage status of reservoirs" PDF (cwc.gov.in,
archive from April 2015). Its reservoir-wise table gives, per reservoir: full reservoir level (FRL, m),
current reservoir level (m), live capacity at FRL and current live storage (BCM), and the date of the
reading. These are gauge readings at the dam, so they are a real measured level series (weekly).

PDFs are kept in data/raw/cwc_weekly/ (not committed); the parsed table is data/official/cwc_weekly.parquet
(small, safe to commit).
"""
from __future__ import annotations

import io
import re
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from .config import DATA_DIR, USER_AGENT

SITE = "https://cwc.gov.in"
# Since May 2025 the bulletins are on CWC's Reservoir Storage Monitoring System, as
# /admin/storage/bulletins/bulletin-DD-MM-YYYY-NN.pdf (NN a slowly rising number). The site has no public
# list of files, so each week's file is found by trying a small range of NN after the last one found.
RSMS = "https://rsms.cwc.gov.in/admin/storage/bulletins/bulletin-{d:%d-%m-%Y}-{n}.pdf"
RSMS_START = "2025-05-15"
LISTS = ["/en/reservoir-level-storage-bulletin", "/en/reservoirs-storage-bulletin"]
RAW = DATA_DIR / "raw" / "cwc_weekly"
TABLE = DATA_DIR / "official" / "cwc_weekly.parquet"
SOURCE = "CWC weekly bulletin"

NUM = r"(-?\d+\.\d+|-?\d+)"
# serial, NAME (upper case, may wrap), FRL, current level, live cap, live storage, [date]
ROW = re.compile(r"(?<![\d.])(\d{1,3})\s+([A-Z][A-Z0-9 .()&'/-]{1,60}?)\s+" + NUM + r"\s+" + NUM + r"\s+" + NUM + r"\s+"
                 + NUM + r"(?:\s+(\d{2}[./-]\d{2}[./-]\d{4}))?")
DATE = re.compile(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})")


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def _date(text: str):
    m = DATE.search(text or "")
    if not m:
        return None
    d, mo, y = map(int, m.groups())
    try:
        return datetime(y, mo, d).date()
    except ValueError:
        return None


def list_bulletins(s: requests.Session | None = None, max_pages: int = 40) -> list[str]:
    """All bulletin PDF URLs in the CWC archive listings."""
    s = s or _session()
    urls: list[str] = []
    for path in LISTS:
        for p in range(max_pages):
            r = s.get(SITE + path, params={"page": p}, timeout=90)
            found = [u for u in re.findall(r'href="([^"]+\.pdf)"', r.text) if "/sites/default/files/" in u
                     and "address" not in u.lower()]
            new = [u for u in found if u not in urls]
            urls += new
            if not found:
                break
            time.sleep(0.5)
    return [u if u.startswith("http") else SITE + u for u in urls]


def rsms_bulletins(log=print, s: requests.Session | None = None) -> list[str]:
    """Bulletin URLs on rsms.cwc.gov.in, found week by week (cached in _rsms.json; only new weeks are probed).
    One small HEAD request at a time, a short pause between them."""
    import json
    from datetime import date, timedelta
    s = s or _session()
    cache = RAW / "_rsms.json"
    known = json.loads(cache.read_text()) if cache.exists() else {"urls": [], "last_n": 0, "next_day": RSMS_START}
    day = date.fromisoformat(known["next_day"])
    last = int(known["last_n"])
    today = date.today()
    while day <= today:
        found = None
        for d in [day + timedelta(k) for k in (0, -1, 1, -2, 2)]:          # Thursday, else a day either side
            for n in range(max(0, last - 3), last + (60 if last == 0 else 15)):
                try:
                    r = s.head(RSMS.format(d=d, n=n), timeout=30)
                except requests.RequestException:
                    time.sleep(3)
                    continue
                time.sleep(0.15)
                if r.status_code == 200:
                    found = (RSMS.format(d=d, n=n), n)
                    break
            if found:
                break
        if found:
            known["urls"].append(found[0]); last = found[1]
            log(f"found {found[0].rsplit('/', 1)[-1]}")
        day += timedelta(7)
        if found or day - timedelta(7) < today - timedelta(14):   # recent weeks not found yet: look again next time
            known.update(last_n=last, next_day=str(day))
        RAW.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(known))
    return known["urls"]


def download(log=print, workers: int = 4, max_list_age_s: float = 7 * 86400) -> int:
    """Fetch every bulletin not yet on disk (a few at a time). Returns the number of new files."""
    import json
    from concurrent.futures import ThreadPoolExecutor
    RAW.mkdir(parents=True, exist_ok=True)
    listing = RAW / "_list.json"
    if listing.exists() and time.time() - listing.stat().st_mtime < max_list_age_s:
        urls = json.loads(listing.read_text())
    else:
        urls = list_bulletins()
        listing.write_text(json.dumps(urls))
    urls = urls + [u for u in rsms_bulletins(log) if u not in urls]
    todo = []
    for u in urls:
        f = RAW / re.sub(r"[^\w.-]", "_", u.split("/")[-1])
        if not (f.exists() and f.stat().st_size > 10_000):
            todo.append((u, f))
    log(f"{len(urls)} bulletins listed, {len(todo)} to fetch")

    def get(job) -> int:
        u, f = job
        s = _session()
        for attempt in range(3):
            try:
                r = s.get(u.replace("http://", "https://"), timeout=300)
                if r.status_code == 200 and r.content[:4] == b"%PDF":
                    f.write_bytes(r.content)
                    log(f"got {f.name} ({len(r.content) // 1024} kB)")
                    return 1
                log(f"skip {u}: HTTP {r.status_code}")
                return 0
            except requests.RequestException as e:
                log(f"retry {u}: {e}")
                time.sleep(5 * (attempt + 1))
        return 0

    with ThreadPoolExecutor(workers) as ex:
        return sum(ex.map(get, todo))


def _clean_name(name: str) -> str | None:
    """Bulletin name without the state / serial prefix ("TAMIL NADU 86 "), the river ("/KRISHNA R") and the
    alternative name in brackets. None for a row whose name swallowed numbers (a broken table line)."""
    name = re.sub(r"\s+", " ", name).strip(" .-")
    name = re.sub(r"^(?:YEARS AVERAGE )?.*?\b\d{1,3} (?=[A-Z])", "", name)    # state + serial
    name = re.sub(r"\s*/.*$", "", name)                                         # /river
    name = re.sub(r"\s*\(.*$", "", name).strip(" .-")                           # (other name), (state)
    if not name or re.search(r"\d", name):
        return None
    return name


def _canonical(t: pd.DataFrame) -> pd.DataFrame:
    """Merge spellings of one reservoir ("KRISHNARAJA SAGRA" / "KRISHNARAJA SAGARA"): names that are close
    and share the full reservoir level (within 0.5 m) take the most frequent spelling."""
    from rapidfuzz import fuzz
    g = t.groupby("name").agg(rows=("date", "size"), frl=("frl_m", "median")).sort_values("rows", ascending=False)
    keep: list[tuple[str, float]] = []
    alias: dict[str, str] = {}
    for name, r in g.iterrows():
        key = re.sub(r"[^A-Z]", "", name)
        to = next((k for k, f in keep if abs(f - r.frl) <= 0.5 and
                   (fuzz.ratio(key, re.sub(r"[^A-Z]", "", k)) >= 85 or
                    re.sub(r"[^A-Z]", "", k).startswith(key) or key.startswith(re.sub(r"[^A-Z]", "", k)))), None)
        if to is None:
            keep.append((name, float(r.frl)))
            to = name
        alias[name] = to
    return t.assign(name=t.name.map(alias))


def parse_pdf(content: bytes, fallback_day=None) -> pd.DataFrame:
    """Reservoir rows of one bulletin: name, state, date, frl_m, level_m, live_cap_bcm, live_bcm."""
    import pypdf
    rd = pypdf.PdfReader(io.BytesIO(content))
    rows, state = [], None
    for page in rd.pages:
        t = page.extract_text() or ""
        if "FRL" not in t.upper() or "LEVEL" not in t.upper():
            continue
        flat = re.sub(r"\s+", " ", t)
        pos = 0
        for m in ROW.finditer(flat):
            gap = flat[pos:m.start()]
            st = re.findall(r"([A-Z][a-z]+(?: (?:&|and|[A-Z][a-z]+))*)\s*$", gap.strip())
            if st and st[0] not in ("Region",):
                state = re.sub(r"^\w+ Region ", "", st[0]).replace("Gujrat", "Gujarat").replace("Chattisgarh", "Chhattisgarh")
            pos = m.end()
            _, name, frl, lvl, cap, live, dt = m.groups()
            try:
                frl, lvl, cap, live = float(frl), float(lvl), float(cap), float(live)
            except ValueError:
                continue
            if not (1 < frl < 3000 and 0 < lvl < 3000) or abs(frl - lvl) > 150 or cap > 50:
                continue
            day = _date(dt) if dt else fallback_day
            if day is None:
                continue
            name = _clean_name(name)
            if name is None:
                continue
            rows.append({"name": name, "state": state, "date": pd.Timestamp(day), "frl_m": frl,
                         "level_m": lvl, "live_cap_bcm": cap, "live_bcm": live})
    return pd.DataFrame(rows)


def _bulletin_day(content: bytes, fname: str):
    import pypdf
    try:
        t = pypdf.PdfReader(io.BytesIO(content)).pages[0].extract_text() or ""
    except Exception:  # noqa: BLE001
        t = ""
    m = re.search(r"as on\s*:?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})", t, re.I)
    return _date(m.group(1)) if m else _date(fname)


def build_table(log=print) -> pd.DataFrame:
    frames = []
    for f in sorted(RAW.glob("*.pdf")):
        try:
            content = f.read_bytes()
            d = parse_pdf(content, _bulletin_day(content, f.name))
            d["bulletin"] = f.name
            frames.append(d)
        except Exception as e:  # noqa: BLE001
            log(f"parse failed {f.name}: {e}")
    t = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if len(t):
        t = _canonical(t)
        t = t.sort_values(["name", "date"]).drop_duplicates(["name", "date"], keep="last")
        # a reading that sits far from the reservoir's own typical range is a parse slip, not a level
        med = t.groupby("name").frl_m.transform("median")
        # ...except a mistyped FRL in the bulletin itself (Bisalpur's FRL printed as 352.81 m from late 2025):
        # when the live capacity matches the reservoir's usual figure, the row is the right one; keep its
        # reading and use the usual FRL.
        cap = t.groupby("name").live_cap_bcm.transform("median")
        same_row = ((t.live_cap_bcm - cap).abs() <= 0.02 * cap) & (cap > 0)
        t = t[((t.frl_m - med).abs() < 1.0) | same_row].copy()
        t["frl_m"] = np.where((t.frl_m - med.loc[t.index]).abs() < 1.0, t.frl_m, med.loc[t.index])
        t = t[(t.level_m <= t.frl_m + 5) & (t.level_m >= t.frl_m - 150)]
        t = t[t.live_cap_bcm < 15]      # basin / state total rows (no single Indian reservoir holds 15 BCM)
        TABLE.parent.mkdir(parents=True, exist_ok=True)
        t.reset_index(drop=True).to_parquet(TABLE, index=False)
    return t


def load_table() -> pd.DataFrame | None:
    return pd.read_parquet(TABLE) if TABLE.exists() else None


def names() -> list[str]:
    t = load_table()
    return sorted(t.name.unique()) if t is not None else []


FOOT = 0.3048


def undo_feet(d: pd.DataFrame) -> pd.DataFrame:
    """Some bulletins turn a level that is already in metres from "feet" into metres once more (Omkareshwar and Jirgo from May 2026:
    59.494 m printed for 195.19 m). Undone only where the printed level lies below everything else the dam has shown by more than
    5 m and dividing by 0.3048 puts it back inside the dam's own range."""
    if len(d) < 10 or d.frl_m.isna().all():
        return d
    full, x = float(d.frl_m.median()), d.level_m / FOOT
    odd = (d.level_m < .33 * full) & (x <= full + .5)
    rest = d.level_m[~odd]
    if not odd.any() or len(rest) < 10:
        return d
    low = float(rest.min())
    fix = odd & (d.level_m < low - 5) & (x >= low - 1)
    return d.assign(level_m=d.level_m.where(~fix, x.round(2)))


def series(name: str) -> pd.DataFrame:
    t = load_table()
    if t is None:
        return pd.DataFrame()
    return undo_feet(t[t.name == name][["date", "level_m", "frl_m", "live_bcm", "live_cap_bcm"]].sort_values("date")
                     .reset_index(drop=True))


def _norm(s: str) -> str:
    s = re.sub(r"\(.*?\)", " ", s or "").upper()
    s = re.sub(r"\b(DAM|RESERVOIR|LAKE|PROJECT|BARRAGE|HEP|SAGARA?|TANK)\b", " ", s)
    return re.sub(r"[^A-Z]", "", s)


def match(res) -> str | None:
    """CWC bulletin name for a catalogue reservoir: a hand-checked link (ris.links 'cwcw') first, else a
    close name match in the same state. None when the reservoir is not in the bulletins."""
    from . import links
    g = links.gdw_of(res.id)
    if g in links.CWC_WEEKLY:
        return links.CWC_WEEKLY[g]
    t = load_table()
    if t is None or (res.country or "India").lower() not in ("india", ""):
        return None
    from rapidfuzz import fuzz
    a = res.attrs or {}
    state = (a.get("admin_unit") or a.get("state") or "").lower()
    qs = {_norm(q) for q in [res.name, a.get("alt_name"), a.get("dam_name")] if q for q in str(q).split(";")}
    qs.discard("")
    best = None
    for name, st in t.groupby("name").state.agg(lambda s: s.dropna().mode().iloc[0] if s.notna().any() else "").items():
        if state and st and st.lower()[:5] != state[:5]:
            continue
        n = _norm(name)
        for q in qs:
            sc = 100 if q == n else fuzz.ratio(q, n)
            if sc >= 90 and (best is None or sc > best[1]):
                best = (name, sc)
    return best[0] if best else None


def refresh(log=lambda m: None) -> dict:
    """Look for bulletins published since the last look (CWC posts one every Thursday); when there are new
    ones, rebuild the table and refresh each analysed reservoir's CWC level record."""
    from . import store
    new = download(log, workers=2, max_list_age_s=86400)
    if not new and TABLE.exists():
        t = load_table()
        return {"new_bulletins": 0, "latest": str(t.date.max().date()) if len(t) else None}
    t = build_table(log)
    n = 0
    for d in sorted(store.RESULTS_DIR.glob("gdw-*")):
        src = ((store.read_json(d.name, "levels_info") or {}).get("sources") or {}).get(SOURCE) or {}
        if src.get("status") == "ok" and src.get("name"):
            cw = series(src["name"])
            if len(cw):
                store.write_df(d.name, "cwc_weekly", cw)
                n += 1
    return {"new_bulletins": new, "latest": str(t.date.max().date()) if len(t) else None, "reservoirs": n}
