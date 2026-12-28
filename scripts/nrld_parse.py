"""Parse India's National Register of Specified Dams 2025 (NRSD-2025, successor of
the National Register of Large Dams, NRLD) into data/official/nrld.parquet.

Source: https://cwc.gov.in/sites/default/files/NRSD_2025.pdf  (CWC / NDSA)
saved as data/raw/nrld/nrsd_2025.pdf.

The PDF stores every printed two-page spread twice, each copy shifted so only one
half is visible inside the page box.  We keep only characters inside the visible
box, find the 17 table columns from the vertical ruling lines and the rows from
the horizontal ruling lines (fallback: midpoints between serial numbers).

Run:  .venv/Scripts/python.exe scripts/nrld_parse.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
import pdfplumber

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "data/raw/nrld/nrsd_2025.pdf"
OUT = ROOT / "data/official/nrld.parquet"

FIRST_PAGE, LAST_PAGE = 67, 602  # 0-based pdf page indices of the state-wise list
STATES = [
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar",
    "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jammu and Kashmir",
    "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Madhya Pradesh", "Maharashtra", "Manipur",
    "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim",
    "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
]
COLS = ["sl_no", "nrld_id", "name", "sdso", "owner", "latlon", "year_raw", "basin", "river",
        "district", "dam_type_raw", "height_raw", "length_raw", "gross_raw", "live_raw",
        "spillway_raw", "purpose"]
VISIBLE = (-9, 9, 845.2, 622.27)


def cluster(vals, tol=3.0):
    out = []
    for v in sorted(vals):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(c) / len(c) for c in out]


def cell_text(chars):
    """Rebuild text from chars: group into lines, insert spaces at gaps, join
    hyphen-wrapped lines without a space."""
    if not chars:
        return ""
    chars = sorted(chars, key=lambda c: (round(c["top"]), c["x0"]))
    lines: list[list[dict]] = []
    for c in sorted(chars, key=lambda c: c["top"]):
        for ln in lines:
            if abs(ln[0]["top"] - c["top"]) < 2.5:
                ln.append(c)
                break
        else:
            lines.append([c])
    texts = []
    for ln in sorted(lines, key=lambda l: l[0]["top"]):
        ln.sort(key=lambda c: c["x0"])
        s, prev = "", None
        for c in ln:
            if prev is not None and c["x0"] - prev["x1"] > 0.22 * c["size"]:
                s += " "
            s += c["text"]
            prev = c
        texts.append(re.sub(r"\s+", " ", s).strip())
    out = ""
    for t in texts:
        if not t:
            continue
        if out.endswith("-") and not out.endswith(" -"):
            out = out + t
        elif out:
            out = out + " " + t
        else:
            out = t
    return out.strip()


def parse_page(pg, state):
    vis = pg.within_bbox(VISIBLE)
    chars = [c for c in vis.chars if c["text"].strip()]
    # header: the "(1)".."(17)" labels
    words = vis.extract_words()
    lab = {}
    for w in words:
        m = re.fullmatch(r"\((\d{1,2})\)", w["text"])
        if m:
            lab.setdefault(int(m.group(1)), w)
    if 1 not in lab or 17 not in lab:
        return []
    head_bottom = max(w["bottom"] for w in lab.values()) + 1
    edges = [e for e in pg.edges if e["x0"] > VISIBLE[0] - 1 and e["x1"] < VISIBLE[2] + 1]
    vx = cluster([e["x0"] for e in edges if e["orientation"] == "v" and e["height"] > 40
                  and e["bottom"] > head_bottom and 20 < e["x0"] < 830])
    if len(vx) != 18:
        # fallback: midpoints between header labels
        xs = [(lab[k]["x0"] + lab[k]["x1"]) / 2 for k in sorted(lab)]
        if len(xs) != 17:
            print(f"page {pg.page_number}: cannot find columns", file=sys.stderr)
            return []
        vx = [xs[0] - 20] + [(a + b) / 2 for a, b in zip(xs, xs[1:])] + [xs[-1] + 25]
    hy = cluster([e["top"] for e in edges if e["orientation"] == "h" and e["width"] > 200
                  and e["top"] > head_bottom - 3])
    body = [c for c in chars if c["top"] > head_bottom and c["x0"] >= vx[0] - 2]
    # footer: drop the page-number line
    body = [c for c in body if c["top"] < 585]

    def col_of(c):
        xc = (c["x0"] + c["x1"]) / 2
        for i in range(17):
            if vx[i] <= xc < vx[i + 1]:
                return i
        return None

    for c in body:
        c["_col"] = col_of(c)
    # anchors: integers in column 0
    col0 = [c for c in body if c["_col"] == 0]
    anchors = []
    for ln in cluster([c["top"] for c in col0], tol=2):
        txt = "".join(c["text"] for c in sorted(col0, key=lambda c: c["x0"]) if abs(c["top"] - ln) <= 2)
        if re.fullmatch(r"\d+", txt):
            ys = [c for c in col0 if abs(c["top"] - ln) <= 2]
            anchors.append((int(txt), (min(c["top"] for c in ys) + max(c["bottom"] for c in ys)) / 2))
    rows = []
    for k, (sl, cy) in enumerate(anchors):
        prev_cy = anchors[k - 1][1] if k else head_bottom
        next_cy = anchors[k + 1][1] if k + 1 < len(anchors) else 590
        sa = [y for y in hy if prev_cy < y < cy]
        sb = [y for y in hy if cy < y < next_cy]
        top = max(sa) if sa else (prev_cy + cy) / 2 if k else head_bottom
        bot = min(sb) if sb else (cy + next_cy) / 2 if k + 1 < len(anchors) else 590
        rec = {"state": state, "pdf_page": pg.page_number}
        for i, name in enumerate(COLS):
            cc = [c for c in body if c["_col"] == i and top <= (c["top"] + c["bottom"]) / 2 < bot]
            rec[name] = cell_text(cc)
        rec["sl_no"] = sl
        rows.append(rec)
    return rows


def main():
    pdf = pdfplumber.open(PDF)
    rows, state = [], None
    for i in range(FIRST_PAGE, LAST_PAGE + 1):
        pg = pdf.pages[i]
        first = ((pg.within_bbox(VISIBLE).extract_text() or "").strip().split("\n") or [""])[0]
        cands = [s for s in STATES if s.lower() in first.lower()]
        if cands:
            state = state if state in cands else cands[0]
        rows += parse_page(pg, state)
    df = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT.with_name("nrld_raw_cells.parquet"), index=False)
    print(len(df), "rows")


if __name__ == "__main__":
    main()
