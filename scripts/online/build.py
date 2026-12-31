"""Build the online saved copy of the app (static files, no server) for Vercel. Nothing is downloaded.
usage: build.py <out folder> [--only gdw-1,gdw-2]      then: npx vercel deploy --prod <out folder>
Every answer is the app's own (server/api.py), only packed: pictures as WebP, coordinates to about 1 m, 3D heights to 1/2 m."""
import base64, gzip, io, json, os, re, shutil, sys, time, warnings; warnings.filterwarnings("ignore")
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
os.environ.update(RIS_LIVE="0", RIS_MONITOR="0")
ROOT = Path(__file__).resolve().parents[2]; HERE = Path(__file__).parent; sys.path.insert(0, str(ROOT))
PRIVATE = re.compile(r"[A-Za-z]:(?:\\\\|\\|/)+Users(?:\\\\|\\|/)+[^\"'<>\s,;)]*")
LEAK = re.compile(rb"abhik|salman|@gmail|[A-Za-z]:[\\/]+Users", re.I)


def call(fn, q=None, **path):
    r = fn(NS(path_params=path, query_params=q or {}))
    j = json.loads(r.body)
    return j


def tidy(o, rec=None):
    """Coordinates to 5 decimals, plain readings to `rec` decimals."""
    if isinstance(o, dict):
        return {k: (coords(v) if k == "coordinates" else tidy(v, rec)) for k, v in o.items()}
    if isinstance(o, list): return [tidy(v, rec) for v in o]
    return round(o, rec) if rec is not None and isinstance(o, float) else o


def coords(v): return [coords(x) for x in v] if isinstance(v, list) else round(v, 5)


def webp(src, px, q=60):
    from PIL import Image
    im = Image.open(io.BytesIO(src) if isinstance(src, bytes) else src); im.thumbnail((px, px), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, "WEBP", quality=q, method=6, alpha_quality=60); return b.getvalue()


def shrink(ov, px, q=55):
    if ov and str(ov.get("url", "")).startswith("data:"):
        ov["url"] = "data:image/webp;base64," + base64.b64encode(webp(base64.b64decode(ov["url"].split(",", 1)[1]), px, q)).decode()
    return ov


def coarse(page):
    """3D pages hold heights as base64 float32; round them (1/2 m heights, 1/16 m thin layers) so they pack well."""
    import numpy as np

    def one(m):
        raw = base64.b64decode(m[1])
        if len(raw) % 4: return m[0]
        a = np.frombuffer(raw, "<f4"); f = a[np.isfinite(a)]
        if not len(f) or np.abs(f).max() > 9000 or (np.abs(f[f != 0]).min() if (f != 0).any() else 1) < 1e-20: return m[0]
        s = 2 if np.percentile(np.abs(f), 90) > 20 else 16
        return '"' + base64.b64encode((np.round(a * s) / s).astype("<f4").tobytes()).decode() + '"'
    return re.sub(r'"([A-Za-z0-9+/]{2000,}={0,2})"', one, page)


def pack_shapes(o):
    """Outlines as whole-number steps of 0.00001 degree: a third of the size. shim.js turns them back."""
    if isinstance(o, dict):
        if "coordinates" in o and o.get("type") in ("Polygon", "MultiPolygon", "LineString", "MultiLineString"): return {**o, "coordinates": {"~": steps(o["coordinates"])}}
        return {k: pack_shapes(v) for k, v in o.items()}
    return [pack_shapes(v) for v in o] if isinstance(o, list) else o


def steps(c):
    if not c or not isinstance(c[0][0], (int, float)): return [steps(x) for x in c]
    out, px, py = [], 0, 0
    for q in c:
        x, y = round(q[0] * 1e5), round(q[1] * 1e5); out += [x - px, y - py]; px, py = x, y
    return out


