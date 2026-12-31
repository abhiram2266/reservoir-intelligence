"""Silt estimate corrected by what satellites measure today. No sonar survey is an input.

The silt model gives a first figure with a wide range. Where a dam has water levels, satellites measure its usable
capacity today (lake area at each level, last 10 years). Starting usable capacity minus that, plus the bottom-part model,
is a second figure. Bayes' rule combines them (Student t error, so a reading that clashes badly is mostly ignored).
Used only when the reading passes checks that need no survey:
  - the lake was seen near full level, and the starting usable capacity does not imply a mean lake area larger than that;
  - at least 80 % of the usable volume was seen;
  - the starting capacity is not a register figure that may already be reduced for silt.
Tested in scripts/gap1/sat_filter_test.py: 33 surveyed dams, median silt error 46 -> 35 %. The checks were designed after the
first locked test had failed, so this still needs a test on new dams (docs/paper/gap1_results.md)."""
from __future__ import annotations
from functools import lru_cache
import numpy as np, pandas as pd
from . import siltmodel, storage, store
from .config import ROOT

SIGMA, NU, TAU = 0.07, 2, 0.95        # chosen 2026-12-29 after the CONFIRM lakes had been opened: not a clean locked test
MIN_COVER = 0.8
_F = np.exp(np.linspace(np.log(.002), np.log(.95), 800))


@lru_cache(1)
def _mddl() -> dict[str, float]:
    """Officially published lowest usable levels. Levels worked out from the bulletins' stored-water figures (gap1_mddl_est.csv)
    are not read: no stored-water record may enter an answer (user's rule, 2026-12-31)."""
    out: dict[str, float] = {}
    for name in ("published_low.csv", "low_level_fix.csv"):          # CWC's list (scripts/published_low.py), then hand-checked levels
        f = ROOT / "data" / "official" / name
        if f.exists():
            out.update({r.rid: float(r.low_m) for r in pd.read_csv(f).itertuples() if r.low_m == r.low_m})
    return out


SWOT_GAP_M = 0.47      # SWOT heights stand this far above the dams' own gauges (median of 116 dams, scripts/gap1/zero_gap.py)


@lru_cache(1)
def _found() -> dict[str, tuple[float, float]]:
    """Official (full, lowest) levels of dams that have satellite heights only."""
    p = ROOT / "data" / "official" / "found_levels.csv"
    return {r.rid: (float(r.full), float(r.low)) for r in pd.read_csv(p).itertuples()} if p.exists() else {}


def pairs(rid: str) -> pd.DataFrame | None:
    """Level/area pairs on the dam's own gauge scale. SWOT-only dams with found levels are lowered by the national gap (hidden-gauge
    test: usable space within 3.6 %); None when their highest heights do not meet the official full level."""
    p = store.read_df(rid, "pairs", ["date"])
    if p is None or not len(p) or rid not in _found() or (set(p.level_source) != {"SWOT"} and rid not in _own_gap()):
        return p
    p = p.assign(level_m=p.level_m - _own_gap().get(rid, SWOT_GAP_M))
    return p if -3 <= p.level_m.quantile(.99) - _found()[rid][0] <= .7 else None


def levels(rid: str) -> tuple[float | None, float | None]:
    """(full level, lowest usable level) from the CEA bulletin, else the CWC weekly bulletin, else the official lists."""
    cea = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("CEA official") or {}
    wk = store.read_df(rid, "cwc_weekly", ["date"])
    frl, lo = cea.get("frl_m"), cea.get("mddl_m")
    if not frl and wk is not None and "frl_m" in wk and wk.frl_m.notna().any():
        frl = float(wk.frl_m.dropna().median())
    if lo is not None and frl and not (frl - 150 < lo < frl):
        lo = None
    if not frl and lo is None and rid in _found():
        return _found()[rid]
    return frl, (lo if lo is not None else _mddl().get(rid))


def measured(rid: str, live0: float | None) -> dict | None:
    """Usable capacity measured today, or None when there is no reading or it fails a check."""
    frl, lo = levels(rid)
    pr = pairs(rid)
    if not live0 or not frl or lo is None or not lo < frl or pr is None or not len(pr):
        return None
    p = pr[pr.date.dt.year >= pr.date.dt.year.max() - 9]
    c = storage.live_capacity(p, lo, frl, n_boot=20)
    top = p[p.level_m >= frl - .1 * (frl - lo)].area_km2
    if not c or len(top) < 3 or live0 / (frl - lo) > top.median() or (c["measured_share"] or 0) < MIN_COVER:
        return None
    return {"live_mcm": c["live_mcm"], "year": (c["years"][0] + c["years"][1]) / 2, "seen_share": c["measured_share"]}


