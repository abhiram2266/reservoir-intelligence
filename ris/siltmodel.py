"""Survey-free silt estimate for any reservoir (Gap 1 models, trained by scripts/gap1/train_final.py on CWC
hydrographic surveys). Gives total storage lost and the dead-zone (below MDDL) part with honest 90% ranges.
Total: ~48% median error (cross-validated by lake; the earlier ridge model scored 45% on locked lakes); dead zone 29.7%, and 12.4% when the
model predicts the dead zone >= 70% full (reliability tier confirmed, p = 0.002)."""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path
import numpy as np, pandas as pd
MODEL = Path(__file__).resolve().parent.parent / "data" / "models" / "silt_models.joblib"


def total_X(age, gross0, catch, year_built) -> pd.DataFrame:
    age, gross0, catch = np.asarray(age, float), np.asarray(gross0, float), np.clip(np.asarray(catch, float), 1, None)
    return pd.DataFrame({"log_age": np.log(age), "log_gross": np.log(gross0), "log_catch": np.log(catch),
                         "c_over_catch": np.log(gross0 / catch), "year_built": np.asarray(year_built, float)})


def dead_X(age, dead0, gross0, catch, year_built) -> pd.DataFrame:
    age, dead0, gross0, catch = (np.asarray(x, float) for x in (age, dead0, gross0, catch))
    return pd.DataFrame({"log_age": np.log(age), "log_dead0": np.log(dead0), "dead_share": dead0 / gross0,
                         "log_catch": np.log(catch), "log_gross": np.log(gross0), "c_over_catch": np.log(gross0 / catch),
                         "year_built": np.asarray(year_built, float)})


@lru_cache(1)
def _models():
    import joblib                                   # our own trained file (never a downloaded pickle)
    return joblib.load(MODEL) if MODEL.exists() else None


def estimate(year_built: float, gross0: float, catchment_km2: float, year: float, live0: float | None = None,
             lake_key: str | None = None) -> dict | None:
    """Storage lost by `year` (MCM) with 90% range; dead-zone part if the design live capacity is known.
    lake_key ("state|name river" of the dam's CWC survey): if that survey was in the training data, the model of the
    fold that left this lake out is used, so the dam's own survey is never part of its answer and stays a fair check."""
    m = _models()
    if m is None or not (year_built and gross0 and catchment_km2) or year <= year_built:
        return None
    fold = (m.get("folds") or {}).get("lake_fold", {}).get((lake_key or "").strip().lower())
    if fold is not None:
        m = {**m, "total": m["folds"]["total"][fold], "dead": m["folds"]["dead"][fold]}
    age = year - year_built; meta = m["meta"]
    # silt never goes down with time: take the running maximum of the prediction over the dam's life so far
    ages = np.unique(np.append(np.arange(1.0, age, 1.0), age))
    n = len(ages)
    pr = np.exp(m["total"].predict(total_X(ages, [gross0] * n, [catchment_km2] * n, [year_built] * n)))
    f = float(np.max(pr))
    lo, hi = meta["total_range_log"]
    out = {"loss_mcm": f * gross0, "loss_lo_mcm": min(f * np.exp(lo), 1) * gross0, "loss_hi_mcm": min(f * np.exp(hi), 1) * gross0,
           "typical_error_pct": round(meta["total_cv_median_abs_pct_error"])}
    if live0 and 0 < live0 < gross0:
        dead0 = gross0 - live0
        fd = float(np.clip(np.exp(m["dead"].predict(dead_X([age], [dead0], [gross0], [catchment_km2], [year_built]))[0]), .005, 1))
        tier = "high" if fd >= 0.7 else "low"; a, b = meta["dead_range_log"][tier]
        out.update({"dead0_mcm": dead0, "dead_loss_mcm": fd * dead0, "dead_fill": fd,
                    "dead_lo_mcm": min(fd * np.exp(a), 1) * dead0, "dead_hi_mcm": min(fd * np.exp(b), 1) * dead0, "dead_tier": tier,
                    "dead_typical_error_pct": meta["locked_test"]["dead_confirm_high_tier" if tier == "high" else "dead_confirm_low_tier"]})
    out["held_out"] = fold is not None
    return {k: (float(v) if isinstance(v, (np.floating, float)) else v) for k, v in out.items()}
