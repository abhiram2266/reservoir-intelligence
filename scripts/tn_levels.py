"""Daily dam level + storage from the Tamil Nadu agriculture department's public page (18 dams, any date).
A date the site does not hold silently shows today's figures, so any page equal to the page without a date is dropped.
Raw pages are kept in D:/ris-tools/tn_levels; writes levels.csv there. usage: tn_levels.py get | parse"""
import datetime as dt, html, re, subprocess, sys, time
from pathlib import Path
import pandas as pd
OUT = Path("D:/ris-tools/tn_levels"); RAW = OUT / "pages"; RAW.mkdir(parents=True, exist_ok=True)
URL = "https://tnagriculture.in/ARS/home/reservoir"; STEP = 5


def fetch(u):
    r = subprocess.run(["curl", "-s", "-f", "-m", "30", u], capture_output=True)
    return r.stdout.decode("utf-8", "ignore") if r.returncode == 0 else None


def cells(t):
    c = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", t, re.S | re.I)]
    out, i = [], 0
    while i < len(c):                           # a row = a name, then 8 numbers (some blank)
        if re.search(r"[A-Za-z]{4}", c[i]) and i + 4 < len(c) and re.fullmatch(r"[\d.]+", c[i + 1] or "x"):
            out.append(c[i:i + 9]); i += 5
        else: i += 1
    return out


def get():
    d, bad, now, t0 = dt.date.today() - dt.timedelta(days=STEP), 0, None, 0
    while d >= dt.date(2010, 1, 1):
        p = RAW / f"{d}.html"
        if not p.exists():
            if now is None or time.time() - t0 > 180: now, t0 = fetch(URL), time.time()      # today's page, refreshed every 3 minutes
            t = fetch(f"{URL}/{d}")
            if t is None or now is None:
                bad += 1; print(d, "no answer", flush=True)
                if bad >= 5: print("STOP: five failures in a row", flush=True); return
                time.sleep(60); continue
            bad = 0; p.write_text("MISSING" if cells(t) == cells(now) else t, encoding="utf-8"); time.sleep(1)
        d -= dt.timedelta(days=STEP)
    print("GET DONE", flush=True)


def parse():
    num = lambda x: float(x) if re.fullmatch(r"\d+(\.\d+)?", x or "") else None  # noqa: E731
    rows = []
    for p in sorted(RAW.glob("*.html")):
        t = p.read_text(encoding="utf-8")
        if t != "MISSING":
            rows += [(p.stem, re.sub(r"[^a-z ].*", "", c[0].lower()).strip(), *[num(x) for x in c[1:5]]) for c in cells(t)]
    df = pd.DataFrame(rows, columns=["date", "dam", "full_ft", "cap_mcft", "level_ft", "storage_mcft"]); df.to_csv(OUT / "levels.csv", index=False)
    print(sum(p.read_text(encoding="utf-8") != "MISSING" for p in RAW.glob("*.html")), "pages with data;", len(df), "rows")
    print(df.groupby("dam").agg(n=("level_ft", "count"), first=("date", "min"), last=("date", "max"), full=("full_ft", "max"), cap=("cap_mcft", "max"), caps=("cap_mcft", "nunique"), lo=("level_ft", "min"), hi=("level_ft", "max")).to_string())


get() if sys.argv[1] == "get" else parse()
