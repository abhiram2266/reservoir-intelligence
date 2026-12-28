"""Block-model 3D viewer of the reservoir bed (three.js; page built here, drawing in assets/viewer3d.js).

    bed      - the floor as a solid block: elevation colours, shading, grey walls, lat/lon grid
    timeline - two blocks side by side (reference year | playhead year) with a timeline and playback

Grids come from the depth map (ris.depthmap), coarsened to at most MAX_PX cells a side so the page stays
light (~1-2 MB); heights are metres above sea level (gauge datum + datum offset).
"""
from __future__ import annotations

import base64
import json
import math
from pathlib import Path

import numpy as np

from . import depthmap, store

THREE = "https://unpkg.com/three@0.169.0/"
MAX_PX = 360
SMOOTH_SIGMA = 1.2     # cells
RELIEF_SHARE = 0.05    # default height stretch: relief = 5 % of the block length
PAD_SHARE = 0.06       # land margin around the lake, share of the longer side
LAND_EXAG = 0.4       # default stretch when land is shown (a valley needs less than a floating block)
LAND_RIM = 0.6         # land squeezed towards full level + 60 % of the bed relief
JS = Path(__file__).parent / "assets" / "viewer3d.js"


def _b64(a: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(a, dtype="<f4").tobytes()).decode()


