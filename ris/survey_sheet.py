"""Survey-style sheet for any reservoir, filled by the RIS models instead of a boat survey.

Laid out like the chart a hydrographic survey produces: (1) today's bed - depth tints, contour lines, spot depths,
the lowest usable level (MDDL) line; (2) silt laid down since the dam was built - thickness tints, equal-thickness
lines, spot thicknesses; (3) a level-capacity table, original vs today; (4) a title block that states plainly this is
a model estimate with its tested errors. Inputs: the depth map (ris.depthmap), the silt model and placement
(ris.scene / ris.siltplace). Output: one self-contained HTML page (SVG drawings, embedded PNG tints).
"""
from __future__ import annotations

import base64
import html
import io
import math
from datetime import date

import numpy as np

from . import store

W_PX = 760                     # drawing width in the page (px); height follows the lake's shape
DEPTH_TINTS = ["eef6f9", "d3e9f1", "b0d6e6", "86bcd6", "5c9fc3", "3a7fac", "235f90", "143f6c"]
SILT_TINTS = ["fbf3e4", "f3dfba", "e8c48c", "d9a35f", "c2803d", "a15f27", "7b4419", "552c0e"]


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _nice(v: float, n: int = 8) -> float:
    raw = max(v, 1e-6) / n
    mag = 10 ** math.floor(math.log10(raw))
    return min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=10 * mag)


def _tint_png(a: np.ndarray, wet: np.ndarray, step: float, tints: list[str], w: int, h: int) -> str:
    from PIL import Image
    k = np.clip(np.floor(np.nan_to_num(a) / step).astype(int), 0, len(tints) - 1)
    pal = np.array([_rgb(t) for t in tints], np.uint8)
    rgba = np.zeros(a.shape + (4,), np.uint8)
    rgba[..., :3] = pal[k]; rgba[..., 3] = np.where(wet, 255, 0)
    im = Image.fromarray(rgba).resize((w, h), Image.NEAREST)
    buf = io.BytesIO(); im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _contours(a: np.ndarray, levels, sx: float, sy: float) -> list[tuple[float, str]]:
    """Contour lines inside the lake only: values are smoothed, carried onto land from the nearest lake cell (so no
    false lines bunch along the shore), and lines are cut where they leave the water."""
    import contourpy
    from scipy import ndimage
    wet = ~np.isnan(a)
    num = ndimage.gaussian_filter(np.nan_to_num(a), 1.5); den = ndimage.gaussian_filter(wet.astype(float), 1.5)
    z = np.where(wet, num / np.maximum(den, 1e-6), np.nan)
    idx = ndimage.distance_transform_edt(~wet, return_distances=False, return_indices=True)
    z = z[tuple(idx)]
    gen = contourpy.contour_generator(z=z, line_type="Separate")
    H, W = a.shape
    out = []
    for lv in levels:
        d = []
        for seg in gen.lines(lv):
            c = np.clip(np.rint(seg[:, 0]).astype(int), 0, W - 1); r = np.clip(np.rint(seg[:, 1]).astype(int), 0, H - 1)
            inside = wet[r, c]
            run = []
            for k in range(len(seg) + 1):
                if k < len(seg) and inside[k]:
                    run.append(seg[k]); continue
                if len(run) >= 12:                         # drop specks
                    d.append("M" + "L".join(f"{x * sx:.1f},{y * sy:.1f}" for x, y in run))
                run = []
        if d:
            out.append((lv, " ".join(d)))
    return out