def dots(laser):
    """Laser points as bare columns; shim.js makes the map points again."""
    if laser.get("geojson"):
        F = laser.pop("geojson")["features"]; days = sorted({f["properties"]["d"] for f in F})
        laser["dots"] = {"x": [round(f["geometry"]["coordinates"][0] * 1e5) for f in F], "y": [round(f["geometry"]["coordinates"][1] * 1e5) for f in F],
                         "h": [f["properties"]["h"] for f in F], "d": [days.index(f["properties"]["d"]) for f in F], "days": days}
        for k in "xy": laser["dots"][k] = [a - b for a, b in zip(laser["dots"][k], [0] + laser["dots"][k])]
    return laser


def look_back(rid, now, months):
    """The change since about `months` earlier, from the saved shoreline nearest that day (within the app's own limit)."""
    from datetime import date as D
    import pandas as pd
    from ris import monitor, store
    target = (pd.Timestamp(now["date"]) - pd.DateOffset(months=months)).date(); best = None
    for f in store.folder(rid).glob("outline_*_*.json"):
        d = f.stem.split("_")[1]; gap = abs((D.fromisoformat(d) - target).days)
        if d < now["date"] and gap <= monitor.BACK_WINDOW_DAYS and (best is None or gap < best[0]): best = (gap, f.stem)
    old = store.read_json(rid, best[1]) if best else None
    return {"available": True, "months": months, "target_date": str(target), **monitor.compare(old, now), "from_geojson": old["geojson"]} if old and old.get("geojson") else None


def lighter(o):
    """Shorelines drawn from 10 m pixels: drop corners that move the line by less than about 1/1500 of the lake's width (at least 8 m)."""
    from shapely.geometry import mapping, shape
    if isinstance(o, dict):
        if o.get("type") in ("Polygon", "MultiPolygon") and len(str(o["coordinates"])) > 20000:
            g = shape(o); b = g.bounds; tol = max(8e-5, max(b[2] - b[0], b[3] - b[1]) / 1500)
            s = g.simplify(tol)
            if s.geom_type == "MultiPolygon":
                from shapely.geometry import MultiPolygon
                big = [q for q in s.geoms if q.area > (2 * tol) ** 2]; s = MultiPolygon(big) if big else s
            return json.loads(json.dumps(mapping(s)))
        return {k: lighter(v) for k, v in o.items()}
    return [lighter(v) for v in o] if isinstance(o, list) and o and isinstance(o[0], (dict, list)) else o


def slim(page):
    """The survey-style sheet: pictures as WebP, and drawn lines without points closer than 0.8 units."""
    def line(m):
        keep, last = [], None
        for seg in re.findall(r"[MLZ][^MLZ\s]*", m[1]):
            if seg[0] != "L": keep.append(seg); last = seg[1:]; continue
            x, y = map(float, seg[1:].split(","))
            if last:
                a, b = map(float, last.split(","))
                if abs(x - a) + abs(y - b) < .8: continue
            keep.append(seg); last = seg[1:]
        return ' d="' + "".join(keep) + '"'
    page = re.sub(r' d="((?:\s*[MLZ](?:-?[\d.]+,-?[\d.]+)?)+)"', line, page)
    return re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]+", lambda m: shrink({"url": m[0]}, 1200, 60)["url"], page)


def steps16(block):
    """A block of rounded heights as differences between neighbours, high bytes first: half the size, nothing lost.
    view.html turns it back into the same float32 block. Blocks that do not fit are left as they are."""
    import numpy as np
    raw = base64.b64decode(block)
    if len(raw) % 4: return block
    a = np.frombuffer(raw, "<f4"); bad = ~np.isfinite(a)
    for s in (2, 16):
        v = np.where(bad, 0, a) * s
        if np.isinf(a).any() or np.abs(v).max() > 16000 or not (v == np.round(v)).all(): continue
        v = v.astype(np.int32); idx = np.maximum.accumulate(np.where(bad, 0, np.arange(len(v)))); v = np.where(bad, v[idx], v)       # gaps repeat the last value
        d = np.diff(v, prepend=0).astype(np.int16); d = ((d << 1) ^ (d >> 15)).astype("<u2")
        out = np.concatenate([(d >> 8).astype(np.uint8), (d & 255).astype(np.uint8), np.packbits(bad)])
        return {"s": s, "n": len(v), "d": base64.b64encode(out.tobytes()).decode()}
    return block


