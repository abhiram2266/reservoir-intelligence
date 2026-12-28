"""Saved results: one folder per reservoir under data/results/<reservoir id>/."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .config import RESULTS_DIR


def folder(reservoir_id: str) -> Path:
    p = RESULTS_DIR / reservoir_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def _default(o: Any) -> Any:
    if hasattr(o, "isoformat"):
        return o.isoformat()
    if hasattr(o, "item"):
        return o.item()
    if hasattr(o, "tolist"):
        return o.tolist()
    raise TypeError(f"not JSON serialisable: {type(o)}")


def _clean(o: Any) -> Any:
    """Replace NaN/inf with None so files are valid JSON for any reader."""
    if isinstance(o, float):
        return None if o != o or o in (float("inf"), float("-inf")) else o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def write_json(reservoir_id: str, name: str, data: Any) -> Path:
    p = folder(reservoir_id) / f"{name}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(_clean(json.loads(json.dumps(data, default=_default))), indent=1),
                   encoding="utf-8")
    tmp.replace(p)
    return p


def read_json(reservoir_id: str, name: str, default: Any = None) -> Any:
    p = RESULTS_DIR / reservoir_id / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def write_df(reservoir_id: str, name: str, df: pd.DataFrame) -> Path:
    p = folder(reservoir_id) / f"{name}.csv"
    df.to_csv(p, index=False)
    return p


def read_df(reservoir_id: str, name: str, parse_dates: list[str] | None = None) -> pd.DataFrame | None:
    p = RESULTS_DIR / reservoir_id / f"{name}.csv"
    if not p.exists():
        return None
    try:
        return pd.read_csv(p, parse_dates=parse_dates or [])
    except pd.errors.EmptyDataError:      # a step found nothing and saved an empty table
        return pd.DataFrame()


def exists(reservoir_id: str, name: str) -> bool:
    d = RESULTS_DIR / reservoir_id
    return (d / f"{name}.json").exists() or (d / f"{name}.csv").exists()


def processed_ids() -> list[str]:
    return sorted(p.name for p in RESULTS_DIR.iterdir() if (p / "summary.json").exists())