def _spots(a: np.ndarray, wet: np.ndarray, sx: float, sy: float, target: int = 90) -> list[tuple[float, float, float]]:
    n = int(wet.sum())
    if not n:
        return []
    k = max(2, int(math.sqrt(n / target)))
    pts = []
    for r in range(k // 2, a.shape[0], k):
        for c in range(k // 2, a.shape[1], k):
            if wet[r, c] and np.isfinite(a[r, c]):
                win = wet[max(r - 1, 0):r + 2, max(c - 1, 0):c + 2]
                if win.all():                                 # keep labels off the shoreline
                    pts.append((c * sx, r * sy, float(a[r, c])))
    return pts


def _crop(*arrs, wet):
    r = np.where(wet.any(1))[0]; c = np.where(wet.any(0))[0]
    sl = (slice(max(r[0] - 3, 0), r[-1] + 4), slice(max(c[0] - 3, 0), c[-1] + 4))
    return [x[sl] for x in arrs], sl


def _drawing(title: str, sub: str, a, wet, step, tints, levels, spot_fmt, extra_svg: str, w: int, h: int,
             sx: float, sy: float, legend: str, km_px: float, marks: str) -> str:
    img = _tint_png(a, wet, step, tints, w, h)
    lines = "".join(f'<path d="{d}" class="ct{" ct-major" if i % 2 == 1 else ""}"/>'
                    for i, (lv, d) in enumerate(_contours(a, levels, sx, sy)))
    spots = "".join(f'<text x="{x:.1f}" y="{y:.1f}" class="snd">{spot_fmt(v)}</text>' for x, y, v in _spots(a, wet, sx, sy))
    bar_km = _nice(w / km_px / 4, 1)
    bar = bar_km * km_px
    scale = (f'<g transform="translate(16,{h - 22})"><rect width="{bar / 2:.1f}" height="5" class="sb1"/>'
             f'<rect x="{bar / 2:.1f}" width="{bar / 2:.1f}" height="5" class="sb2"/>'
             f'<text y="-4" class="sbt">0</text><text x="{bar:.1f}" y="-4" class="sbt" text-anchor="end">{bar_km:g} km</text></g>')
    north = (f'<g transform="translate({w - 26},30)"><path d="M0,-18 L7,6 L0,1 L-7,6 Z" class="na"/>'
             f'<text y="20" class="nat" text-anchor="middle">N</text></g>')
    return (f'<figure class="sheet"><figcaption><h2>{title}</h2><p>{sub}</p></figcaption>'
            f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{html.escape(title)}">'
            f'<rect width="{w}" height="{h}" class="paper"/><image href="{img}" width="{w}" height="{h}"/>'
            f'{lines}{extra_svg}{spots}{marks}{scale}{north}</svg>{legend}</figure>')


def _legend(tints, step, unit, note):
    cells = "".join(f'<span><i style="background:#{t}"></i>{k * step:g}{"+" if k == len(tints) - 1 else "–" + format((k + 1) * step, "g")}</span>'
                    for k, t in enumerate(tints))
    return f'<div class="legend"><b>{unit}</b>{cells}<em>{note}</em></div>'


def _prep(depth):
    """Wet-cell depths sorted once, with running sums, so storage and area at any level are a quick lookup."""
    if isinstance(depth, tuple):
        return depth
    a = np.sort(depth[np.isfinite(depth) & (depth > 0)].astype(np.float64))
    return a, np.concatenate([[0.0], np.cumsum(a)])


def _vol(depth, d, px_m2):
    """Storage (MCM) below the full level and above depth d (m below full level)."""
    a, c = _prep(depth); k = int(np.searchsorted(a, d, "right"))
    return float((c[-1] - c[k]) - d * (len(a) - k)) * px_m2 / 1e6


def _area(depth, d, px_m2):
    """Water-spread area (km2) when the water stands d m below the full level."""
    a, _ = _prep(depth)
    return float(len(a) - int(np.searchsorted(a, d, "right"))) * px_m2 / 1e6


def _dmax(depth):
    a, _ = _prep(depth)
    return float(a[-1]) if len(a) else 0.0


def _capacity_table(beds, px_m2, frl, mddl_d, design_mcm):
    """Elevation - area - capacity table, as a survey report gives it: one row per level, the original bed, today's
    bed and future beds side by side. beds: [(label, depth grid)], the first is the original bed."""
    orig = beds[0][1]
    dmax = _dmax(orig)
    step = _nice(dmax, 12)
    ds = [d for d in np.arange(0, dmax + step, step) if _vol(orig, d, px_m2) > 0.05]
    if mddl_d is not None and not any(abs(d - mddl_d) < 1e-6 for d in ds):
        ds = sorted(ds + [mddl_d])
    head = "".join(f"<th>{html.escape(l)}</th>" for l, _ in beds)
    rows, csv = [], ["level_m,depth_below_full_m," + ",".join(f"area_km2_{l},capacity_mcm_{l}" for l, _ in beds)]
    for d in ds:
        vols = [_vol(g, d, px_m2) for _, g in beds]; areas = [_area(g, d, px_m2) for _, g in beds]
        lost = 100 * (vols[0] - vols[1]) / vols[0] if vols[0] > 0 else 0
        is_m = mddl_d is not None and abs(d - mddl_d) < 1e-6
        tag = " (full level)" if d == 0 else " (lowest usable level, est.)" if is_m else ""
        rows.append(f'<tr{" class=mddl" if is_m else ""}><td>{frl - d:,.1f}{tag}</td>'
                    + "".join(f"<td>{x:,.1f}</td>" for x in areas[:2])
                    + "".join(f"<td>{x:,.1f}</td>" for x in vols) + f"<td>{lost:,.1f}</td></tr>")
        csv.append(f"{frl - d:.2f},{d:.2f}," + ",".join(f"{ar:.3f},{v:.3f}" for ar, v in zip(areas, vols)))
    note = (f"Design gross capacity in the dam register: {design_mcm:,.0f} MCM. Volumes here are integrated from the "
            f"RIS depth map, so the original column can differ from the design figure. ") if design_mcm else ""
    note += ("Totals at the full level, the usable part and the bottom part were tested against CWC sonar surveys; "
             "levels in between could not be checked, because the surveys publish totals only.")
    href = "data:text/csv;charset=utf-8," + "%0A".join(r.replace(",", "%2C").replace(" ", "%20") for r in csv)
    return ('<table class="cap"><caption>Elevation – area – capacity (MCM = million m³, area in km²)</caption>'
            f'<thead><tr><th rowspan="2">Level (m)</th><th colspan="2">Area</th><th colspan="{len(beds)}">Capacity</th>'
            f'<th rowspan="2">Lost by today %</th></tr><tr><th>{html.escape(beds[0][0])}</th><th>{html.escape(beds[1][0])}</th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table><p class="tnote">{note} <a download="capacity_table.csv" href="{href}">'
            'Download the table (CSV)</a></p>')


CURVE_COL = ["#8a8f93", "#173e5f", "#a15f27", "#d9a35f"]       # original, today, +25 yr, +50 yr
CURVE_DASH = ["", "", "5 3", "2 3"]


def _curve_svg(title, xlabel, series, frl, mddl_d, unit_fmt):
    """Level (y) against capacity or area (x) for each bed, like the curves in a survey report.
    series: [(label, [(level, value)])]. Lines are labelled at their top end."""
    W, H, L, R, T, B = 380, 300, 52, 14, 12, 40
    xs = [v for _, pts in series for _, v in pts]; ys = [z for _, pts in series for z, _ in pts]
    xst = _nice(max(xs) or 1, 5); xmax = math.ceil(max(xs) / xst) * xst or xst; nx = int(round(xmax / xst))
    ylo, yhi = min(ys), frl
    yst = _nice(yhi - ylo, 5); y0 = math.floor(ylo / yst) * yst
    X = lambda v: L + (W - L - R) * v / xmax
    Y = lambda z: T + (H - T - B) * (yhi - z) / max(yhi - y0, 1e-9)
    g = []
    for k in range(nx + 1):
        v = xst * k
        g.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{T}" y2="{H - B}" class="grid"/>'
                 f'<text x="{X(v):.1f}" y="{H - B + 14}" class="tick" text-anchor="middle">{unit_fmt(v)}</text>')
    z = y0
    while z <= yhi + 1e-6:
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(z):.1f}" y2="{Y(z):.1f}" class="grid"/>'
                 f'<text x="{L - 6}" y="{Y(z) + 3:.1f}" class="tick" text-anchor="end">{z:,.0f}</text>')
        z += yst
    if mddl_d is not None:
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(frl - mddl_d):.1f}" y2="{Y(frl - mddl_d):.1f}" class="mddl"/>'
                 f'<text x="{W - R - 4}" y="{Y(frl - mddl_d) - 4:.1f}" class="tick red" text-anchor="end">lowest usable level</text>')
    for i, (lab, pts) in enumerate(series):
        d = "M" + " L".join(f"{X(v):.1f},{Y(zz):.1f}" for zz, v in pts)
        g.append(f'<path d="{d}" fill="none" stroke="{CURVE_COL[i]}" stroke-width="2" stroke-dasharray="{CURVE_DASH[i]}"/>')
    # the lines all meet the full level, so they are named in a legend rather than at their ends
    legend = "".join(f'<span><svg width="22" height="8"><line x1="0" x2="22" y1="4" y2="4" stroke="{CURVE_COL[i]}" '
                     f'stroke-width="2" stroke-dasharray="{CURVE_DASH[i]}"/></svg>{html.escape(lab)}</span>' for i, (lab, _) in enumerate(series))
    g.append(f'<text x="{(L + W - R) / 2:.1f}" y="{H - 6}" class="axl" text-anchor="middle">{html.escape(xlabel)}</text>'
             f'<text transform="translate(12,{(T + H - B) / 2:.1f}) rotate(-90)" class="axl" text-anchor="middle">Water level (m)</text>')
    return (f'<figure class="curve"><figcaption>{html.escape(title)}</figcaption><div class="clg">{legend}</div>'
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{html.escape(title)}">{"".join(g)}</svg></figure>')


def _curves(beds, px_m2, frl, mddl_d):
    orig = beds[0][1]
    dmax = _dmax(orig); ds = np.linspace(0, dmax, 60)
    cap = [(l, [(frl - d, _vol(g, d, px_m2)) for d in ds]) for l, g in beds]
    area = [(l, [(frl - d, _area(g, d, px_m2)) for d in ds]) for l, g in beds]
    f = lambda v: f"{v:,.0f}"
    return ('<div class="curves">' + _curve_svg("Level – capacity", "Capacity (MCM)", cap, frl, mddl_d, f)
            + _curve_svg("Level – area", "Water-spread area (km²)", area, frl, mddl_d, f) + "</div>")


def _zero_level(beds, wet, dam_rc, cell_km, frl):
    """New zero level: the lowest bed point near the dam (within 1.5 km), the level below which no storage is left
    at the outlets. Falls back to the deepest point of the whole lake when the depth map has no cells there."""
    H, Wd = wet.shape
    rr, cc = np.ogrid[:H, :Wd]
    near = wet & (((rr - dam_rc[0]) ** 2 + (cc - dam_rc[1]) ** 2) * cell_km ** 2 <= 1.5 ** 2)
    where = "near the dam" if near.any() else "deepest point of the lake (no depth-map cells next to the dam)"
    m = near if near.any() else wet
    return [(l, frl - float(np.nanmax(np.where(m, g, np.nan)))) for l, g in beds], where


def _summary(res, sed, beds, years, px_m2, mddl_d, life):
    """Storage lost: whole lake, usable part (above the lowest usable level) and bottom part, for each bed."""
    o = beds[0][1]
    def parts(g):
        tot = _vol(g, 0, px_m2); dead = _vol(g, mddl_d, px_m2) if mddl_d is not None else None
        return tot, (tot - dead if dead is not None else None), dead
    o_t, o_l, o_d = parts(o)
    rows = []
    for (lab, g), y in zip(beds, years):
        t, l, d = parts(g)
        cell = lambda now, first: (f"{now:,.0f}" + (f" <small>({100 * (first - now) / first:,.1f}% lost)</small>" if first and now != first else "")) if now is not None else "–"
        rows.append(f"<tr><td>{html.escape(lab)}</td><td>{y}</td><td>{cell(t, o_t)}</td><td>{cell(l, o_l)}</td><td>{cell(d, o_d)}</td></tr>")
    rate = sed["rate_mcm_yr"]
    rows_txt = "".join(rows)
    life_rows = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in life)
    return ('<table class="cap sum"><caption>Storage lost to silt (MCM)</caption><thead><tr><th>Bed</th><th>Year</th>'
            '<th>Whole lake</th><th>Usable part</th><th>Bottom part</th></tr></thead>'
            f'<tbody>{rows_txt}</tbody></table>'
            f'<table class="block life"><caption>Rate and useful life</caption>'
            f'<tr><th>Silt rate</th><td>{rate:,.2f} MCM a year ({100 * rate / o_t:,.2f}% of the original capacity a year)</td></tr>'
            f'{life_rows}</table>')


