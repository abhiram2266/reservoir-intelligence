"""Daily tank gauge reports of the Chhattisgarh Water Resources Department (cgwrd.in, public): list and download.
usage: cg_reports.py list|get <folder>      Gentle: 4 connections. Safe to stop and restart."""
import json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests
B = "https://cgwrd.in"; S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (research download, public reports)"


def page(u, tries=3):
    for k in range(tries):
        try:
            r = S.get(u, timeout=40)
            if r.status_code == 200: return r
        except requests.RequestException: pass
        time.sleep(2 * (k + 1))
    return None


def listing(cat):
    """All download links of one archive category (and its sub-categories)."""
    r = page(f"{B}{cat}"); h = r.text if r else ""
    last = max([int(x) for x in re.findall(r"[?&;]start=(\d+)", h)] or [0]); out = {}
    for p in [h] + [(page(f"{B}{cat}?start={i}") or type("x", (), {"text": ""})).text for i in range(20, last + 1, 20)]:
        for i, t in re.findall(r'download=(\d+)(?::[^"&]*)?[^"]*"[^>]*>\s*([^<]*)<', p):
            if t.strip() or i not in out: out[i] = t.strip()
    return cat, out, sorted(set(re.findall(r'href="(/reservoir-data/\d+-[^"?]*)"', h)))


if __name__ == "__main__":
    D = Path(sys.argv[2]); L = D / "list.json"
    if sys.argv[1] == "list":
        cats = sorted(set(re.findall(r'href="(/reservoir-data/\d+-[^"?]*)"', page(B + "/reservoir-data").text))); done = {}
        while [c for c in cats if c not in done]:
            with ThreadPoolExecutor(4) as ex:
                for c, o, sub in ex.map(listing, [c for c in cats if c not in done]):
                    done[c] = o; cats = sorted(set(cats) | set(sub)); print(c, len(o), list(o.items())[:2], flush=True)
        L.write_text(json.dumps(done))
    else:
        (D / "pdf").mkdir(exist_ok=True); J = [(c, i) for c, o in json.loads(L.read_text()).items() for i in o]
        def one(j):
            f = D / "pdf" / f"{j[1]}.pdf"
            if f.exists(): return 1
            r = page(f"{B}{j[0]}?download={j[1]}")
            k = -1 if r is None else r.content[:200].find(b"%PDF")          # their files start with a blank line
            if k < 0: return 0
            t = f.with_suffix(".part"); t.write_bytes(r.content[k:]); t.replace(f); return 1
        with ThreadPoolExecutor(4) as ex: n = sum(ex.map(one, J))
        print("GOT", n, "of", len(J))