def _coarsen(a: np.ndarray, k: int, wet: np.ndarray) -> np.ndarray:
    """Mean of wet cells in k x k blocks; NaN where under half the block is reservoir."""
    H, W = a.shape
    Hp, Wp = math.ceil(H / k) * k, math.ceil(W / k) * k
    v = np.zeros((Hp, Wp)); m = np.zeros((Hp, Wp))
    v[:H, :W] = np.where(wet, np.nan_to_num(a), 0); m[:H, :W] = wet
    vs = v.reshape(Hp // k, k, Wp // k, k).sum(axis=(1, 3))
    ms = m.reshape(Hp // k, k, Wp // k, k).sum(axis=(1, 3))
    return np.where(ms >= 0.5 * k * k, vs / np.maximum(ms, 1), np.nan)


def _land(bed: np.ndarray, bounds: list, frl: float, relief: float, cell_m: float) -> np.ndarray | None:
    """Real terrain on the cells around the lake, NaN on the lake. Held at or above full level (the DEM
    shows a water surface where the lake is) and squeezed towards a rim above it, so mountains do not
    dwarf the bed while the shore keeps its real slope."""
    from . import terrain
    ny, nx = bed.shape
    lon = np.linspace(bounds[0], bounds[2], nx)[None, :].repeat(ny, 0)
    lat = np.linspace(bounds[3], bounds[1], ny)[:, None].repeat(nx, 1)
    dry = ~np.isfinite(bed)
    try:
        h = terrain.heights(lon[dry], lat[dry], cell_m)
    except Exception:  # noqa: BLE001 - no network: the lake alone, as before
        return None
    rim = max(3.0, LAND_RIM * relief)
    up = np.maximum(np.nan_to_num(h, nan=frl) - frl, 0.0)
    land = np.full(bed.shape, np.nan)
    land[dry] = frl + rim * (1 - np.exp(-up / rim))      # soft cap: shores keep their slope, peaks flatten
    return land


def grids(rid: str, sed: dict | None = None, max_px: int = MAX_PX) -> dict | None:
    """Coarsened bed (and sediment) grids for the viewer, as base64 float32."""
    g = depthmap.load(rid)
    if g is None:
        return None
    d = g["depth"]
    ok = ~np.isnan(d)
    rows, cols = np.where(ok.any(1))[0], np.where(ok.any(0))[0]
    r0, r1, c0, c1 = rows.min(), rows.max() + 1, cols.min(), cols.max() + 1
    d, ok = d[r0:r1, c0:c1], ok[r0:r1, c0:c1]
    k = max(1, math.ceil(max(d.shape) / max_px))
    laser = (store.read_json(rid, "validation_icesat2_curve") or {}).get("datum") or {}
    dz = laser.get("offset_m", (store.read_json(rid, "datum") or {}).get("offset_m", 0.0))  # gauge -> sea level
    frl = float(g["full_level_m"]) + dz                    # sea level
    depth = _coarsen(d, k, ok)
    # light smoothing inside the lake (normalised, so the shore is not pulled down): single-cell noise
    # from the image-based drawdown heights otherwise turns into spikes once heights are stretched
    from scipy import ndimage
    w = np.isfinite(depth)
    lab, n = ndimage.label(w)                       # drop slivers (canals, separate ponds) < 1 % of the lake
    if n > 1:
        sizes = ndimage.sum(w, lab, index=np.arange(1, n + 1))
        w &= np.isin(lab, 1 + np.nonzero(sizes >= 0.01 * w.sum())[0])
        depth = np.where(w, depth, np.nan)
    num = ndimage.gaussian_filter(np.where(w, depth, 0.0), SMOOTH_SIGMA)
    den = ndimage.gaussian_filter(w.astype(float), SMOOTH_SIGMA)
    depth = np.where(w, num / np.maximum(den, 1e-6), np.nan)
    bed = frl - depth
    s = g["step"]
    minx, _, _, maxy = g["bbox"]
    cell = s * k
    pad = max(4, round(PAD_SHARE * max(bed.shape)))             # a margin of real land around the lake
    bed = np.pad(bed, pad, constant_values=np.nan)
    ny, nx = bed.shape
    x0 = minx + c0 * s + cell / 2 - pad * cell
    y1 = maxy - r0 * s - cell / 2 + pad * cell
    out = {"nx": nx, "ny": ny, "bounds": [x0, y1 - (ny - 1) * cell, x0 + (nx - 1) * cell, y1],
           "bed": _b64(bed), "frl": frl, "datum_offset_m": dz, "cell_m": round(cell * 111_320),
           "datum_source": "ICESat-2 laser on the water" if laser else "fitted"}
    relief = float(np.nanmax(bed) - np.nanmin(bed)) if np.isfinite(bed).any() else 1.0
    land = _land(bed, out["bounds"], frl, relief, out["cell_m"])
    if land is not None:
        out["land"] = _b64(land)
        out["land_cap"] = float(np.nanmax(land))
    # height stretch that makes the relief RELIEF_SHARE of the block's length (a 30 m deep lake 15 km
    # long needs ~25x; a 200 m deep gorge reservoir much less)
    lat = (out["bounds"][1] + out["bounds"][3]) / 2
    length_m = max(nx * cell * 111_320 * math.cos(math.radians(lat)), ny * cell * 110_540)
    share = RELIEF_SHARE * (LAND_EXAG if "land" in out else 1.0)   # with land around, less stretch reads true
    out["auto_exag"] = float(np.clip(round(share * length_m / max(relief, 1.0)), 1, 60))
    if sed:
        from . import scene
        t = scene.thickness(rid, sed, sed["now_year"])[r0:r1, c0:c1]
        tc = np.pad(_coarsen(t, k, ok), pad, constant_values=np.nan)
        dp = np.pad(depth, pad, constant_values=np.nan)
        out["sed"] = _b64(np.nan_to_num(tc))
        out["room"] = _b64(np.nan_to_num(dp) + np.nan_to_num(tc))
        tmax = scene.thickness(rid, sed, sed["now_year"])
        out["sed_max"] = float(max(np.percentile(tmax[tmax > 0], 99) if (tmax > 0).any() else 1.0, 0.5))
    return out


CSS = """
html,body{margin:0;font-family:Archivo,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;font-size:13px;
 font-variant-numeric:tabular-nums}
body{background:#000000;color:#f4f4f4}
#wrap{position:relative} #view{position:relative;width:100%;height:VIEWHpx;border-radius:6px;overflow:hidden}
#tip{position:absolute;display:none;pointer-events:none;background:rgba(16,16,16,.95);color:#f4f4f4;padding:6px 9px;
 border-radius:6px;font-size:12px;line-height:1.45;z-index:5;border:1px solid #2b2b2b}
.panel{position:absolute;z-index:4;background:rgba(0,0,0,.78);border:1px solid #262626;border-radius:6px;padding:8px 10px;color:#f4f4f4}
#ctl{top:10px;right:10px;width:210px} #ctl label{display:block;margin:4px 0 2px;color:#9b9b9b}
#ctl input[type=range]{width:100%;accent-color:#ffffff} input[type=checkbox]{accent-color:#ffffff}
#legend{left:10px;bottom:10px;width:270px} .bar{height:6px;border-radius:1px}
.ends{display:flex;justify-content:space-between;font-size:11px;margin-top:3px;gap:6px;color:#9b9b9b}
.lab{position:absolute;top:10px;z-index:4;font-weight:600;font-size:14px;padding:5px 10px;border-radius:6px;
 background:rgba(16,16,16,.85)} #labA{left:10px} #labB{left:calc(50% + 10px)}
#divider{position:absolute;top:0;bottom:0;left:50%;width:2px;background:#000000;z-index:3}
select{font:inherit;padding:3px 6px;border-radius:6px;border:1px solid #2b2b2b;background:#101010;color:#f4f4f4}
#tl{margin-top:10px;border-radius:6px;padding:14px 16px;background:#000;border:1px solid #1f1f1f;color:#f4f4f4}
#tl h3{margin:0 0 2px;font-size:15px;font-weight:600} #tl .sub{color:#9b9b9b;font-size:12px;margin-bottom:10px}
#trackwrap{position:relative;height:74px;background:#000000;border-radius:8px;cursor:pointer}
#track{position:absolute;inset:0 14px} #ticks{position:absolute;inset:0}
.tick{position:absolute;top:0;bottom:0;border-left:1px solid #1f1f1f}
.tick span{position:absolute;top:4px;left:4px;font-size:11px;color:#9b9b9b}
.ev{position:absolute;top:38px;transform:translateX(-50%);width:26px;height:26px;border-radius:50%;
 display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:600;color:#8a8a8a;background:#000;border:1px solid #8a8a8a}
.ev.survey{color:#ededed;border-color:#ededed} .ev.today{color:#4cc2ff;border-color:#4cc2ff} .ev.built{color:#f2a93b;border-color:#f2a93b}
#head{position:absolute;top:0;bottom:0;width:2px;background:#f4f4f4;transform:translateX(-1px);pointer-events:none}
#bubble{position:absolute;top:-24px;transform:translateX(-50%);background:#f4f4f4;color:#000000;font-size:11px;
 padding:2px 7px;border-radius:5px;pointer-events:none;white-space:nowrap;font-weight:600}
#btns{display:flex;justify-content:center;align-items:center;gap:8px;margin-top:12px;color:#9b9b9b}
#btns button{width:34px;height:34px;border-radius:50%;border:1px solid #2b2b2b;background:#1c1c1c;cursor:pointer;
 display:flex;align-items:center;justify-content:center;padding:0}
#btns button svg{width:16px;height:16px;fill:#f4f4f4} #btns #play{width:42px;height:42px;background:#ffffff;border:0}
#btns #play svg{fill:#000000;width:18px;height:18px}
#read{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px}
.chip{flex:1;min-width:120px;background:#000000;border-radius:8px;padding:7px 11px}
.chip .k{font-size:11px;color:#9b9b9b} .chip .v{font-size:17px;font-weight:600}
"""

SVG = {"first": '<svg viewBox="0 0 24 24"><path d="M6 5h2v14H6zM20 5v14L9 12z"/></svg>',
       "prev": '<svg viewBox="0 0 24 24"><path d="M15 5v14L5 12z"/></svg>',
       "next": '<svg viewBox="0 0 24 24"><path d="M9 5v14l10-7z"/></svg>',
       "last": '<svg viewBox="0 0 24 24"><path d="M16 5h2v14h-2zM4 5v14l11-7z"/></svg>'}


def html(data: dict, mode: str = "bed", exaggeration: float = 3, level: float | None = None,
         years: dict | None = None, height: int = 600) -> str:
    """The viewer page. mode "bed" (light, one block) or "timeline" (dark, two blocks + timeline)."""
    theme = "dark"
    cfg = {**data, "mode": mode, "theme": theme, "ramp": "bathy" if mode == "bed" else "twin", "exag": exaggeration,
           "level": level if level is not None else data["frl"], "years": years}
    exag_ctl = ('<label>Height stretch <span id="exagOut"></span></label>'
                '<input id="exag" type="range" min="1" max="12" step="0.5">')
    if mode == "bed":
        panel = f"""<div id="ctl" class="panel">{exag_ctl}
          <label><input id="water" type="checkbox"> Water surface <span id="levelOut"></span></label>
          <input id="level" type="range" step="0.1"></div>"""
        extra = ""
    else:
        y = years
        opts_ref = "".join(f'<option value="{v}">{t}</option>' for v, t in
                           [(y["built"], f"As built ({y['built']})"), (y["now"], f"Today ({y['now']})")])
        panel = f"""<div id="ctl" class="panel">{exag_ctl}
          <label>Left side shows</label><select id="ref">{opts_ref}</select>
          <label style="margin-top:6px">Colour by</label><select id="colour">
          <option value="elevation">Bed height</option><option value="sediment">Sediment since built</option></select>
          </div><div id="labA" class="lab"></div><div id="labB" class="lab"></div><div id="divider"></div>"""
        extra = f"""<div id="tl"><h3>Timeline</h3>
          <div class="sub">Drag the playhead or click anywhere on the timeline. Play runs the years forward.</div>
          <div id="trackwrap"><div id="track"><div id="ticks"></div><div id="head"></div>
          <div id="bubble"></div></div></div>
          <div id="btns"><button id="first" title="Dam built">{SVG['first']}</button>
          <button id="prev" title="One year back">{SVG['prev']}</button><button id="play" title="Play / pause"></button>
          <button id="next" title="One year on">{SVG['next']}</button><button id="last" title="{y['end']}">{SVG['last']}</button>
          <span style="margin-left:14px">Speed</span><select id="speed"><option value="2">2 years/s</option>
          <option value="5" selected>5 years/s</option><option value="10">10 years/s</option></select></div>
          <div id="read"><div class="chip"><div class="k">Year</div><div class="v" id="rYear"></div></div>
          <div class="chip"><div class="k">Storage lost to sediment</div><div class="v" id="rLost"></div></div>
          <div class="chip"><div class="k">Capacity left</div><div class="v" id="rLeft"></div></div>
          <div class="chip"><div class="k">Share of original lost</div><div class="v" id="rPct"></div></div></div></div>"""
    view_h = height if mode == "bed" else height - 250
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><link rel='stylesheet' "
            "href='https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@75..100,400..700&display=swap'><style>" + CSS.replace("VIEWH", str(view_h))
            + "</style><script type='importmap'>" + json.dumps({"imports": {
                "three": THREE + "build/three.module.js", "three/addons/": THREE + "examples/jsm/"}})
            + "</script></head><body class='" + theme + "'><div id='wrap'><div id='view'>" + panel
            + "<div id='legend' class='panel'></div><div id='tip'></div></div>" + extra + "</div>"
            + "<script>window.RIS = " + json.dumps(cfg) + ";</script>"
            + "<script type='module'>" + JS.read_text(encoding="utf-8") + "</script></body></html>")