@lru_cache(1)
def _own_gap() -> dict[str, float]:
    """Dams whose own satellite-minus-gauge gap was measured on days with an official reading (used instead of SWOT_GAP_M)."""
    p = ROOT / "data" / "official" / "found_levels.csv"
    d = pd.read_csv(p) if p.exists() else pd.DataFrame()
    return d.dropna(subset=["gap_m"]).set_index("rid").gap_m.astype(float).to_dict() if "gap_m" in d else {}


@lru_cache(1)
def _tables() -> dict[str, pd.DataFrame]:
    p = ROOT / "data" / "official" / "level_tables.csv"        # the state department's original level -> usable storage tables
    return dict(tuple(pd.read_csv(p).groupby("rid"))) if p.exists() else {}


def sliced(rid: str, live0: float | None) -> dict | None:
    """NOT USED BY THE APP since 2026-12-31: it reads the department's stored-water table. Kept for the old test scripts only.
    Silt from the same slice of the lake, then and now: original storage between two levels (department's table) minus storage
    between them today (satellite areas on gauge days). Needs no lowest usable level; the unseen part below gets the same share.
    Rules and tests: docs/paper/gap1_results.md, "Same-slice method" (independent test on 5 unused dams: 25 -> 7 % median)."""
    t = _tables().get(rid); pr = pairs(rid)
    if t is None or pr is None or not len(pr):
        return None
    full, cap = float(t.full_m.iloc[0]), float(t.live_mcm.iloc[-1])
    p = pr[(pr.date.dt.year >= pr.date.dt.year.max() - 9) & (pr.level_m <= full + .5)]
    if len(p) < 10 or (live0 and abs(cap / live0 - 1) >= .05):       # a table already lowered by a survey must not get in
        return None
    h1 = max(float(p.level_m.quantile(.01)), float(t.level_m.min()))
    orig = cap - float(np.interp(h1, t.level_m, t.live_mcm))
    if orig / cap < MIN_COVER or (p.level_m >= full - .1 * (full - h1)).sum() < 3:
        return None
    c = storage.live_capacity(p, h1, full, n_boot=20)
    if not c:
        return None
    loss = (orig - c["live_mcm"]) / orig * cap
    return {"live_mcm": cap - loss, "loss_mcm": loss, "year": (c["years"][0] + c["years"][1]) / 2, "seen_share": orig / cap}


def fuse(model: float, meas: float, cap: float) -> tuple[float, float, float]:
    """(most likely, 5 %, 95 %) silt volume from the model figure and the measured figure."""
    lp = (-.5 * ((np.log(_F) - np.log(min(model / cap, .95))) / TAU) ** 2
          - (NU + 1) / 2 * np.log1p(((_F - meas / cap) / SIGMA) ** 2 / NU))
    w = np.exp(lp - lp.max()); c = np.cumsum(w) / w.sum()
    return tuple(float(v * cap) for v in (_F[np.argmax(lp)], _F[np.searchsorted(c, .05)], _F[np.searchsorted(c, .95)]))


def correct(rid: str, est: dict | None, year_built: float, cap: float, catch: float, year: float, live0: float | None,
            key: str | None, cap_reason: str | None = None) -> dict | None:
    """The model estimate `est` for `year`, corrected by the satellites where they can be trusted (est unchanged otherwise)."""
    if not est or est.get("dead_loss_mcm") is None or cap_reason == "too large":
        return est
    m = measured(rid, live0)
    if not m:
        return est
    then = siltmodel.estimate(year_built, cap, catch, m["year"], live0, key) if m["year"] > year_built else None
    scale = est["loss_mcm"] / then["loss_mcm"] if then else 1.0            # silt since / before the measuring years
    meas = m.get("loss_mcm", (live0 or 0) - m["live_mcm"]) * scale + est["dead_loss_mcm"]
    v, lo, hi = fuse(est["loss_mcm"], meas, cap)
    return {**est, "loss_mcm": v, "loss_lo_mcm": min(lo, v), "loss_hi_mcm": max(hi, v), "model_only_mcm": est["loss_mcm"],
            "satellite_loss_mcm": meas, "seen_share": m["seen_share"], "corrected": True}