def share(pages):
    """The 3D pages carry the same terrain: keep each long block once."""
    blocks = []

    def one(m):
        if m[1] not in blocks: blocks.append(m[1])
        return f'"@@{blocks.index(m[1])}@@"'
    out = {k: re.sub(r'"([A-Za-z0-9+/]{2000,}={0,2})"', one, v) for k, v in pages.items()}
    return {"blocks": [steps16(b) for b in blocks], **out}


def hide(o):
    """Folder paths of this computer out of every text, before packing (inside packed text it would eat a quote)."""
    if isinstance(o, dict): return {k: hide(v) for k, v in o.items()}
    if isinstance(o, list): return [hide(v) for v in o]
    return PRIVATE.sub("[file]", o) if isinstance(o, str) and "Users" in o else o


def put(p, data):
    s = json.dumps(pack_shapes(hide(data)), separators=(",", ":"), ensure_ascii=False)
    json.loads(s)                                                               # never publish a file the page cannot read
    words = re.sub(r"[A-Za-z0-9+/]{200,}={0,2}", "", s).encode()               # packed pictures are random letters, not text
    if LEAK.search(words): raise RuntimeError(f"personal text left in {p.name}: {LEAK.search(words)[0]}")
    p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(gzip.compress(s.encode(), 9, mtime=0))


