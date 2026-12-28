"""Storage-loss projection to FORECAST_END_YEAR.

Two independent lines, never mixed:
  A. Satellite trend  - from measured capacity change between eras (preferred when available).
                        Covers only the level range satellites could compare, so it is a LOWER BOUND
                        of total loss.
  B. Erosion model    - RUSLE sediment yield x trap efficiency / bulk density (order of magnitude).
Scenario "wet years": future rate scaled by rainfall erosivity of a 90th-percentile rainfall year vs
an average year.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import FORECAST_END_YEAR


def erosivity(p_mm: float) -> float:
    return 0.0483 * p_mm ** 1.61 if p_mm <= 850 else 587.8 - 1.219 * p_mm + 0.004105 * p_mm ** 2


def wet_multiplier(annual: pd.DataFrame | None) -> float | None:
    if annual is None or annual.empty:
        return None
    full = annual[annual.complete] if "complete" in annual else annual
    if len(full) < 10:
        return None
    mean_p, wet_p = float(full.rain_mm.mean()), float(np.percentile(full.rain_mm, 90))
    return erosivity(wet_p) / erosivity(mean_p)


def satellite_rate(change: pd.DataFrame | None) -> dict | None:
    """Loss rate (MCM/yr) from era comparisons, weighted by the time span of each comparison."""
    if change is None or change.empty:
        return None
    c = change.dropna(subset=["loss_rate_mcm_per_year"])
    c = c[c.years_between > 0]
    if c.empty:
        return None
    w = c.years_between.to_numpy(float)
    rate = float(np.average(c.loss_rate_mcm_per_year, weights=w))
    lo_r = (c.loss_p05_mcm / c.years_between).dropna()
    hi_r = (c.loss_p95_mcm / c.years_between).dropna()
    return {"rate": rate,
            "rate_lo": float(np.average(lo_r, weights=w[: len(lo_r)])) if len(lo_r) else None,
            "rate_hi": float(np.average(hi_r, weights=w[: len(hi_r)])) if len(hi_r) else None,
            "base_year": float(c.base_mid_year.iloc[0]),
            "level_range_m": [float(c.level_lo_m.min()), float(c.level_hi_m.max())]}


def project(rate: float, rate_lo: float | None, rate_hi: float | None, start_year: float,
            start_value: float, multiplier: float = 1.0, end_year: int = FORECAST_END_YEAR) -> pd.DataFrame:
    years = np.arange(int(np.ceil(start_year)), end_year + 1)
    dt = years - start_year
    return pd.DataFrame({
        "year": years,
        "loss_mcm": start_value + rate * multiplier * dt,
        "loss_lo_mcm": start_value + (rate_lo if rate_lo is not None else rate) * multiplier * dt,
        "loss_hi_mcm": start_value + (rate_hi if rate_hi is not None else rate) * multiplier * dt,
    })


def threshold_year(original_mcm: float | None, year_built: float | None, rate: float | None,
                   threshold_pct: float) -> float | None:
    """Year when capacity would fall to threshold_pct of original, assuming a constant loss rate since
    the dam was built (simple, clearly-labelled assumption)."""
    if not original_mcm or not year_built or not rate or rate <= 0:
        return None
    return year_built + original_mcm * (1 - threshold_pct / 100) / rate


def build(change: pd.DataFrame | None, erosion: dict | None, annual: pd.DataFrame | None,
          original_mcm: float | None, year_built: float | None, now_year: int) -> dict:
    out: dict = {"end_year": FORECAST_END_YEAR, "lines": {}}
    mult = wet_multiplier(annual)
    out["wet_multiplier"] = mult
    sat = satellite_rate(change)
    if sat:
        last = change.sort_values("mid_year").iloc[-1]
        start_year, start_val = float(last.mid_year), float(last.loss_mcm)
        normal = project(sat["rate"], sat["rate_lo"], sat["rate_hi"], start_year, start_val)
        hist = pd.DataFrame({"year": [sat["base_year"]] + change.mid_year.tolist(),
                             "loss_mcm": [0.0] + change.loss_mcm.tolist()})
        line = {"method": "Satellite trend (capacity change between eras)", "rate": sat,
                "history": hist.to_dict("records"), "normal": normal.to_dict("records"),
                "kind_note": "Lower bound: covers only the water-level range seen by satellites."}
        if mult:
            line["wet"] = project(sat["rate"], sat["rate_lo"], sat["rate_hi"], start_year, start_val,
                                  mult).to_dict("records")
        out["lines"]["satellite"] = line
    if erosion and erosion.get("storage_loss_mcm_yr"):
        r = erosion["storage_loss_mcm_yr"]
        normal = project(r["mid"], r["low"], r["high"], now_year, 0.0)
        line = {"method": "Erosion model (RUSLE x delivery ratio x trap efficiency)",
                "rate": {"rate": r["mid"], "rate_lo": r["low"], "rate_hi": r["high"]},
                "normal": normal.to_dict("records"),
                "kind_note": "Order-of-magnitude model; counts loss from today onward."}
        if mult:
            line["wet"] = project(r["mid"], r["low"], r["high"], now_year, 0.0, mult).to_dict("records")
        out["lines"]["erosion"] = line
    best = out["lines"].get("satellite") or out["lines"].get("erosion")
    out["preferred"] = "satellite" if "satellite" in out["lines"] else ("erosion" if best else None)
    out["original_capacity_mcm"] = original_mcm
    out["year_built"] = year_built
    return out