def _life(rid, sed, sl, orig, mddl_d, px_m2, grids=None):
    """Years when (a) half of the original capacity is gone and (b) the bottom part (below the lowest usable level)
    is half and 90 % full of silt, from the same silt model carried forward at today's rate."""
    from . import scene
    b0, now = int(sed["year_built"]), int(sed["now_year"])
    orig_mcm = _vol(orig, 0, px_m2); out = []
    half = next((y for y in range(b0, b0 + 501) if scene.loss_at(sed, y) >= 0.5 * orig_mcm), None)   # same capacity as the table
    out.append(("Half of the original capacity lost", f"about {half}" if half and half > now else
                (f"already, about {half}" if half else f"not within 500 years of {b0} at this rate")))
    if mddl_d is not None:
        dead0 = _vol(orig, mddl_d, px_m2)
        memo = {}
        def filled(y):                                   # share of the bottom part taken by silt in year y
            if y not in memo:
                memo[y] = 1 - _vol(orig - scene.thickness(rid, sed, y, grids)[sl], mddl_d, px_m2) / dead0
            return memo[y]
        for share, label in ((0.5, "Bottom part half full of silt"),
                             (0.9, "Bottom part 90 % full of silt (outlets at the bottom at risk)")):
            if dead0 <= 0:
                break
            lo, hi = b0, b0 + 500
            if filled(hi) < share:
                out.append((label, f"not within 500 years of {b0} at this rate")); continue
            while hi - lo > 1:
                mid = (lo + hi) // 2
                lo, hi = (lo, mid) if filled(mid) >= share else (mid, hi)
            out.append((label, f"already, about {hi}" if hi <= now else f"about {hi}"))
    out.append(("Assumption", "silt keeps arriving at the rate estimated today; upstream dams, land-use change and big "
                "floods can change this, so read these years as a direction, not a date"))
    return out


