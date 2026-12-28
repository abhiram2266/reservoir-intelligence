"""Gap 1 truth table from the CWC Compendium on Sedimentation of Reservoirs in India (2024, Vol. I), with the
survey METHOD tagged (only hydrographic = sonar surveys count as truth for the paper):

  Appendix I   (pdf pages 55-76): all 548 reservoirs: gross loss and % loss of gross, LIVE and DEAD storage
  Appendix II  (77-89): the 439 workable HYDROGRAPHIC surveys (gross)
  Appendix III (90-92): the 71 workable SRS (satellite remote sensing) surveys (live)
  Appendix IV  (93-110): the 330 workable HYDROGRAPHIC surveys (live: initial live storage, loss)

Output data/benchmark/gap1_truth.csv, one row per reservoir-survey:
  method (hydrographic / SRS / unknown), gross0, gross_loss, live0, live_loss, dead0 = gross0 - live0,
  dead_loss = gross_loss - live_loss, and the compendium's own % losses (gross, live, dead) for a cross-check.

    python -I scripts/gap1/truth.py <compendium.pdf> <out.csv>
"""
import re
import sys

import pandas as pd
from pypdf import PdfReader

STATES = ["Andhra Pradesh", "Arunanchal Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
          "Haryana", "Himachal Pradesh", "Jammu & Kashmir", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
          "Maharashtra", "Maharashta", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan",
          "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "Uttrakhand", "West Bengal"]
NUM = r"(-?[\d,]+(?:\.\d+)?|ND|-)"
HEAD = r"^(\d+)\s+(.+?)\s+([\d,]+(?:\.\d+)?)\s+(\d{4})\s+(\d{4})\s+"
APP1 = re.compile(HEAD + r"\s+".join([NUM] * 7) + r"\s*$")
APP2 = re.compile(HEAD + r"\s+".join([NUM] * 4) + r"\s*$")
LIVE3 = re.compile(HEAD + r"\s+".join([NUM] * 3) + r"\s*$")      # Appendix III: live0, loss, %
LIVE4 = re.compile(HEAD + r"\s+".join([NUM] * 4) + r"\s*$")      # Appendix IV: live0, loss, %, rate
START = re.compile(r"^\d+\s+[A-Z]")


def num(s):
    return None if s in ("ND", "-") else float(s.replace(",", ""))


def split_state(text):
    st = next((s for s in sorted(STATES, key=len, reverse=True) if text.startswith(s)), "")
    return st, text[len(st):].strip()


def rows(reader, pages, rx):
    """Table rows; a row wrapped over several text lines (long names) is joined back before matching."""
    out = []
    for i in pages:
        buf = ""
        for line in (reader.pages[i].extract_text() or "").splitlines() + [""]:
            line = line.strip()
            if START.match(line) or not line:
                buf = line
            elif buf:
                buf = f"{buf} {line}"
            m = rx.match(buf) if buf else None
            if m:
                st, nr = split_state(m.group(2))
                out.append((st, nr, int(m.group(4)), int(m.group(5)), [num(g) for g in m.groups()[5:]], num(m.group(3))))
                buf = ""
    return out


def key(st, nr, yb, ys):
    return (st.lower()[:6], re.sub(r"\W", "", nr.lower())[:18], yb, ys)


def main(pdf, out):
    r = PdfReader(pdf)
    a1 = rows(r, range(54, 76), APP1)
    hydro_gross = {key(*x[:4]) for x in rows(r, range(76, 89), APP2)}
    srs_live = {key(*x[:4]): x for x in rows(r, range(89, 92), LIVE3)}
    hyd_live = {key(*x[:4]): x for x in rows(r, range(92, 110), LIVE4)}
    recs = []
    for st, nr, yb, ys, v, cat in a1:
        k = key(st, nr, yb, ys)
        g0, gl, gpct, lpct, dpct, _, _ = v
        live = hyd_live.get(k) or srs_live.get(k)
        method = ("hydrographic" if k in hydro_gross or k in hyd_live else "SRS" if k in srs_live else "unknown")
        rec = {"state": st, "name_river": nr, "catchment_km2": cat, "year_built": yb, "year_survey": ys,
               "method": method, "gross0": g0, "gross_loss": gl, "gross_pct": gpct, "live_pct": lpct, "dead_pct": dpct}
        if live:
            l0, ll = live[4][0], live[4][1]
            rec.update(live0=l0, live_loss=ll)
            if g0 and l0 and g0 > l0 and gl is not None and ll is not None:
                rec.update(dead0=g0 - l0, dead_loss=gl - ll)
        recs.append(rec)
    d = pd.DataFrame(recs)
    d.to_csv(out, index=False)
    print("appendix rows: I", len(a1), "II", len(hydro_gross), "III", len(srs_live), "IV", len(hyd_live))
    print(len(d), "rows; method:", d.method.value_counts().to_dict())
    for c in ("dead0", "dead_loss", "live0", "live_loss"):
        if c not in d:
            d[c] = None
    h = d[(d.method == "hydrographic") & d.dead0.notna() & (d.year_survey > d.year_built)]
    print("hydrographic with gross+live (dead truth):", len(h))
    if len(h):
        ok = h[h.gross_loss > 0]
        print("  median share of silt in dead zone:", round((ok.dead_loss / ok.gross_loss).median(), 2),
              "| median % of dead zone lost:", round((100 * h.dead_loss / h.dead0).median(), 1))
        chk = h.dropna(subset=["dead_pct"])
        print("  cross-check vs compendium dead %: median |diff|",
              round((100 * chk.dead_loss / chk.dead0 - chk.dead_pct).abs().median(), 2), "points, n", len(chk))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