def dam(job):
    rid, out = job; out = Path(out) / "d" / rid; out.mkdir(parents=True, exist_ok=True)
    try:
        from ris import scene, store
        from server import api as A
        A._memo.clear()
        head = call(A.reservoir, rid=rid); core = {"head": tidy(head)}
        if not head.get("analysed"):
            put(out / "core.gz", core); return rid, None
        for k, fn, rec in (("water", A.water, 3), ("live", A.live, 3), ("inflow", A.inflow, 3), ("storage", A.storage, None), ("geo", A.geo, None), ("measured", A.measured, None),
                           ("forecast", A.forecast, None), ("methods", A.methods, None), ("rivers", A.rivers, None), ("laser", A.laser, None), ("monitor", A.monitor_one, None)):
            core[k] = tidy(call(fn, rid=rid), rec)
        core["methods"]["files"] = []
        for k in ("pairs", "series"): core["storage"][k] = tidy(core["storage"].get(k), 3)
        if core["monitor"].get("change"): core["monitor"]["change"].pop("to_geojson", None)          # the page falls back to today's outline
        wn, folder = core["geo"].get("water_now") or {}, store.folder(rid)
        if core["geo"].get("photo"): (out / "hero.webp").write_bytes(webp(folder / "basin3d_photo.jpg", 960, 50))
        ph = folder / "photos" / f"{wn.get('date')}_{wn.get('sensor')}.png"
        if wn and ph.exists() and ph.with_suffix(".json").exists():
            try: src = A._faded_photo(rid, ph)
            except Exception: src = ph  # noqa: BLE001
            (out / "now.webp").write_bytes(webp(src, 1000, 55))
        C = {}                                                                  # what changed, against each earlier period
        for m in (1, 3, 6, 12, 24, 30) if wn.get("geojson") else ():
            c = call(A.compare_one, rid=rid, months=m)
            if not c.get("available"):
                c = look_back(rid, store.read_json(rid, "water_now"), m)
                if c: c.update(A._levels_on(rid, c)); c = A._clean(c)
            if c: c.pop("to_geojson", None); C[m] = tidy(lighter(c))
        put(out / "compare.gz", C); core["monitor"]["packed"] = list(C); core["photos"] = {}
        if (out / "now.webp").exists():
            days = {(wn["date"], wn["sensor"])} | {(c["from_date"], c["from_sensor"]) for c in [*C.values(), core["monitor"].get("change") or {}] if c.get("from_date")}
            for d, s in days:
                f = folder / "photos" / f"{d}_{s}.png"
                if f.exists() and f.with_suffix(".json").exists():
                    (out / f"day_{d}.webp").write_bytes(webp(f, 500, 34))
                    core["photos"][f"{d}_{s}"] = {"url": f"/d/{rid}/day_{d}.webp", "coordinates": json.loads(f.with_suffix(".json").read_text())["corners"], "date": d, "sensor": s}
            k = f"{wn['date']}_{wn['sensor']}"
            if k in core["photos"]: core["photos"][k]["faded"] = f"/d/{rid}/now.webp"
        core["laser"] = dots(core["laser"])
        core["monitor"]["day_photos"] = len(core["photos"]) > 1
        core["geo"], core["monitor"], core["head"] = tidy(lighter(core["geo"])), tidy(lighter(core["monitor"])), core["head"]
        put(out / "core.gz", core)
        if store.exists(rid, "depth_info"): put(out / "depth.gz", (lambda d: shrink(d, 900) if d.get("url") else d)(tidy(call(A.depth_overlay, rid=rid))))
        s = call(A.sediment, rid=rid)
        if "error" in s: put(out / "silt.gz", s)
        else:
            now, b = s["year"], int(s["meta"]["year_built"]); S = {k: s[k] for k in ("meta", "end", "series")}; S["years"] = {}
            for y in sorted({(b + now) // 2, now, 2050, 2100}):
                h, c = call(A.sediment, {"year": y}, rid=rid), tidy(call(A.sediment, {"year": y, "style": "cells"}, rid=rid), 3)
                S.setdefault("cells", c["cells"]); S["pal_heat"], S["pal_cells"] = h["palette"], c["palette"]
                same = [f["geometry"] for f in c["cells"]["features"]] == [f["geometry"] for f in S["cells"]["features"]]
                S["years"][y] = {"loss_mcm": h["loss_mcm"], "heat": shrink(h["overlay"], 560, 45), "cells": [f["properties"]["t"] for f in c["cells"]["features"]] if same else c["cells"]}
            put(out / "silt.gz", S)
        page = lambda mode: A.view3d(NS(path_params={"rid": rid, "mode": mode}, query_params={})).body.decode()  # noqa: E731
        put(out / "three.gz", share({m: coarse(page(m)) for m in ("bed", "timeline")})); put(out / "sheet.gz", {"blocks": [], "sheet": slim(page("sheet"))})
        return rid, None
    except Exception as e:  # noqa: BLE001
        return rid, f"{type(e).__name__}: {str(e)[:200]}"


def lean(static):
    """Files only the removed India page used go; the home page pictures are saved a little smaller."""
    from PIL import Image
    for n in ("india_outline.geojson", "india_places.json", "india_rivers.geojson", "india_states.geojson"): (static / "geo" / n).unlink(missing_ok=True)
    for f in (static / "img").rglob("*.jpg"):
        b = io.BytesIO(); Image.open(f).convert("RGB").save(b, "JPEG", quality=74, optimize=True, progressive=True)
        if b.tell() < f.stat().st_size: f.write_bytes(b.getvalue())


def only_these(j, ids):
    """The map's dams and its totals, for the dams that are online."""
    F = j["geojson"]["features"] = [f for f in j["geojson"]["features"] if f["properties"]["rid"] in ids]; P = [f["properties"] for f in F]
    j["summary"].update(total_dams=len(P), total_cap_mcm=round(sum(p.get("cap") or 0 for p in P)), analysed=sum(bool(p.get("an")) for p in P))
    return j


def swap(t, a, b):
    if t.count(a) != 1: raise RuntimeError(f"page text changed, fix build.py: {a[:60]!r} found {t.count(a)} times")
    return t.replace(a, b)


def main():
    out = Path(sys.argv[1]); only = sys.argv[3].split(",") if "--only" in sys.argv else None
    from ris import store
    from server import api as A
    for p in ("static", "d"): shutil.rmtree(out / p, ignore_errors=True)          # keeps .vercel (the project link)
    out.mkdir(parents=True, exist_ok=True); shutil.copytree(ROOT / "web", out / "static")
    lean(out / "static")
    ids = only or [r for r in store.processed_ids() if store.exists(r, "water_now") and store.exists(r, "sediment") and store.exists(r, "depth_info")]     # complete dams only (user, 2026-12-31); day = f"{date.today():%d %b %Y}"
    h = (ROOT / "web/index.html").read_text(encoding="utf-8")
    (out / "index.html").write_text(swap(h, "</head>", '<script src="/shim.js"></script>\n</head>'), encoding="utf-8"); (out / "static/index.html").unlink()
    (out / "shim.js").write_text((HERE / "shim.js").read_text(encoding="utf-8").replace("__SAVED__", f"{date.today():%d %b %Y}"), encoding="utf-8"); shutil.copy(HERE / "view.html", out / "view.html")
    f = out / "static/reservoir.js"; f.write_text(swap(f.read_text(encoding="utf-8"), "New photos are looked for every ${D ? D.every_hours : 5} hours; last look", "This online copy is saved data; last look"), encoding="utf-8")
    keep = "max-age=0, must-revalidate"
    (out / "vercel.json").write_text(json.dumps({"rewrites": [{"source": "/api/r/:rid/hero-photo", "destination": "/d/:rid/hero.webp"}, {"source": "/view/:rid/:mode", "destination": "/view.html"}],
                                                 "headers": [{"source": "/(.*)", "headers": [{"key": "X-Content-Type-Options", "value": "nosniff"}, {"key": "Cache-Control", "value": keep}]}]}, indent=1))
    for name, fn in (("benchmark", A.benchmark), ("reservoirs", A.reservoirs), ("live/india", A.live_india), ("india/dams", A.india_dams)): 
        j = call(fn)
        if name == "reservoirs": j = [r for r in j if r["rid"] in ids]
        if name == "india/dams": j = only_these(j, set(ids))
        put(out / "d" / f"{name}.gz", j)
    R = [r for r in call(A.reservoirs) if r["rid"] in ids]; done = {r for r in ids if store.exists(r, "summary")}
    put(out / "d/search.gz", [{"gdw_id": int(r["rid"][4:]) if r["rid"].startswith("gdw-") else None, "rid": r["rid"], "name": r["name"], "river": r["river"], "state": r["state"], "cap_mcm": r["cap_mcm"], "analysed": r["rid"] in done} for r in R])
    t = time.time(); bad = []
    with ProcessPoolExecutor(5) as ex:
        for i, (rid, e) in enumerate(ex.map(dam, [(r, str(out)) for r in ids]), 1):
            if e: bad.append((rid, e)); print("PROBLEM", rid, e, flush=True)
            if i % 100 == 0: print(i, "of", len(ids), round(time.time() - t), "s", flush=True)
    F = [p for p in out.rglob("*") if p.is_file() and ".vercel" not in p.parts]
    leak = [str(p) for p in F if p.suffix not in (".gz", ".webp", ".jpg", ".png") and LEAK.search(p.read_bytes())]
    kinds = {}
    for p in F: k = p.name if "d" in p.relative_to(out).parts[:1] else "app"; kinds[k] = kinds.get(k, 0) + p.stat().st_size
    print("BUILD DONE", len(ids), "dams,", len(bad), "problems,", len(F), "files,", round(sum(p.stat().st_size for p in F) / 1e6, 1), "MB", {k: round(v / 1e6, 2) for k, v in sorted(kinds.items(), key=lambda x: -x[1])[:12]}, "LEAKS", leak)


if __name__ == "__main__": main()