def build(res) -> str | None:
    from . import depthmap, scene
    rid = res.id
    sed = scene.model(res)
    g = depthmap.load(rid)
    if not sed or g is None:
        return None
    now = int(sed["now_year"])
    t_full = scene.thickness(rid, sed, now)
    wet_full = ~np.isnan(g["depth"])
    (dep, t, wet), sl = _crop(g["depth"], np.where(wet_full, t_full, np.nan), wet_full, wet=wet_full)
    dep = np.where(wet, dep, np.nan)
    orig = dep + np.nan_to_num(t)
    H, Wd = dep.shape
    lat0 = (g["bbox"][1] + g["bbox"][3]) / 2
    aspect = (H * g["step"]) / (Wd * g["step"] * math.cos(math.radians(lat0)))
    w = W_PX; h = int(round(w * aspect))
    if h > 1.25 * W_PX:                                    # tall lakes: cap the height, narrow the drawing
        h = int(1.25 * W_PX); w = int(round(h / aspect))
    sx, sy = w / Wd, h / H
    cell_km = g["step"] * 111.32 * math.cos(math.radians(lat0))
    km_px = sx / cell_km
    frl = float(g["full_level_m"])
    px_m2 = float(sed["px_m2"])
    mddl_d = sed.get("mddl_depth_m")

    # map marks: dam and main inlet, in cropped pixel coordinates
    b, s = g["bbox"], g["step"]

    def xy(lon, lat):
        return ((lon - b[0]) / s - sl[1].start) * sx, ((b[3] - lat) / s - sl[0].start) * sy
    dx, dy = xy(res.lon, res.lat)
    marks = f'<g class="dam"><rect x="{dx - 7:.1f}" y="{dy - 3:.1f}" width="14" height="6"/><text x="{dx + 10:.1f}" y="{dy + 4:.1f}">Dam</text></g>'
    if sed.get("main_inlet"):
        ix, iy = xy(*sed["main_inlet"])
        right = ix > w - 140                              # keep the label inside the drawing
        marks += (f'<g class="inlet"><circle cx="{ix:.1f}" cy="{iy:.1f}" r="5"/><text x="{ix - 8 if right else ix + 8:.1f}" '
                  f'y="{iy + 4:.1f}" text-anchor="{"end" if right else "start"}">Main river inlet</text></g>')

    dstep = _nice(float(np.nanmax(dep)), len(DEPTH_TINTS))
    mddl_svg = ""
    if mddl_d is not None:
        mddl_svg = "".join(f'<path d="{d}" class="mddl"/>' for _, d in _contours(dep, [mddl_d], sx, sy))
    d1 = _drawing("Today's bed", f"Depth below full level ({frl:,.1f} m), {now}. Contours every {dstep:g} m; "
                  "numbers are spot depths in metres. Red dashes: lowest usable level (estimated).",
                  dep, wet, dstep, DEPTH_TINTS, np.arange(dstep, np.nanmax(dep), dstep), lambda v: f"{v:.0f}",
                  mddl_svg, w, h, sx, sy, _legend(DEPTH_TINTS, dstep, "Depth (m)", "Spot numbers: depth today"), km_px, marks)
    tt = np.where(wet, t, np.nan)
    tstep = _nice(float(np.nanpercentile(tt, 99.5)), len(SILT_TINTS))
    d2 = _drawing("Silt laid down since the dam was built",
                  f"Thickness of silt on the original bed, {int(sed['year_built'])}–{now}. Lines every {tstep:g} m; numbers "
                  "are spot thicknesses in metres.", tt, wet, tstep, SILT_TINTS, np.arange(tstep, np.nanmax(tt), tstep),
                  lambda v: f"{v:.1f}" if v < 10 else f"{v:.0f}", "", w, h, sx, sy,
                  _legend(SILT_TINTS, tstep, "Silt (m)", "Spot numbers: silt thickness"), km_px, marks)
    fut = [now + 25, now + 50]
    beds = [(f"Original ({int(sed['year_built'])})", orig), (f"Today ({now})", dep)]
    grids = (np.load(store.folder(rid) / "sediment.npz")["shape"], g)    # loaded once for every future year
    beds += [(f"{y} (+{y - now} yr)", np.where(wet, orig - scene.thickness(rid, sed, y, grids)[sl], np.nan)) for y in fut]
    pbeds = [(l, _prep(b)) for l, b in beds]               # sorted once; every table row and curve point reuses them
    table = _capacity_table(pbeds, px_m2, frl, mddl_d, sed.get("original_mcm"))
    curves = _curves(pbeds, px_m2, frl, mddl_d)
    zero, zwhere = _zero_level(beds, wet, (dy / sy, dx / sx), cell_km, frl)
    life = _life(rid, sed, sl, orig, mddl_d, px_m2, grids)
    summary = _summary(res, sed, pbeds, [int(sed["year_built"]), now] + fut, px_m2, mddl_d, life)
    zero_txt = ", ".join(f"{html.escape(l.split(' (')[0])} {z:,.1f} m" for l, z in zero) + f" ({zwhere})"

    loss = scene.loss_at(sed, now)
    lo, hi = sed.get("loss_now_lo_mcm"), sed.get("loss_now_hi_mcm")
    a = res.attrs or {}
    how_much = (sed.get("source") or "")
    dz = sed.get("dead_zone") or {}
    txt = lambda v: v if isinstance(v, str) and v.strip() and v.strip().lower() != "nan" else None   # missing -> dash
    river = txt(a.get("river")) or txt(getattr(res, "river", None)) or "–"; state = txt(a.get("admin_unit")) or "–"
    rows = [("Reservoir", html.escape(res.name or rid)), ("River / state", html.escape(f"{river} / {state}")),
            ("Built", f"{int(sed['year_built'])}"), ("Full level", f"{frl:,.1f} m"),
            ("New zero level (bed at the dam)", zero_txt),
            ("Lowest usable level", f"{frl - mddl_d:,.1f} m (estimated)" if mddl_d is not None else "–"),
            ("Silt now", f"{loss:,.0f} MCM" + (f" (90% range {lo:,.0f}–{hi:,.0f})" if lo is not None and hi is not None else "")),
            ("Share below lowest usable level", f"{100 * sed['dead_share']:.0f}% ({sed.get('dead_share_source')})" if sed.get("dead_share") is not None else "–"),
            ("Amount from", html.escape(how_much)),
            ("Placement", "learned from laser-measured bed rise on 71 lakes; tested as good as the standard USBR curves, not better"),
            ("Sheet made", date.today().isoformat())]
    ck = sed.get("survey_check")
    if ck:
        txt = (f"CWC sonar survey {ck['year']} (NOT used by the model): {ck['survey_mcm']:,.0f} MCM lost; our estimate for "
               f"{ck['year']}: {ck['ours_mcm']:,.0f} MCM ({ck['error_pct']:+.0f}%; "
               f"{'inside' if ck['in_range'] else 'outside'} our 90% range)")
        if ck.get("survey_dead_mcm") is not None:
            txt += (f". Below the lowest usable level: survey {ck['survey_dead_mcm']:,.0f}, ours {ck['ours_dead_mcm']:,.0f} MCM "
                    f"({ck['dead_error_pct']:+.0f}%)")
        rows.insert(8, ("Check against a real survey", txt))
    if dz.get("dead_tier"):
        rows.insert(7, ("Bottom-part reliability", f"{dz['dead_tier']} (typical error about {dz.get('dead_typical_error_pct')}%)"))
    block = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
    stamp = ("MODEL ESTIMATE — made without a boat survey of this dam. The silt model learned from surveys of other dams. "
             + ("This dam's sonar survey is shown only as a check." if ck else "Check with a sonar survey before design use."))
    return PAGE.format(name=html.escape(res.name or rid), d1=d1, d2=d2, table=table, block=block, stamp=stamp,
                       curves=curves, summary=summary)


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{name} – survey sheet (model)</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
:root{{--ink:#1d2a33;--rule:#9aa7ae;--paper:#fbfbf8;--navy:#173e5f;--red:#b3261e}}
*{{box-sizing:border-box}} body{{margin:0;background:#e9ecea;color:var(--ink);font:14px/1.5 Bahnschrift,"DIN Alternate","Segoe UI",sans-serif}}
main{{max-width:1640px;margin:0 auto;padding:24px;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(780px,100%),1fr));gap:20px}}
header{{grid-column:1/-1;display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid var(--ink);padding-bottom:10px}}
h1{{font:600 28px/1.1 Georgia,"Times New Roman",serif;margin:0}} header p{{margin:4px 0 0;color:#4b5a63}}
.stamp{{border:2px solid var(--red);color:var(--red);padding:6px 12px;font-weight:600;max-width:360px;transform:rotate(-1deg)}}
.sheet{{margin:0;background:var(--paper);border:1px solid var(--rule);padding:14px}}
.sheet h2{{font:600 18px Georgia,serif;margin:0}} .sheet figcaption p{{margin:2px 0 10px;color:#4b5a63;font-size:13px}}
svg{{display:block;max-width:100%;height:auto}} .paper{{fill:var(--paper)}}
.ct{{fill:none;stroke:var(--navy);stroke-width:.5;opacity:.55}} .ct-major{{stroke-width:1;opacity:.8}}
.mddl{{fill:none;stroke:var(--red);stroke-width:1.4;stroke-dasharray:5 3}}
.snd{{font:italic 9px Georgia,serif;fill:#10202b;text-anchor:middle;paint-order:stroke;stroke:#fbfbf8cc;stroke-width:2px}}
.dam rect{{fill:var(--ink)}} .dam text,.inlet text{{font:600 11px Bahnschrift,sans-serif;fill:var(--ink);paint-order:stroke;stroke:#fff;stroke-width:3px}}
.inlet circle{{fill:none;stroke:var(--ink);stroke-width:1.6}}
.sb1{{fill:var(--ink)}} .sb2{{fill:#fff;stroke:var(--ink);stroke-width:.8}} .sbt,.nat{{font:10px Bahnschrift,sans-serif;fill:var(--ink)}} .na{{fill:var(--ink)}}
.legend{{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;margin-top:8px;font-size:12px}}
.legend i{{display:inline-block;width:18px;height:10px;margin-right:4px;border:1px solid #0002;vertical-align:-1px}} .legend em{{color:#4b5a63;margin-left:auto}}
.side{{display:flex;flex-direction:column;gap:20px}}
table{{border-collapse:collapse;width:100%;background:var(--paper)}} th,td{{border:1px solid var(--rule);padding:5px 8px;text-align:left;vertical-align:top}}
.cap td:not(:first-child){{text-align:right;font-variant-numeric:tabular-nums}} .cap caption,.block caption{{text-align:left;font:600 16px Georgia,serif;padding:0 0 6px}}
.cap tr.mddl td{{color:var(--red);font-weight:600}} .tnote{{font-size:12px;color:#4b5a63;margin:6px 0 0}}
.block th{{width:34%;font-weight:600;background:#f1f3f0}}
.wide{{grid-column:1/-1}} .curves{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
.curve{{margin:0;background:var(--paper);border:1px solid var(--rule);padding:10px}} .curve figcaption{{font:600 16px Georgia,serif;margin-bottom:4px}}
.curve .grid{{stroke:#d9ddd8;stroke-width:.7}} .curve .tick{{font:10px Bahnschrift,sans-serif;fill:#4b5a63}} .curve .red{{fill:var(--red)}}
.clg{{display:flex;flex-wrap:wrap;gap:2px 12px;font-size:11.5px;margin-bottom:4px}} .clg svg{{display:inline-block;vertical-align:1px;margin-right:4px}} .curve .axl{{font:11px Bahnschrift,sans-serif;fill:var(--ink)}}
.cap th{{background:#f1f3f0;font-weight:600}} .sum small{{color:#4b5a63}} .life{{margin-top:0}}
@media (max-width:760px){{.curves{{grid-template-columns:1fr}}}}
@media print{{body{{background:#fff}} main{{padding:0}} .sheet{{break-inside:avoid}}}}
@media (max-width:640px){{header{{flex-direction:column;align-items:flex-start;gap:12px}}table{{display:block;overflow-x:auto}}}}
</style></head><body><main>
<header><div><h1>{name}</h1><p>Survey-style sheet produced by RIS from satellite data and models</p></div><div class="stamp">{stamp}</div></header>
{d1}{d2}
<div class="side"><table class="block"><caption>Title block</caption>{block}</table></div>
<div class="side">{curves}{summary}</div>
<div class="wide">{table}</div>
</main></body></html>"""
