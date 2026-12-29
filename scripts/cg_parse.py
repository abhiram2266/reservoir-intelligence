"""Read the Chhattisgarh daily reports into one table: date, dam, full level, live capacity at full level, level, live storage.
usage: cg_parse.py <folder>   -> <folder>/levels.csv"""
import json, re, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import pandas as pd
import logging; logging.disable(logging.WARNING)
N = r"(-?\d+\.\d+|\d+)"
ROW = re.compile(rf"^\s*\d+\s+(.+?)\s+(\d{{2,3}}\.\d{{1,3}})\s+{N}\s+(\d{{1,2}}[./-]\d{{1,2}}[./-]\d{{2,4}})\s+(\d{{2,3}}\.\d+)\s+{N}(?:\s+{N})?")


def one(f):
    """Rows of one report; kept in <folder>/rows/ so that a restart reads each report only once."""
    c = Path(f).parents[1] / "rows" / (Path(f).stem + ".json")
    if not c.exists(): c.write_text(json.dumps(read(f)))
    return json.loads(c.read_text())


def read(f):
    import pdfplumber
    out = []
    try:
        with pdfplumber.open(f) as d:
            for p in d.pages:
                p = p.dedupe_chars(tolerance=1.5)          # bold text is printed several times over itself
                for ln in (p.extract_text() or "").splitlines():
                    m = ROW.match(ln)
                    if m: out.append((Path(f).stem, m[1], float(m[2]), float(m[3]), m[4].replace("-", ".").replace("/", "."), float(m[5]), float(m[6]), float(m[7]) if m[7] else None))
    except Exception: return [(Path(f).stem, "ERROR", None, None, None, None, None, None)]
    return out


if __name__ == "__main__":
    D = Path(sys.argv[1]); (D / "rows").mkdir(exist_ok=True); fs = sorted(str(f) for f in (D / "pdf").glob("*.pdf"))[::int(sys.argv[2]) if len(sys.argv) > 2 else 1]
    with ProcessPoolExecutor(8) as ex: R = [r for o in ex.map(one, fs, chunksize=2) for r in o]
    t = pd.DataFrame(R, columns="report text full live_full date level live pct".split()); print(len(fs), "reports", (t.text == "ERROR").sum(), "unreadable", t.report.nunique(), "with rows")
    t = t[t.text != "ERROR"]; t["date"] = pd.to_datetime(t.date, dayfirst=True, errors="coerce", format="mixed"); t.to_csv(D / "levels.csv", index=False)
    t["dam"] = t.text.str.split().str[:1].str.join(" "); print(t.groupby("dam").agg(n=("date", "nunique"), first=("date", "min"), last=("date", "max"), full=("full", "median"), live=("live_full", "median"), lo=("level", "min"), hi=("level", "max")).query("n>5").to_string())
